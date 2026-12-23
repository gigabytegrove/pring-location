"""Call for help, and whether the phone is reporting."""
from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util
from datetime import datetime, timedelta

from .entity import PringEntity, add_for_each_person


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    add_for_each_person(entry, async_add_entities, lambda c, uid: [PringSos(c, uid, "sos"), PringOnline(c, uid, "online")])


class PringSos(PringEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.SAFETY  # on = unsafe

    @property
    def _alert(self) -> dict[str, Any] | None:
        return next((s for s in self.coordinator.data["sos"].values() if s["user_id"] == self.uid), None)

    @property
    def is_on(self) -> bool:
        return self._alert is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        s = self._alert
        if not s:
            return {}
        return {"since": dt_util.utc_from_timestamp(s["started"] / 1000).isoformat(),
                "responding": [p["name"] for p in s["people"] if p["responding"]],
                "reached": [p["name"] for p in s["people"] if p["delivered"]]}


class PringOnline(PringEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()

        @callback
        def recheck(_: datetime) -> None:
            self.async_write_ha_state()

        self.async_on_remove(async_track_time_interval(self.hass, recheck, timedelta(minutes=1)))

    @property
    def is_on(self) -> bool:
        seen = self.person.get("last_seen")
        limit = self.coordinator.data["config"]["offline_after_s"]
        return bool(seen) and dt_util.utcnow().timestamp() - seen / 1000 < limit
