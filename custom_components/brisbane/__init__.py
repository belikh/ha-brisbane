"""The Brisbane City Council integration."""

from __future__ import annotations

import asyncio

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import BrisbaneClient
from .coordinator import (
    CoastAndWaterCoordinator,
    CommunityCoordinator,
    EmergencyCoordinator,
)
from .models import BrisbaneRuntimeData

type BrisbaneConfigEntry = ConfigEntry[BrisbaneRuntimeData]

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.CALENDAR,
    Platform.GEO_LOCATION,
]


async def async_setup_entry(hass: HomeAssistant, entry: BrisbaneConfigEntry) -> bool:
    """Set up Brisbane City Council from a config entry."""
    session = async_get_clientsession(hass)
    client = BrisbaneClient(session)

    emergency = EmergencyCoordinator(hass, entry, client)
    coast = CoastAndWaterCoordinator(hass, entry, client)
    community = CommunityCoordinator(hass, entry, client)

    await asyncio.gather(
        emergency.async_config_entry_first_refresh(),
        coast.async_config_entry_first_refresh(),
        community.async_config_entry_first_refresh(),
    )

    entry.runtime_data = BrisbaneRuntimeData(
        client=client,
        emergency=emergency,
        coast=coast,
        community=community,
    )

    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BrisbaneConfigEntry) -> bool:
    """Unload a Brisbane City Council config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload_entry(hass: HomeAssistant, entry: BrisbaneConfigEntry) -> None:
    """Reload the config entry when options are updated."""
    await hass.config_entries.async_reload(entry.entry_id)
