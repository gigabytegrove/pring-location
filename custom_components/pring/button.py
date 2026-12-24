"""Ping a person's phone, or make it ring even on silent."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError

from .api import PringError
from .entity import PringEntity, add_for_each_person


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    add_for_each_person(entry, async_add_entities, lambda c, uid: [PringPing(c, uid, "ping"), PringPing(c, uid, "ring")])


class PringPing(PringEntity, ButtonEntity):
    async def async_press(self) -> None:
        try:
            await self.coordinator.api.ping(self.uid, loud=self._attr_translation_key == "ring")
        except PringError as e:
            raise HomeAssistantError(f"Could not ping {self.person.get('name')}: {e}") from e
