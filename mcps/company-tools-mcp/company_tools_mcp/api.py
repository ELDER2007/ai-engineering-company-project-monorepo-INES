"""The company API (``services/api``), reached over HTTP with the server's OWN account. The client's token is never passed on to it.

Two separate clients: the incident one can create and change tickets (status only through the lifecycle endpoint); the inventory one only knows how to GET.
"""

from __future__ import annotations

import httpx

from . import errors

TIMEOUT_SECONDS = 5.0


class _Session:
    """Signs in with the server's account, keeps the token and signs in again once when it expires."""

    def __init__(self, base_url: str, email: str, password: str):
        self._http = httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=TIMEOUT_SECONDS)
        self._credentials = {"username": email, "password": password}
        self._token: str | None = None

    async def _sign_in(self) -> str:
        response = await self._http.post("/auth/login", data=self._credentials)
        if response.status_code != 200:
            raise errors.CompanyToolError(errors.UPSTREAM_AUTH, "the company API refused the account of this server")
        return response.json()["access_token"]

    async def request(self, method: str, path: str, **options) -> httpx.Response:
        try:
            for _attempt in (1, 2):
                self._token = self._token or await self._sign_in()
                response = await self._http.request(method, path, headers={"Authorization": f"Bearer {self._token}"}, **options)
                if response.status_code != 401:
                    return response
                self._token = None  # expired: once more with a new one
            raise errors.CompanyToolError(errors.UPSTREAM_AUTH, "the company API refused the account of this server")
        except httpx.HTTPError as problem:  # timeout or no connection; the text may carry internal addresses
            raise errors.CompanyToolError(errors.UPSTREAM_UNAVAILABLE, f"the company API cannot be reached ({type(problem).__name__}); try again later") from None


def _body(response: httpx.Response) -> dict | list:
    """The data, or the error of the company API turned into one of ours with its own explanation."""
    if response.is_success:
        return response.json()
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = None
    if isinstance(detail, list):  # validation errors: which field and why, never the value sent
        detail = "; ".join(f"{'.'.join(str(part) for part in item.get('loc', [])[1:]) or item.get('field', '')}: {item.get('msg') or item.get('message', '')}".strip(": ") for item in detail)
    elif isinstance(detail, dict):
        detail = detail.get("message") or detail.get("code")
    code = {404: errors.NOT_FOUND, 409: errors.CONFLICT, 422: errors.INVALID_INPUT, 400: errors.INVALID_INPUT, 403: errors.UPSTREAM_AUTH}.get(response.status_code)
    if code is None:
        raise errors.CompanyToolError(errors.UPSTREAM_UNAVAILABLE, f"the company API answered {response.status_code}; try again later")
    raise errors.CompanyToolError(code, str(detail or "the company API refused the request"))


class IncidentsApi:
    def __init__(self, session: _Session):
        self._session = session

    async def get(self, incident_id: str) -> dict:
        return _body(await self._session.request("GET", f"/api/incidents/{incident_id}"))

    async def list(self, params: dict) -> dict:
        return _body(await self._session.request("GET", "/api/incidents", params=params))

    async def create(self, fields: dict) -> dict:
        return _body(await self._session.request("POST", "/api/incidents", json=fields))

    async def update(self, incident_id: str, fields: dict) -> dict:
        return _body(await self._session.request("PATCH", f"/api/incidents/{incident_id}", json=fields))

    async def change_status(self, incident_id: str, change: dict) -> dict:
        """The lifecycle endpoint: the only way a status changes."""
        return _body(await self._session.request("PATCH", f"/api/incidents/{incident_id}/status", json=change))


class InventoryApi:
    """Read only by construction: there is no method here that writes."""

    def __init__(self, session: _Session):
        self._session = session

    async def products(self, params: dict) -> list:
        return _body(await self._session.request("GET", "/inventory/products", params=params))

    async def product(self, product_id: int) -> dict:
        return _body(await self._session.request("GET", f"/inventory/products/{product_id}"))


def clients(base_url: str, email: str, password: str) -> tuple[IncidentsApi, InventoryApi]:
    session = _Session(base_url, email, password)
    return IncidentsApi(session), InventoryApi(session)
