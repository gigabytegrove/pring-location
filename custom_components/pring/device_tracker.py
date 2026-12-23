"""Where each person is."""
from __future__ import annotations

from typing import Any

from homeassistant.components.device_tracker import SourceType, TrackerEntity

from .coordinator import place_name
from .entity import PringEntity, add_for_each_person


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    add_for_each_person(entry, async_add_entities, lambda c, uid: [PringTracker(c, uid, "location")])


class PringTracker(PringEntity, TrackerEntity):
    _attr_name = None
    _attr_source_type = SourceType.GPS

    @property
    def _fix(self) -> dict[str, Any]:
        return self.person.get("fix") or {}

    @property
    def latitude(self) -> float | None:
        return self._fix.get("lat")

    @property
    def longitude(self) -> float | None:
        return self._fix.get("lon")

    @property
    def location_accuracy(self) -> int:
        return round(self._fix.get("acc") or 0)

    @property
    def battery_level(self) -> int | None:
        return self.person.get("battery")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"place": place_name(self.person), "speed_mps": self._fix.get("speed"),
                "course": self._fix.get("bearing"), "altitude": self._fix.get("alt")}
