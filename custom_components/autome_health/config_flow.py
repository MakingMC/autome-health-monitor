"""Config flow for Autome Health Monitor."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback

from .const import (
    CONF_FULL_SYNC_INTERVAL,
    CONF_HEARTBEAT_INTERVAL,
    CONF_INCLUDE_DOMAINS,
    CONF_POLLING_INTERVAL,
    CONF_PORTAL_URL,
    CONF_SYNC_TOKEN,
    DEFAULT_FULL_SYNC_INTERVAL,
    DEFAULT_HEARTBEAT_INTERVAL,
    DEFAULT_INCLUDE_DOMAINS,
    DEFAULT_POLLING_INTERVAL,
    DEFAULT_PORTAL_URL,
    DOMAIN,
)


class AutomeHealthConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the initial setup config flow."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Handle the first (and only) step of setup."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        if user_input is not None:
            return self.async_create_entry(
                title="Autome Health Monitor",
                data={
                    CONF_PORTAL_URL: user_input.get(
                        CONF_PORTAL_URL, DEFAULT_PORTAL_URL
                    ).rstrip("/"),
                    CONF_SYNC_TOKEN: user_input.get(CONF_SYNC_TOKEN, "").strip(),
                },
                options={
                    CONF_INCLUDE_DOMAINS: user_input.get(
                        CONF_INCLUDE_DOMAINS, DEFAULT_INCLUDE_DOMAINS
                    ),
                    CONF_POLLING_INTERVAL: user_input.get(
                        CONF_POLLING_INTERVAL, DEFAULT_POLLING_INTERVAL
                    ),
                    CONF_HEARTBEAT_INTERVAL: user_input.get(
                        CONF_HEARTBEAT_INTERVAL, DEFAULT_HEARTBEAT_INTERVAL
                    ),
                    CONF_FULL_SYNC_INTERVAL: user_input.get(
                        CONF_FULL_SYNC_INTERVAL, DEFAULT_FULL_SYNC_INTERVAL
                    ),
                },
            )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_POLLING_INTERVAL,
                        default=DEFAULT_POLLING_INTERVAL,
                    ): vol.All(int, vol.Range(min=60, max=3600)),
                    vol.Optional(
                        CONF_HEARTBEAT_INTERVAL,
                        default=DEFAULT_HEARTBEAT_INTERVAL,
                    ): vol.All(int, vol.Range(min=300, max=3600)),
                    vol.Optional(
                        CONF_FULL_SYNC_INTERVAL,
                        default=DEFAULT_FULL_SYNC_INTERVAL,
                    ): vol.All(int, vol.Range(min=900, max=86400)),
                    vol.Optional(
                        CONF_PORTAL_URL,
                        default=DEFAULT_PORTAL_URL,
                    ): str,
                    vol.Optional(CONF_SYNC_TOKEN): str,
                }
            ),
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> AutomeHealthOptionsFlow:
        """Return the options flow."""
        return AutomeHealthOptionsFlow(config_entry)


class AutomeHealthOptionsFlow(config_entries.OptionsFlow):
    """Handle options updates (polling interval, domain filters)."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        if user_input is not None:
            options = dict(user_input)
            options[CONF_PORTAL_URL] = options.get(
                CONF_PORTAL_URL, DEFAULT_PORTAL_URL
            ).rstrip("/")
            submitted_token = options.get(CONF_SYNC_TOKEN, "").strip()
            existing_token = (
                self._config_entry.options.get(CONF_SYNC_TOKEN)
                or self._config_entry.data.get(CONF_SYNC_TOKEN)
                or ""
            )
            options[CONF_SYNC_TOKEN] = submitted_token or existing_token
            return self.async_create_entry(title="", data=options)

        options = self._config_entry.options
        portal_url = (
            options.get(CONF_PORTAL_URL)
            or self._config_entry.data.get(CONF_PORTAL_URL)
            or DEFAULT_PORTAL_URL
        )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_POLLING_INTERVAL,
                        default=options.get(CONF_POLLING_INTERVAL, DEFAULT_POLLING_INTERVAL),
                    ): vol.All(int, vol.Range(min=60, max=3600)),
                    vol.Optional(
                        CONF_HEARTBEAT_INTERVAL,
                        default=options.get(
                            CONF_HEARTBEAT_INTERVAL,
                            DEFAULT_HEARTBEAT_INTERVAL,
                        ),
                    ): vol.All(int, vol.Range(min=300, max=3600)),
                    vol.Optional(
                        CONF_FULL_SYNC_INTERVAL,
                        default=options.get(
                            CONF_FULL_SYNC_INTERVAL,
                            DEFAULT_FULL_SYNC_INTERVAL,
                        ),
                    ): vol.All(int, vol.Range(min=900, max=86400)),
                    vol.Optional(CONF_PORTAL_URL, default=portal_url): str,
                    vol.Optional(CONF_SYNC_TOKEN): str,
                }
            ),
        )
