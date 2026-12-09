"""Configurazione da interfaccia."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD

from . import new_session
from .api import UnipolMoveApi, UnipolMoveApiError, UnipolMoveAuthError
from .const import CONF_CONTRACT_ID, CONF_HOLDER, CONF_PLATES, DOMAIN
from .coordinator import parse_plates

_LOGGER = logging.getLogger(__name__)

SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): str,
        vol.Required(CONF_PASSWORD): str,
        vol.Required(CONF_CONTRACT_ID): str,
    }
)
_CONTRACT_RE = re.compile(r"^[A-Z0-9]{6,20}$")


class UnipolMoveConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return UnipolMoveOptionsFlow()

    async def _validate(self, email: str, password: str, contract: str) -> str | None:
        api = UnipolMoveApi(new_session(self.hass), email, password, contract)
        try:
            await api.validate()
        except UnipolMoveAuthError as err:
            _LOGGER.warning("Login Unipol Move rifiutato: %s", err)
            return "invalid_auth"
        except UnipolMoveApiError as err:
            _LOGGER.warning("Unipol Move non raggiungibile: %s", err)
            return "contract_not_found" if "404" in str(err) else "cannot_connect"
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Errore inatteso")
            return "unknown"
        return None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            contract = re.sub(r"\s", "", user_input[CONF_CONTRACT_ID]).upper()
            if not _CONTRACT_RE.match(contract):
                errors[CONF_CONTRACT_ID] = "invalid_contract"
            else:
                await self.async_set_unique_id(contract)
                self._abort_if_unique_id_configured()
                if (error := await self._validate(email, user_input[CONF_PASSWORD], contract)) is None:
                    return self.async_create_entry(
                        title=f"Unipol Move ({contract})",
                        data={CONF_EMAIL: email, CONF_PASSWORD: user_input[CONF_PASSWORD], CONF_CONTRACT_ID: contract},
                    )
                errors["base"] = error
        return self.async_show_form(
            step_id="user", data_schema=self.add_suggested_values_to_schema(SCHEMA, user_input), errors=errors
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            error = await self._validate(entry.data[CONF_EMAIL], user_input[CONF_PASSWORD], entry.data[CONF_CONTRACT_ID])
            if error is None:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]})
            errors["base"] = error
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=vol.Schema({vol.Required(CONF_PASSWORD): str}), errors=errors
        )


class UnipolMoveOptionsFlow(OptionsFlow):
    """Targhe da seguire anche senza pedaggi recenti (es. un'auto ferma da mesi)."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            plates = ", ".join(parse_plates(user_input.get(CONF_PLATES, "")))
            holder = user_input.get(CONF_HOLDER, "").strip()
            return self.async_create_entry(data={CONF_PLATES: plates, CONF_HOLDER: holder})
        opts = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_PLATES, default=opts.get(CONF_PLATES, "")): str,
                    vol.Optional(CONF_HOLDER, default=opts.get(CONF_HOLDER, "")): str,
                }
            ),
        )
