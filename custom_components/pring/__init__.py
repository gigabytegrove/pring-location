"""Pring: self-hosted family location for Home Assistant."""
from __future__ import annotations

from contextlib import suppress

import voluptuous as vol

from homeassistant.const import ATTR_NAME, CONF_TOKEN, CONF_URL, EVENT_CORE_CONFIG_UPDATE, Platform
from homeassistant.core import Event, HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .api import PringApi, PringError
from .const import CONF_PANEL, DOMAIN
from .coordinator import PringConfigEntry, PringCoordinator
from .panel import async_show, own_origins
from .web import async_register

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.DEVICE_TRACKER, Platform.SENSOR, Platform.SWITCH]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


def chosen(hass: HomeAssistant, device_id: str) -> tuple[PringApi, int]:
    """The server and person behind a device picked in an action."""
    device = dr.async_get(hass).async_get(device_id)
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        prefix = f"{entry.entry_id}_"
        for domain, ident in device.identifiers if device else ():
            if domain == DOMAIN and ident.startswith(prefix):
                return entry.runtime_data.api, int(ident.removeprefix(prefix))
    raise ServiceValidationError("Choose a person from Pring")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    await async_register(hass)

    async def location_at(call: ServiceCall) -> dict:
        api, person = chosen(hass, call.data["device_id"])
        when = dt_util.as_utc(call.data["time"])  # no offset given = Home Assistant's own time zone
        try:
            r = await api.at(person, int(when.timestamp() * 1000))
        except PringError as e:
            raise HomeAssistantError(str(e)) from e
        seg = r["segment"] or {}
        stay = seg.get("kind") == "stay"
        return {
            "latitude": r["lat"], "longitude": r["lon"], "accuracy_m": r["acc"], "match": r["kind"],
            "place": seg.get("name") if stay else None,
            "activity": {"stay": "stopped", "trip": "moving", "gap": "no_data"}.get(seg.get("kind")),
            "arrived": iso(seg["start"]) if stay else None, "left": iso(seg["end"]) if stay else None,
            "duration_min": round((seg["end"] - seg["start"]) / 60000) if stay else None,
        }

    async def ring(call: ServiceCall) -> None:
        api, person = chosen(hass, call.data["device_id"])
        try:
            await api.ping(person, True, call.data["message"])
        except PringError as e:
            raise HomeAssistantError(str(e)) from e

    async def send_message(call: ServiceCall) -> None:
        if call.data.get("device_id"):
            to = [chosen(hass, call.data["device_id"])]
        else:
            to = [(e.runtime_data.api, None) for e in hass.config_entries.async_loaded_entries(DOMAIN)]
        try:
            for api, person in to:
                await api.message(person, call.data["message"])
        except PringError as e:
            raise HomeAssistantError(str(e)) from e

    text = vol.All(cv.string, vol.Length(max=140))
    hass.services.async_register(DOMAIN, "ring", ring, schema=vol.Schema({vol.Required("device_id"): cv.string, vol.Optional("message", default=""): text}))
    hass.services.async_register(DOMAIN, "send_message", send_message, schema=vol.Schema(
        {vol.Optional("device_id"): cv.string, vol.Required("message"): vol.All(cv.string, vol.Length(min=1, max=500))}))
    hass.services.async_register(
        DOMAIN, "location_at", location_at, supports_response=SupportsResponse.ONLY,
        schema=vol.Schema({vol.Required("device_id"): cv.string, vol.Required("time"): cv.datetime}))

    async def who_is_told(call: ServiceCall) -> dict:
        api, person = chosen(hass, call.data["device_id"])
        try:
            r = await api.told(person)
        except PringError as e:
            raise HomeAssistantError(str(e)) from e
        names = {p["id"]: p["name"] for p in r["people"]}
        hears = lambda t, k: [names[i] for i in t[k] if i not in t["muted"]]
        return {"places": {t["name"] or "All other places": {"arrives": hears(t, "arrive"), "leaves": hears(t, "leave")} for t in r["topics"] if t["topic"] == "place"}} | {
            t["topic"]: hears(t, "who") for t in r["topics"] if t["topic"] != "place"}

    hass.services.async_register(DOMAIN, "who_is_told", who_is_told, supports_response=SupportsResponse.ONLY, schema=vol.Schema({vol.Required("device_id"): cv.string}))
    _register_admin(hass)
    return True


CATEGORIES = ["home", "family", "health", "school", "work", "store", "food", "fitness", "outdoors", "worship", "services", "travel", "fun", "other"]
ABOUT = ["arrivals", "trips", "checkins", "battery", "quiet", "routines", "speed"]
WHEN = {"both": ("arrive", "leave"), "arrives": ("arrive",), "leaves": ("leave",)}


def _entry(hass: HomeAssistant) -> PringConfigEntry:
    """Places belong to a server. With one server, which is nearly always, there is nothing to choose."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if len(entries) != 1:
        raise ServiceValidationError("Pring is not connected" if not entries else "This action needs exactly one Pring server")
    return entries[0]


def _place(entry: PringConfigEntry, name: str) -> dict:
    found = [p for p in entry.runtime_data.data["places"] if p["name"].casefold() == name.strip().casefold()]
    if len(found) != 1:
        raise ServiceValidationError(f"There is no place called {name} in Pring" if not found else f"There are {len(found)} places called {name} in Pring. Rename one first")
    return found[0]


def _register_admin(hass: HomeAssistant) -> None:
    """What only Home Assistant's own admins, and automations, may do."""

    def says(work):
        async def run(call: ServiceCall) -> None:
            try:
                await work(call.data)
            except PringError as e:
                raise HomeAssistantError(str(e)) from e
        return run

    def picked(d: dict) -> dict:
        out = {k: d[k] for k in ("category", "alerts", "friends") if k in d}
        if loc := d.get("location"):
            out |= {"lat": loc["latitude"], "lon": loc["longitude"]} | ({"radius": min(max(loc["radius"], 30), 5000)} if loc.get("radius") else {})
        return out

    async def add_place(d: dict) -> None:
        await _entry(hass).runtime_data.api.add_place({"name": d[ATTR_NAME], "radius": 100} | picked(d))

    async def update_place(d: dict) -> None:
        entry = _entry(hass)
        p = _place(entry, d["place"])
        now = {k: p[k] for k in ("name", "lat", "lon", "radius", "icon", "category")} | {"friends": bool(p.get("friends")), "alerts": bool(p["alerts"])}
        await entry.runtime_data.api.edit_place(p["id"], now | picked(d) | ({"name": d[ATTR_NAME]} if ATTR_NAME in d else {}))

    async def remove_place(d: dict) -> None:
        entry = _entry(hass)
        await entry.runtime_data.api.delete_place(_place(entry, d["place"])["id"])

    async def set_alerts(d: dict) -> None:
        api, person = chosen(hass, d["device_id"])
        tell = []
        for x in d["tell"]:
            other, who = chosen(hass, x)
            if other is not api:
                raise ServiceValidationError("Everyone has to be on the same Pring server")
            tell.append(who)
        if d["about"] != "arrivals":
            return await api.set_told(person, {"topic": d["about"], "who": tell})
        entry = next(e for e in hass.config_entries.async_loaded_entries(DOMAIN) if e.runtime_data.api is api)
        place = _place(entry, d["place"])["id"] if d.get("place") else 0
        return await api.set_told(person, {"topic": "place", "place_id": place} | {k: tell for k in WHEN[d["when"]]})

    async def dismiss_suggestion(d: dict) -> None:
        await _entry(hass).runtime_data.api.answer_suggestion(d["suggestion"], "no")

    name = vol.All(cv.string, vol.Length(min=1, max=60))
    details = {vol.Optional("category"): vol.In(CATEGORIES), vol.Optional("alerts"): cv.boolean, vol.Optional("friends"): cv.boolean}
    spot = vol.Schema({vol.Required("latitude"): cv.latitude, vol.Required("longitude"): cv.longitude, vol.Optional("radius"): vol.Coerce(float)})
    for service, work, schema in (
        ("add_place", add_place, {vol.Required(ATTR_NAME): name, vol.Required("location"): spot} | details),
        ("update_place", update_place, {vol.Required("place"): name, vol.Optional(ATTR_NAME): name, vol.Optional("location"): spot} | details),
        ("remove_place", remove_place, {vol.Required("place"): name}),
        ("set_alerts", set_alerts, {vol.Required("device_id"): cv.string, vol.Optional("about", default="arrivals"): vol.In(ABOUT), vol.Optional("place"): cv.string,
                                    vol.Optional("when", default="both"): vol.In(list(WHEN)), vol.Optional("tell", default=[]): vol.All(cv.ensure_list, [cv.string])}),
        ("dismiss_suggestion", dismiss_suggestion, {vol.Required("suggestion"): vol.Coerce(int)}),
    ):
        async_register_admin_service(hass, DOMAIN, service, says(work), vol.Schema(schema))


def iso(ms: int) -> str:
    return dt_util.as_local(dt_util.utc_from_timestamp(ms / 1000)).isoformat(timespec="seconds")


async def async_setup_entry(hass: HomeAssistant, entry: PringConfigEntry) -> bool:
    api = PringApi(async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_TOKEN])
    c = entry.runtime_data = PringCoordinator(hass, entry, api)
    await c.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_create_background_task(hass, c.listen(), "pring live updates")
    await async_show(hass, entry)

    async def moved(_: Event) -> None:
        """Home Assistant got another address, so another address has to be let in."""
        if entry.options.get(CONF_PANEL, True):
            with suppress(PringError):
                await api.allow_frame(own_origins(hass))

    entry.async_on_unload(hass.bus.async_listen(EVENT_CORE_CONFIG_UPDATE, moved))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PringConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
