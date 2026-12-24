"""What the Pring dashboard cards need: their files, live data, map squares and icons, all through Home Assistant's own address."""
from __future__ import annotations

from pathlib import Path
import re
import secrets
from typing import Any

from aiohttp import web
import voluptuous as vol

from homeassistant.components import frontend, websocket_api
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.core import HomeAssistant, callback
from homeassistant.loader import async_get_integration

from .api import PringError
from .const import DOMAIN

FILES = "/pring_cards"


async def async_register(hass: HomeAssistant) -> None:
    await hass.http.async_register_static_paths([StaticPathConfig(FILES, str(Path(__file__).parent / "frontend"), True)])
    version = (await async_get_integration(hass, DOMAIN)).version
    frontend.add_extra_js_url(hass, f"{FILES}/pring-cards.js?v={version}")
    hass.http.register_view(PringPictures())
    websocket_api.async_register_command(hass, subscribe)
    websocket_api.async_register_command(hass, ping)


class PringPictures(HomeAssistantView):
    """Pictures can't send a login, so their address carries a key that only signed-in dashboards are given."""

    url = "/api/pring/{entry_id}/{path:.+}"
    name = "api:pring:pictures"
    requires_auth = False
    TILE = re.compile(r"tiles/(?:photo/|hybrid/)?\d{1,2}/\d{1,7}/\d{1,7}\.png")
    FACE = re.compile(r"face/(\d+)/([0-9a-f]{12})")

    async def get(self, request: web.Request, entry_id: str, path: str) -> web.Response:
        hass = request.app["hass"]
        entry = next((e for e in hass.config_entries.async_loaded_entries(DOMAIN) if e.entry_id == entry_id), None)
        if not entry or not secrets.compare_digest(request.query.get("key", "").encode(), entry.runtime_data.key.encode()):
            return web.Response(status=404)
        if self.TILE.fullmatch(path):
            source, keep = path, 86400
        elif m := self.FACE.fullmatch(path):
            source, keep = f"api/people/{m[1]}/face/{m[2]}", 31536000
        else:
            return web.Response(status=404)
        picture = await entry.runtime_data.api.picture(source)
        if picture is None:
            return web.Response(status=404)
        body, kind, final = picture
        return web.Response(body=body, content_type=kind, headers={"Cache-Control": f"private, max-age={keep if final else 60}", "X-Content-Type-Options": "nosniff"})


@websocket_api.websocket_command({vol.Required("type"): "pring/subscribe"})
@callback
def subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Live people, places and calls for help, for as long as a card is on screen."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)

    @callback
    def send(*_: Any) -> None:
        servers = [{"id": e.entry_id, "key": e.runtime_data.key, "ok": e.runtime_data.last_update_success, "config": d["config"], "places": d["places"],
                    "people": list(d["people"].values()), "sos": list(d["sos"].values())} for e in entries if (d := e.runtime_data.data)]
        connection.send_message(websocket_api.event_message(msg["id"], {"servers": servers}))

    stops = [e.runtime_data.async_add_listener(send) for e in entries]
    connection.subscriptions[msg["id"]] = lambda: [s() for s in stops]
    connection.send_result(msg["id"])
    send()


@websocket_api.websocket_command({vol.Required("type"): "pring/ping", vol.Required("server"): str, vol.Required("person"): int,
                                  vol.Optional("loud", default=False): bool, vol.Optional("message", default=""): vol.All(str, vol.Length(max=140))})
@websocket_api.async_response
async def ping(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    entry = next((e for e in hass.config_entries.async_loaded_entries(DOMAIN) if e.entry_id == msg["server"]), None)
    if not entry:
        return connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "That Pring server isn't connected")
    try:
        await entry.runtime_data.api.ping(msg["person"], msg["loud"], msg["message"])
    except PringError as e:
        return connection.send_error(msg["id"], websocket_api.ERR_HOME_ASSISTANT_ERROR, str(e))
    connection.send_result(msg["id"])
