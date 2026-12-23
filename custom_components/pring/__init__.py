"""Pring: self-hosted family location for Home Assistant."""
from __future__ import annotations

import voluptuous as vol

from homeassistant.const import CONF_TOKEN, CONF_URL, Platform
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .api import PringApi, PringError
from .const import DOMAIN
from .coordinator import PringConfigEntry, PringCoordinator

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.DEVICE_TRACKER, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async def location_at(call: ServiceCall) -> dict:
        device = dr.async_get(hass).async_get(call.data["device_id"])
        for entry in hass.config_entries.async_loaded_entries(DOMAIN):
            prefix = f"{entry.entry_id}_"
            for domain, ident in device.identifiers if device else ():
                if domain == DOMAIN and ident.startswith(prefix):
                    when = dt_util.as_utc(call.data["time"])  # no offset given = Home Assistant's own time zone
                    try:
                        r = await entry.runtime_data.api.at(int(ident.removeprefix(prefix)), int(when.timestamp() * 1000))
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
        raise ServiceValidationError("Choose a person from Pring")

    hass.services.async_register(
        DOMAIN, "location_at", location_at, supports_response=SupportsResponse.ONLY,
        schema=vol.Schema({vol.Required("device_id"): cv.string, vol.Required("time"): cv.datetime}))
    return True


def iso(ms: int) -> str:
    return dt_util.as_local(dt_util.utc_from_timestamp(ms / 1000)).isoformat(timespec="seconds")


async def async_setup_entry(hass: HomeAssistant, entry: PringConfigEntry) -> bool:
    api = PringApi(async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_TOKEN])
    c = entry.runtime_data = PringCoordinator(hass, entry, api)
    await c.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_create_background_task(hass, c.listen(), "pring live updates")
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PringConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
