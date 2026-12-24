"""Set up Pring from the UI with a one-time code."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from yarl import URL

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.const import CONF_TOKEN, CONF_URL
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import PringApi, PringAuthError, PringError
from .const import CONF_CODE, CONF_PANEL, DOMAIN


class PringConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(entry: ConfigEntry) -> PringOptions:
        return PringOptions()

    async def _pair(self, url: str, code: str) -> tuple[dict[str, Any] | None, dict[str, str]]:
        try:
            label = f"Home Assistant ({self.hass.config.location_name})"[:80]
            return await PringApi(async_get_clientsession(self.hass), url).pair(code, label), {}
        except PringAuthError:
            return None, {CONF_CODE: "invalid_code"}
        except PringError:
            return None, {"base": "cannot_connect"}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                url = URL(user_input[CONF_URL].strip())
                if url.scheme not in ("http", "https") or not url.host:
                    raise ValueError
            except ValueError:
                errors[CONF_URL] = "invalid_url"
            else:
                base = str(url.origin())
                self._async_abort_entries_match({CONF_URL: base})
                res, errors = await self._pair(base, user_input[CONF_CODE])
                if res:
                    return self.async_create_entry(title=res["name"], data={CONF_URL: base, CONF_TOKEN: res["token"]})
        schema = vol.Schema({vol.Required(CONF_URL): str, vol.Required(CONF_CODE): str})
        return self.async_show_form(step_id="user", errors=errors,
                                    data_schema=self.add_suggested_values_to_schema(schema, user_input))

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The server moved or got a public address. The connection itself stays."""
        entry, errors = self._get_reconfigure_entry(), {}
        if user_input is not None:
            try:
                url = URL(user_input[CONF_URL].strip())
                if url.scheme not in ("http", "https") or not url.host:
                    raise ValueError
                base = str(url.origin())
                await PringApi(async_get_clientsession(self.hass), base, entry.data[CONF_TOKEN]).state()
            except ValueError:
                errors[CONF_URL] = "invalid_url"
            except PringAuthError:
                errors["base"] = "other_server"
            except PringError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_URL: base})
        return self.async_show_form(step_id="reconfigure", errors=errors, data_schema=self.add_suggested_values_to_schema(
            vol.Schema({vol.Required(CONF_URL): str}), user_input or {CONF_URL: entry.data[CONF_URL]}))

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None and self.source == SOURCE_REAUTH:
            entry = self._get_reauth_entry()
            res, errors = await self._pair(entry.data[CONF_URL], user_input[CONF_CODE])
            if res:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_TOKEN: res["token"]})
        return self.async_show_form(step_id="reauth_confirm", errors=errors,
                                    data_schema=vol.Schema({vol.Required(CONF_CODE): str}))


class PringOptions(OptionsFlowWithReload):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(step_id="init", data_schema=vol.Schema(
            {vol.Required(CONF_PANEL, default=self.config_entry.options.get(CONF_PANEL, True)): bool}))
