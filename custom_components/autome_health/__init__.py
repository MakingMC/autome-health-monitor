"""Autome Health Monitor integration setup."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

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
from .coordinator import AutomeHealthCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Autome Health Monitor from a config entry."""
    options = entry.options
    include_domains = sorted(
        set(options.get(CONF_INCLUDE_DOMAINS, DEFAULT_INCLUDE_DOMAINS))
        | set(DEFAULT_INCLUDE_DOMAINS)
    )

    coordinator = AutomeHealthCoordinator(
        hass,
        polling_interval=options.get(CONF_POLLING_INTERVAL, DEFAULT_POLLING_INTERVAL),
        heartbeat_interval=options.get(
            CONF_HEARTBEAT_INTERVAL,
            DEFAULT_HEARTBEAT_INTERVAL,
        ),
        full_sync_interval=options.get(
            CONF_FULL_SYNC_INTERVAL,
            DEFAULT_FULL_SYNC_INTERVAL,
        ),
        include_domains=include_domains,
        portal_url=(
            options.get(CONF_PORTAL_URL)
            or entry.data.get(CONF_PORTAL_URL)
            or DEFAULT_PORTAL_URL
        ),
        sync_token=(
            options.get(CONF_SYNC_TOKEN)
            or entry.data.get(CONF_SYNC_TOKEN)
            or ""
        ),
    )

    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    _async_register_services(hass)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


def _async_register_services(hass: HomeAssistant) -> None:
    """Register integration services once."""
    if hass.services.has_service(DOMAIN, "force_full_sync"):
        return

    async def async_force_full_sync(call) -> None:
        """Force every loaded Autome coordinator to push a full snapshot."""
        coordinators = hass.data.get(DOMAIN, {}).values()
        for coordinator in coordinators:
            await coordinator.async_force_full_sync()

    hass.services.async_register(DOMAIN, "force_full_sync", async_force_full_sync)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the integration."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id)
        if not hass.data[DOMAIN]:
            hass.services.async_remove(DOMAIN, "force_full_sync")
    return unloaded
