"""The E.ON Virtual Battery integration."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers.update_coordinator import UpdateFailed

from .const import DOMAIN
from .coordinator import EONVirtualBatteryCoordinator

PLATFORMS: list[Platform] = [Platform.SENSOR]

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up E.ON Virtual Battery from a config entry."""
    _LOGGER.info("Starting async_setup_entry for eon_vb.")
    try:
        _LOGGER.info("Step 1: Creating EONVirtualBatteryCoordinator.")
        coordinator = EONVirtualBatteryCoordinator(hass, entry)

        _LOGGER.info("Step 2: Coordinator created. Starting first refresh.")
        await coordinator.async_config_entry_first_refresh()
        _LOGGER.info("Step 3: First refresh successful. Storing coordinator in hass.data.")

        hass.data.setdefault(DOMAIN, {})
        hass.data[DOMAIN][entry.entry_id] = coordinator

        _LOGGER.info("Step 4: Forwarding entry setup to platforms.")
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

        _LOGGER.info("Step 5: Registering services.")
        async def import_historical_data(call: ServiceCall) -> None:
            """Service to import historical data."""
            _LOGGER.info("Starting historical data import.")
            await coordinator.import_statistics()
            _LOGGER.info("Historical data import finished.")

        hass.services.async_register(DOMAIN, "import_historical_data", import_historical_data)

        _LOGGER.info("Step 6: async_setup_entry finished successfully.")
        return True
    except UpdateFailed as err:
        _LOGGER.error("Failed to fetch data during setup: %s", err)
        return False
    except Exception as err:
        _LOGGER.exception("Unexpected error setting up E.ON Virtual Battery integration: %s", err)
        return False


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    _LOGGER.info("Starting async_unload_entry for eon_vb.")

    # Unregister services
    _LOGGER.info("Unregistering services.")
    hass.services.async_remove(DOMAIN, "import_historical_data")

    # Unload platforms
    _LOGGER.info("Unloading platforms.")
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        _LOGGER.info("Platforms unloaded successfully.")
        # Get coordinator and shut it down
        coordinator = hass.data[DOMAIN].get(entry.entry_id)
        if coordinator:
            _LOGGER.info("Shutting down the coordinator.")
            await coordinator.async_shutdown()
        
        # Pop the coordinator from hass.data
        _LOGGER.info("Removing coordinator from hass.data.")
        hass.data[DOMAIN].pop(entry.entry_id)

        # If this is the last entry, remove the domain from hass.data
        if not hass.data[DOMAIN]:
            _LOGGER.info("No more entries, removing domain from hass.data.")
            hass.data.pop(DOMAIN)
    else:
        _LOGGER.warning("Failed to unload platforms.")

    _LOGGER.info("async_unload_entry finished with result: %s", unload_ok)
    return unload_ok
