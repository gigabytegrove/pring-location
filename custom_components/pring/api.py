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

    async def ping(self, person: int, loud: bool = False, message: str = "") -> None:
        await self.request("POST", f"people/{person}/ping", **({"json": {"loud": loud, "message": message}} if loud else {}))

    async def message(self, person: int | None, text: str) -> None:
        await self.request("POST", "messages", json={"to": person, "text": text})

    async def day_off(self, person: int, until: str) -> None:
        await self.request("PUT", f"people/{person}/off", json={"until": until})

    async def add_place(self, place: dict[str, Any]) -> None:
        await self.request("POST", "places", json=place)

    async def edit_place(self, place_id: int, place: dict[str, Any]) -> None:
        await self.request("PUT", f"places/{place_id}", json=place)

    async def delete_place(self, place_id: int) -> None:
        await self.request("DELETE", f"places/{place_id}")

    async def set_told(self, person: int, choice: dict[str, Any]) -> None:
        await self.request("PUT", f"people/{person}/told", json=choice)

    async def told(self, person: int) -> dict[str, Any]:
        return await self.request("GET", f"people/{person}/told")

    async def answer_suggestion(self, suggestion: int, answer: str) -> None:
        await self.request("POST", f"suggestions/{suggestion}", json={"answer": answer})

    async def allow_frame(self, origins: list[str]) -> str | None:
        """Lets Home Assistant's own pages show Pring. Answers with Pring's public address."""
        return (await self.request("PUT", "ha/frame", json={"origins": origins})).get("url")

    async def picture(self, path: str) -> tuple[bytes, str, bool] | None:
        """A map square or an icon, its type, and whether it may be kept. None when the server has no such picture."""
        try:
            async with self.session.get(f"{self.url}/{path}", headers=self._headers, timeout=aiohttp.ClientTimeout(total=20)) as r:
                if r.status != 200 or r.content_type not in ("image/png", "image/jpeg"):
                    return None
                return await r.read(), r.content_type, r.headers.get("X-Tile") != "draft"
        except (aiohttp.ClientError, asyncio.TimeoutError):
            return None

    async def at(self, person: int, ts: int) -> dict[str, Any]:
        return await self.request("GET", f"people/{person}/at", params={"ts": ts})

    def socket(self):
        return self.session.ws_connect(f"{self.url}/api/ws", headers=self._headers, heartbeat=30)
