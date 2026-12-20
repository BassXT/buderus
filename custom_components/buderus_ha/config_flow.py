from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)

from .api import BuderusApiError, BuderusAuthError, BuderusPointTClient
from .auth import (
    BuderusOAuthClient,
    build_authorization_url,
    create_code_verifier,
    create_state,
    parse_authorization_response,
)
from .const import (
    CONF_ACCESS_TOKEN,
    CONF_CONFIG_INTERVAL,
    CONF_DYNAMIC_INTERVAL,
    CONF_EMON_INTERVAL,
    CONF_EXPIRES_AT,
    CONF_FAST_INTERVAL,
    CONF_GATEWAY_ID,
    CONF_POLL_DHW,
    CONF_REFRESH_TOKEN,
    CONF_STATS_INTERVAL,
    DEFAULT_OPTIONS,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required("redirect_url"): str,
        vol.Optional(CONF_GATEWAY_ID): str,
    }
)


async def validate_input(
    hass: HomeAssistant,
    token_data: dict[str, Any],
    data: dict[str, Any],
) -> dict[str, str]:
    session = async_get_clientsession(hass)
    client = BuderusPointTClient(session, token_data[CONF_ACCESS_TOKEN])

    gateway_id = data.get(CONF_GATEWAY_ID)
    if not gateway_id:
        gateways = await client.get_gateways()
        if not gateways:
            raise BuderusApiError("No gateways found")
        gateway_id = str(gateways[0]["deviceId"])

    gateway = await client.get_gateway(gateway_id)
    await client.get_resource(gateway_id, "/system/info")

    title = f"Buderus {gateway.get('deviceType', 'gateway')} {gateway_id}"
    return {"gateway_id": gateway_id, "title": title}


class BuderusConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for the Buderus MX300 integration."""

    VERSION = 1
    _authorization_url: str
    _code_verifier: str
    _state: str
    _reauth_entry: config_entries.ConfigEntry | None = None

    async def async_step_reauth(
        self,
        entry_data: Mapping[str, Any],
    ) -> config_entries.ConfigFlowResult:
        """Re-authenticate an existing entry whose refresh token no longer works.

        Home Assistant enters this step when the integration raises ConfigEntryAuthFailed, i.e. when the
        provider refuses the stored refresh token (observed: 400 invalid_grant after a refresh whose
        result could not be persisted). The user step is reused on purpose — the SingleKey dance is
        identical — which also keeps this patch out of the step translations.
        """
        self._reauth_entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        return await self.async_step_user()

    def _ensure_authorization_context(self) -> None:
        if hasattr(self, "_authorization_url"):
            return
        self._code_verifier = create_code_verifier()
        self._state = create_state()
        self._authorization_url = build_authorization_url(self._code_verifier, self._state)

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        self._ensure_authorization_context()
        errors: dict[str, str] = {}

        if user_input is not None:
            try:
                code = parse_authorization_response(user_input["redirect_url"], self._state)
                session = async_get_clientsession(self.hass)
                token_data = await BuderusOAuthClient(session).exchange_code(code, self._code_verifier)
                if not token_data.get(CONF_REFRESH_TOKEN):
                    raise BuderusAuthError("Token response did not include a refresh token")
                info = await validate_input(self.hass, token_data, user_input)
            except BuderusAuthError as err:
                _LOGGER.warning("SingleKey login failed: %s", err)
                errors["base"] = "invalid_auth"
            except BuderusApiError as err:
                _LOGGER.warning("Buderus gateway validation failed during setup: %s", err)
                errors["base"] = "cannot_connect"
            else:
                data = {
                    CONF_ACCESS_TOKEN: token_data[CONF_ACCESS_TOKEN],
                    CONF_REFRESH_TOKEN: token_data[CONF_REFRESH_TOKEN],
                    CONF_EXPIRES_AT: token_data.get(CONF_EXPIRES_AT, 0),
                    CONF_GATEWAY_ID: info["gateway_id"],
                }
                if self._reauth_entry is not None:
                    # Re-authentication: keep the entry — and with it every entity, its id and its
                    # statistics — and only replace the tokens. No unique_id check: the entry being
                    # repaired already owns that id, so _abort_if_unique_id_configured() would fire.
                    self.hass.config_entries.async_update_entry(self._reauth_entry, data=data)
                    return self.async_abort(reason="reauth_successful")
                await self.async_set_unique_id(info["gateway_id"])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=info["title"], data=data)

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
            description_placeholders={"authorization_url": self._authorization_url},
        )

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> BuderusOptionsFlow:
        return BuderusOptionsFlow()


class BuderusOptionsFlow(config_entries.OptionsFlow):
    """Configure polling intervals and optional resource groups."""

    async def async_step_init(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        if user_input is not None:
            for key in (
                CONF_FAST_INTERVAL,
                CONF_DYNAMIC_INTERVAL,
                CONF_CONFIG_INTERVAL,
                CONF_STATS_INTERVAL,
                CONF_EMON_INTERVAL,
            ):
                user_input[key] = int(user_input[key])
            return self.async_create_entry(title="", data=user_input)

        current = {**DEFAULT_OPTIONS, **self.config_entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_FAST_INTERVAL, default=current[CONF_FAST_INTERVAL]
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=15,
                            max=300,
                            step=15,
                            unit_of_measurement="s",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Required(
                        CONF_DYNAMIC_INTERVAL, default=current[CONF_DYNAMIC_INTERVAL]
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=1,
                            max=60,
                            step=1,
                            unit_of_measurement="min",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Required(
                        CONF_CONFIG_INTERVAL, default=current[CONF_CONFIG_INTERVAL]
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=5,
                            max=1440,
                            step=5,
                            unit_of_measurement="min",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Required(
                        CONF_STATS_INTERVAL, default=current[CONF_STATS_INTERVAL]
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=15,
                            max=1440,
                            step=5,
                            unit_of_measurement="min",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Required(
                        CONF_EMON_INTERVAL, default=current[CONF_EMON_INTERVAL]
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=10,
                            max=1440,
                            step=5,
                            unit_of_measurement="min",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Required(
                        CONF_POLL_DHW, default=current[CONF_POLL_DHW]
                    ): BooleanSelector(),
                }
            ),
        )
