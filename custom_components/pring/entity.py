"""Base entity: one Home Assistant device per person."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import PringConfigEntry, PringCoordinator


class PringEntity(CoordinatorEntity[PringCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: PringCoordinator, uid: int, key: str) -> None:
        super().__init__(coordinator)
        self.uid = uid
        eid = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{eid}_{uid}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{eid}_{uid}")}, name=self.person["name"], manufacturer="Pring",
            model=self.person.get("phone"), sw_version=self.person.get("app_version"),
            configuration_url=coordinator.api.url)

    @property
    def person(self) -> dict[str, Any]:
        return self.coordinator.data["people"].get(self.uid, {})

    @property
    def available(self) -> bool:
        return super().available and bool(self.person)


def add_for_each_person(entry: PringConfigEntry, add: Callable, make: Callable[[PringCoordinator, int], Iterable[Entity]]) -> None:
    """Create entities now, and later for anyone added on the server."""
    c, known = entry.runtime_data, set()

    @callback
    def check() -> None:
        known.intersection_update(c.data["people"])
        fresh = [uid for uid in c.data["people"] if uid not in known]
        known.update(fresh)
        if fresh:
            add([e for uid in fresh for e in make(c, uid)])

    check()
    entry.async_on_unload(c.async_add_listener(check))
