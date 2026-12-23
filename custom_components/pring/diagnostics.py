"""Diagnostics without names, positions or tokens."""
from __future__ import annotations

from typing import Any


async def async_get_config_entry_diagnostics(hass, entry) -> dict[str, Any]:
    c = entry.runtime_data
    keep = ("paired", "gps", "battery", "charging", "last_seen", "phone", "app_version")
    return {"server_version": c.data["version"], "connected": c.last_update_success, "config": c.data["config"],
            "people": [{k: p.get(k) for k in keep} for p in c.data["people"].values()], "active_sos": len(c.data["sos"])}
