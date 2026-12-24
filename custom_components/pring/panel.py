"""Pring's own pages in Home Assistant's sidebar: everything the web page can do, without leaving Home Assistant."""
from __future__ import annotations

import logging
import re

from yarl import URL

from homeassistant.components import frontend
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.network import NoURLAvailableError, get_url

from .api import PringError
from .const import CONF_PANEL
from .coordinator import PringConfigEntry

_LOGGER = logging.getLogger(__name__)


def own_origins(hass: HomeAssistant) -> list[str]:
    """Every address this Home Assistant is opened with, as far as it knows. Pring lets only these show its pages."""
    port = hass.http.server_port if hass.http else 8123
    found = [hass.config.internal_url, hass.config.external_url, f"http://homeassistant.local:{port}"]
    for external in (True, False):
        try:
            found.append(get_url(hass, allow_external=external, allow_internal=not external, allow_cloud=external))
        except NoURLAvailableError:
            pass
    origins = {str(URL(u).origin()) for u in found if u}
    return sorted(o for o in origins if re.fullmatch(r"https?://[A-Za-z0-9.\-]+(:\d{1,5})?", o))[:5]


async def async_show(hass: HomeAssistant, entry: PringConfigEntry) -> None:
    """Adds the sidebar page, unless it is switched off in the options."""
    if not entry.options.get(CONF_PANEL, True):
        return
    try:
        url = await entry.runtime_data.api.allow_frame(own_origins(hass)) or entry.data[CONF_URL]
    except PringError as e:  # a server from before 1.10 can't be shown inside another page
        _LOGGER.info("The Pring page is not in the sidebar: %s", e)
        return
    path = "pring" if "pring" not in hass.data.get(frontend.DATA_PANELS, {}) else f"pring-{entry.entry_id[-6:].lower()}"
    frontend.async_register_built_in_panel(hass, "iframe", entry.title, "mdi:map-marker-account", frontend_url_path=path, config={"url": url})
    entry.async_on_unload(lambda: frontend.async_remove_panel(hass, path))
