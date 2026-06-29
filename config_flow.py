"""Config flow for E.ON Virtual Battery integration."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import selector

from .const import (
    CONF_EAN,
    CONF_CLIENT_SECRET,
    CONF_CLIENT_ID,
    CONF_BALANCE_ACTIVE,
    CONF_PRICE_VT,
    CONF_PRICE_NT,
    CONF_DIST_FEE_VT,
    CONF_DIST_FEE_NT,
    CONF_HDO_PSC,
    CONF_HDO_CODE_A,
    CONF_HDO_CODE_B,
    CONF_HDO_CODE_DP,
    CONF_HDO_SAZBA,
    CONF_HDO_RELAY,
    CONF_HDO_REGION,
    DOMAIN,
)
from .distribuce24.client import Distribuce24Client

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_CLIENT_ID): str,
        vol.Required(CONF_CLIENT_SECRET): str,
        vol.Required(CONF_EAN): str,
        vol.Required(CONF_BALANCE_ACTIVE, default=True): bool,
        vol.Required(CONF_PRICE_VT, default="4000"): str,
        vol.Required(CONF_PRICE_NT, default="3500"): str,
        vol.Required(CONF_DIST_FEE_VT, default="500"): str,
        vol.Required(CONF_DIST_FEE_NT, default="200"): str,
        vol.Required(CONF_HDO_PSC): str,
        vol.Required(CONF_HDO_CODE_A): str,
        vol.Required(CONF_HDO_CODE_B): str,
        vol.Required(CONF_HDO_CODE_DP): str,
        vol.Required(CONF_HDO_SAZBA, default="D57d"): str,
        vol.Required(CONF_HDO_RELAY, default="relé1-TAR"): str,
        vol.Required(CONF_HDO_REGION, default="V"): str,
    }
)


async def validate_input(hass: HomeAssistant, data: dict[str, Any]) -> dict[str, Any]:
    """Validate the user input allows us to connect."""
    client = Distribuce24Client(hass, data[CONF_CLIENT_ID], data[CONF_CLIENT_SECRET])
    
    # Run synchronous login in an executor
    success = await client.async_login()
    if not success:
        raise InvalidAuth

    # Verify EAN if possible (this is optional but good)
    # We could fetch meters and check if EAN exists.
    
    return {"title": f"E.ON VB ({data[CONF_EAN]})"}


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for E.ON Virtual Battery."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                info = await validate_input(self.hass, user_input)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                return self.async_create_entry(title=info["title"], data=user_input)

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_DATA_SCHEMA, errors=errors
        )


class CannotConnect(HomeAssistantError):
    """Error to indicate we cannot connect."""


class InvalidAuth(HomeAssistantError):
    """Error to indicate there is invalid auth."""
