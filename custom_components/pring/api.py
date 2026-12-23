"""Client for the Pring server."""
from __future__ import annotations

import asyncio
from typing import Any

import aiohttp


class PringError(Exception):
    """The server could not be reached or answered with an error."""


class PringAuthError(PringError):
    """The server no longer accepts our connection."""


class PringApi:
    def __init__(self, session: aiohttp.ClientSession, url: str, token: str | None = None) -> None:
        self.session, self.url, self.token = session, url.rstrip("/"), token

    @property
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    async def request(self, method: str, path: str, **kw: Any) -> dict[str, Any]:
        try:
            async with self.session.request(method, f"{self.url}/api/{path}", headers=self._headers,
                                            timeout=aiohttp.ClientTimeout(total=20), **kw) as r:
                data = await r.json(content_type=None)
                if r.status in (401, 403):
                    raise PringAuthError(data.get("detail", "Not allowed"))
                if r.status >= 400:
                    raise PringError(str(data.get("detail", r.status)))
                return data
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, AttributeError) as e:
            raise PringError(f"Can't reach Pring: {e or type(e).__name__}") from e

    async def pair(self, code: str, label: str) -> dict[str, Any]:
        return await self.request("POST", "pair", json={"code": code, "kind": "ha", "label": label})

    async def state(self) -> dict[str, Any]:
        return await self.request("GET", "state")

    async def ping(self, person: int) -> None:
        await self.request("POST", f"people/{person}/ping")

    async def at(self, person: int, ts: int) -> dict[str, Any]:
        return await self.request("GET", f"people/{person}/at", params={"ts": ts})

    def socket(self):
        return self.session.ws_connect(f"{self.url}/api/ws", headers=self._headers, heartbeat=30)
