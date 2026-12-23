"""Ping a person's phone."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError

from .api import PringError
from .entity import PringEntity, add_for_each_person


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    add_for_each_person(entry, async_add_entities, lambda c, uid: [PringPing(c, uid, "ping")])


class PringPing(PringEntity, ButtonEntity):
    async def async_press(self) -> None:
        try:
            await self.coordinator.api.ping(self.uid)
        except PringError as e:
            raise HomeAssistantError(f"Could not ping {self.person.get('name')}: {e}") from e
