"""The call to the generation model, through the OpenAI-compatible API of the 4Geeks student access.

Same environment variables as the rest of the project: ``LLM_BASE_URL``, ``LLM_API_KEY`` and ``GENERATION_MODEL_ID``.
No error ever carries the key or what the server answered.
"""

import json
import math
import os
import time
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT_SECONDS = 90
ATTEMPTS = 3
MAX_WAIT_SECONDS = 65


class ModelError(Exception):
    """The model is not set up, cannot be reached or answered something unusable."""


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Following a redirect would send the key to an address nobody configured."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _settings() -> tuple[str, str, str]:
    values = {name: os.environ.get(name, "").strip() for name in ("LLM_BASE_URL", "LLM_API_KEY", "GENERATION_MODEL_ID")}
    missing = [name for name, value in values.items() if not value]
    if missing:
        raise ModelError(f"the model is not configured: {', '.join(missing)} not set")
    base = values["LLM_BASE_URL"].rstrip("/")
    address = urllib.parse.urlsplit(base)
    local = address.hostname in ("localhost", "127.0.0.1", "::1")
    if not address.hostname or not (address.scheme == "https" or (address.scheme == "http" and local)):
        raise ModelError("LLM_BASE_URL has to be a https:// address (http:// only for this same machine)")
    return base, values["LLM_API_KEY"], values["GENERATION_MODEL_ID"]


def _wait_seconds(retry_after: str | None) -> float:
    try:
        seconds = float(retry_after)
    except (TypeError, ValueError):
        return 60.0
    return min(max(seconds, 1.0), MAX_WAIT_SECONDS) if math.isfinite(seconds) else 60.0


def complete(system: str, message: str) -> str:
    """What the model writes for these instructions and this message. It waits out the request limit a couple of times."""
    base, key, model = _settings()
    body = {"model": model, "temperature": 0, "messages": [{"role": "system", "content": system}, {"role": "user", "content": message}]}
    request = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "Accept": "application/json"},
    )
    opener = urllib.request.build_opener(_NoRedirects)
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
                answer = json.loads(response.read().decode("utf-8"))["choices"][0]["message"]["content"]
            break
        except urllib.error.HTTPError as problem:
            if problem.code == 429 and attempt < ATTEMPTS:
                time.sleep(_wait_seconds(problem.headers.get("Retry-After")))
                continue
            raise ModelError(f"the model API answered HTTP {problem.code}") from None
        except (KeyError, IndexError, TypeError, json.JSONDecodeError):
            raise ModelError("the model API did not answer in the expected form") from None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as problem:
            raise ModelError(f"the model API cannot be reached ({type(problem).__name__})") from None
    if not isinstance(answer, str) or not answer.strip():
        raise ModelError("the model wrote nothing")
    return answer
