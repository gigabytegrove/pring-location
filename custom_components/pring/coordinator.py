"""Keeps a live copy of the server's state over a WebSocket."""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import PringApi, PringAuthError, PringError
from .const import DOMAIN, EVENT_ALERT, EVENT_PING, EVENT_PLACE, EVENT_SOS, EVENT_SUGGESTION

_LOGGER = logging.getLogger(__name__)
ALERTS = ("low_battery", "quiet", "back", "location_off", "missing", "there", "checkin", "trip", "trip_end", "speed")
type PringConfigEntry = ConfigEntry[PringCoordinator]


def place_name(person: dict[str, Any]) -> str | None:
    spot = person.get("spot")
    if not spot:
        return None
    return {"place": spot["name"], "stop": "Stopped"}.get(spot["kind"], "Moving")


class PringCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    config_entry: PringConfigEntry

    def __init__(self, hass: HomeAssistant, entry: PringConfigEntry, api: PringApi) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN)
        self.api = api
        self.key = secrets.token_urlsafe(16)  # lets the browser load pictures, which can't send a login

    @staticmethod
    def _shape(msg: dict[str, Any]) -> dict[str, Any]:
        return {"people": {p["id"]: p for p in msg["people"]}, "sos": {s["id"]: s for s in msg["sos"]},
                "places": msg.get("places", []), "config": msg["config"], "version": msg["version"]}

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return self._shape(await self.api.state())
        except PringAuthError as e:
            raise ConfigEntryAuthFailed(str(e)) from e
        except PringError as e:
            raise UpdateFailed(str(e)) from e

    async def listen(self) -> None:
        """Stay connected until the entry is unloaded."""
        delay = 1
        while True:
            try:
                async with self.api.socket() as ws:
                    async for m in ws:
                        if m.type is aiohttp.WSMsgType.TEXT:
                            delay = 1
                            try:
                                self.handle(json.loads(m.data))
                            except Exception:  # one bad message must not stop updates
                                _LOGGER.exception("Could not process a message from Pring")
                    if ws.close_code == 4401:
                        self.config_entry.async_start_reauth(self.hass)
                        self.async_set_update_error(PringError("Pring disconnected this Home Assistant"))
                        return
                err: Exception = PringError("Connection to Pring closed")
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
                err = e
            self.async_set_update_error(err)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)

    def handle(self, msg: dict[str, Any]) -> None:
        kind, old = msg["type"], self.data
        if kind == "state":
            new = self._shape(msg)
            for p in new["people"].values():
                self._place_event(old["people"].get(p["id"]), p)
            for sid, s in new["sos"].items():
                if sid not in old["sos"]:
                    self._sos_event(s)
            for sid, s in old["sos"].items():
                if sid not in new["sos"]:
                    self._sos_event(s, active=False)
            self._remove_gone(new)
            self.async_set_updated_data(new)
        elif kind == "person":
            p = msg["person"]
            self._place_event(old["people"].get(p["id"]), p)
            self.async_set_updated_data({**old, "people": {**old["people"], p["id"]: p}})
        elif kind == "sos":
            s, active = msg["sos"], dict(old["sos"])
            known = s["id"] in active
            if s["ended"]:
                active.pop(s["id"], None)
            else:
                active[s["id"]] = s
            if known == bool(s["ended"]):  # newly raised, or newly ended; not a receipt update
                self._sos_event(s, active=not s["ended"])
            self.async_set_updated_data({**old, "sos": active})
        elif kind == "event" and msg["event"]["kind"] in ALERTS:
            e = msg["event"]
            self.hass.bus.async_fire(EVENT_ALERT, {"person": e["name"], "person_id": e["user_id"], "kind": e["kind"], "value": e["value"],
                                                   "place": e.get("place") or e.get("note"), "message": e.get("note") if e["kind"] == "checkin" else None})
        elif kind == "suggest" and msg["suggestion"]:
            g = msg["suggestion"]
            self.hass.bus.async_fire(EVENT_SUGGESTION, {"person": g["name"], "person_id": g["user_id"], "suggestion": g["id"], "visits": g["visits"],
                                                        "latitude": g["lat"], "longitude": g["lon"], "address": g["address"]})
        elif kind == "ping_update" and msg["ping"]["answered"]:
            p = old["people"].get(msg["ping"]["to_user"], {})
            self.hass.bus.async_fire(EVENT_PING, {"person": p.get("name"), "person_id": msg["ping"]["to_user"],
                                                  "from": msg["ping"]["from_name"]})

    def _place_event(self, old: dict | None, new: dict) -> None:
        if not old or not old.get("spot") or not new.get("spot"):
            return
        a, b = (x["spot"]["name"] if x["spot"]["kind"] == "place" else None for x in (old, new))
        if a != b:
            self.hass.bus.async_fire(EVENT_PLACE, {"person": new["name"], "person_id": new["id"], "from": a, "to": b})

    def _sos_event(self, s: dict, active: bool = True) -> None:
        fix = (self.data["people"].get(s["user_id"]) or {}).get("fix") or s
        self.hass.bus.async_fire(EVENT_SOS, {"person": s["name"], "person_id": s["user_id"], "active": active, "reason": s.get("reason", "help"),
                                             "latitude": fix.get("lat"), "longitude": fix.get("lon")})

    def _remove_gone(self, new: dict) -> None:
        reg, eid = dr.async_get(self.hass), self.config_entry.entry_id
        for d in dr.async_entries_for_config_entry(reg, eid):
            if not any((DOMAIN, f"{eid}_{uid}") in d.identifiers for uid in new["people"]):
                reg.async_update_device(d.id, remove_config_entry_id=eid)
