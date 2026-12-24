"""Day off: nobody is told that this person didn't arrive."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.exceptions import HomeAssistantError

from .api import PringError
from .entity import PringEntity, add_for_each_person


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    add_for_each_person(entry, async_add_entities, lambda c, uid: [PringDayOff(c, uid, "day_off")])


class PringDayOff(PringEntity, SwitchEntity):
    @property
    def is_on(self) -> bool:
        return bool(self.person.get("off_until"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"until": self.person.get("off_until")}

    async def _set(self, until: str) -> None:
        try:
            await self.coordinator.api.day_off(self.uid, until)
        except PringError as e:
            raise HomeAssistantError(str(e)) from e

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set("today")

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set("")
