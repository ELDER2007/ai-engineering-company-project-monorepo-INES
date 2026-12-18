"""Shared by the tests: a made-up authorization server with its own throw-away keys, and the tokens it signs."""

from __future__ import annotations

import base64
import contextlib
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import jwt
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
CLIENT_ID, CLIENT_SECRET = "test-client", "secret-only-for-tests"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Provider:
    """An OIDC provider: its discovery document and its public keys."""

    def __init__(self):
        outer = self
        self.refuses_resource = False  # True: the token endpoint behaves like Auth0, which refuses "resource" (RFC 8707)

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                if self.path == "/.well-known/openid-configuration":
                    body = {"issuer": outer.issuer, "authorization_endpoint": f"{outer.issuer}/auth", "token_endpoint": f"{outer.issuer}/token",
                            "jwks_uri": f"{outer.issuer}/jwks", "response_types_supported": ["code"], "grant_types_supported": ["authorization_code", "client_credentials"],
                            "code_challenge_methods_supported": ["S256"], "subject_types_supported": ["public"], "id_token_signing_alg_values_supported": ["RS256"]}
                elif self.path == "/jwks":
                    key = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
                    body = {"keys": [{**key, "kid": "test-key", "use": "sig", "alg": "RS256"}]}
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                data = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):  # noqa: N802 - the token endpoint, client credentials only
                form = {name: values[0] for name, values in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
                expected = "Basic " + base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
                if outer.refuses_resource and "resource" in form:  # what Auth0 answers
                    status, body = 400, {"error": "invalid_request", "error_description": "resource parameter is not supported"}
                elif self.path == "/token" and self.headers.get("Authorization") == expected and form.get("grant_type") == "client_credentials":
                    where = {"issuer": outer.issuer, "resource": form.get("resource") or form["audience"]}
                    status, body = 200, {"access_token": token(where, client_id=CLIENT_ID, scope=form["scope"]), "token_type": "Bearer", "expires_in": 300, "scope": form["scope"]}
                else:
                    status, body = 401, {"error": "invalid_client", "error_description": "Client authentication failed"}
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.issuer = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


def token(server, key=KEY, **claims) -> str:
    now = int(time.time())
    body = {"iss": server["issuer"], "aud": server["resource"], "sub": "agente", "client_id": "nexova-agent", "scope": "incidents:read inventory:read",
            "iat": now, "exp": now + 300, **claims}
    return jwt.encode(body, key, algorithm="RS256", headers={"kid": "test-key"})


@contextlib.contextmanager
def running(app, port: int):
    """The ASGI application on a real port, stopped at the end."""
    web = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=web.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not web.started and time.monotonic() < deadline:
        time.sleep(0.05)
    assert web.started
    try:
        yield
    finally:
        web.should_exit = True
        thread.join(timeout=10)
