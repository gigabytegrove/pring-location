"""Place, time there, battery and last update."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfSpeed, UnitOfTime
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util
from datetime import timedelta

from .coordinator import place_name
from .entity import PringEntity, add_for_each_person


def when(ms: int | None):
    return dt_util.utc_from_timestamp(ms // 1000) if ms else None


def since(p: dict):
    return when((p.get("spot") or {}).get("since"))


@dataclass(frozen=True, kw_only=True)
class PringSensor(SensorEntityDescription):
    value: Callable[[dict[str, Any]], Any]
    ticks: bool = False


SENSORS = (
    PringSensor(key="place", value=place_name),
    PringSensor(key="arrived", device_class=SensorDeviceClass.TIMESTAMP, value=since),
    PringSensor(key="time_there", device_class=SensorDeviceClass.DURATION, native_unit_of_measurement=UnitOfTime.MINUTES,
                state_class=SensorStateClass.MEASUREMENT, ticks=True,
                value=lambda p: int((dt_util.utcnow() - s).total_seconds() // 60) if (s := since(p)) else None),
    PringSensor(key="arriving", device_class=SensorDeviceClass.TIMESTAMP, value=lambda p: when((p.get("trip") or {}).get("eta"))),
    PringSensor(key="destination", value=lambda p: (p.get("trip") or {}).get("name") or None),
    PringSensor(key="speed", device_class=SensorDeviceClass.SPEED, native_unit_of_measurement=UnitOfSpeed.METERS_PER_SECOND,
                state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=0,
                value=lambda p: (p.get("fix") or {}).get("speed")),
    PringSensor(key="battery", device_class=SensorDeviceClass.BATTERY, native_unit_of_measurement=PERCENTAGE,
                state_class=SensorStateClass.MEASUREMENT, entity_category=EntityCategory.DIAGNOSTIC,
                value=lambda p: p.get("battery")),
    PringSensor(key="last_seen", device_class=SensorDeviceClass.TIMESTAMP, entity_category=EntityCategory.DIAGNOSTIC,
                entity_registry_enabled_default=False, value=lambda p: when(p.get("last_seen"))),
)


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    add_for_each_person(entry, async_add_entities, lambda c, uid: [PringSensorEntity(c, uid, d) for d in SENSORS])


class PringSensorEntity(PringEntity, SensorEntity):
    entity_description: PringSensor

    def __init__(self, coordinator, uid: int, description: PringSensor) -> None:
        super().__init__(coordinator, uid, description.key)
        self.entity_description = description

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self.entity_description.ticks:
            self.async_on_remove(async_track_time_interval(
                self.hass, lambda _: self.schedule_update_ha_state(), timedelta(minutes=1)))

    @property
    def native_value(self):
        return self.entity_description.value(self.person)
