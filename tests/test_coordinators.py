"""Tests for tiered Brisbane City Council DataUpdateCoordinators."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import UpdateFailed
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.brisbane.client import BrisbaneApiError
from custom_components.brisbane.const import (
    CONF_ADDRESS,
    CONF_COAST_INTERVAL_MIN,
    CONF_COMMUNITY_INTERVAL_HOURS,
    CONF_EMERGENCY_INTERVAL_MIN,
    CONF_RADIUS_KM,
    CONF_ZONE,
    DEFAULT_ZONE,
    DOMAIN,
)
from custom_components.brisbane.coordinator import (
    CoastAndWaterCoordinator,
    CommunityCoordinator,
    EmergencyCoordinator,
    get_entry_option,
    resolve_coordinates,
)
from custom_components.brisbane.models import (
    CoastAndWaterData,
    CommunityData,
    DamLevel,
    EmergencyData,
)

from .conftest import BRISBANE_LAT, BRISBANE_LON


def test_get_entry_option_prefers_options_over_data(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_RADIUS_KM: 5.0, CONF_ZONE: DEFAULT_ZONE},
        options={CONF_RADIUS_KM: 12.0},
    )
    entry.add_to_hass(hass)
    assert get_entry_option(entry, CONF_RADIUS_KM) == 12.0
    assert get_entry_option(entry, CONF_ZONE) == DEFAULT_ZONE
    assert get_entry_option(entry, "missing", "fallback") == "fallback"


def test_resolve_coordinates_zone_and_fallback(
    hass: HomeAssistant, setup_home_zone: None
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_ZONE: DEFAULT_ZONE})
    entry.add_to_hass(hass)
    assert resolve_coordinates(hass, entry) == (BRISBANE_LAT, BRISBANE_LON)

    hass.states.async_set(
        "zone.bad", "0", {"latitude": "invalid", "longitude": "coords"}
    )
    bad_entry = MockConfigEntry(domain=DOMAIN, data={CONF_ZONE: "zone.bad"})
    bad_entry.add_to_hass(hass)
    assert resolve_coordinates(hass, bad_entry) == (
        float(hass.config.latitude),
        float(hass.config.longitude),
    )


async def test_emergency_coordinator_partial_failure_preserves_previous(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
    sample_emergency_data: EmergencyData,
) -> None:
    coordinator = EmergencyCoordinator(hass, mock_config_entry, mock_client)
    first = await coordinator._async_update_data()
    coordinator.data = first
    assert first.rain_gauge == sample_emergency_data.rain_gauge
    assert len(first.planned_road_occupancies) == 1

    mock_client.fetch_nearest_rain_gauge = AsyncMock(
        side_effect=BrisbaneApiError("down")
    )
    mock_client.fetch_road_incidents = AsyncMock(return_value=[])
    second = await coordinator._async_update_data()
    assert second.rain_gauge == sample_emergency_data.rain_gauge
    assert second.road_incidents == ()


async def test_emergency_coordinator_all_fail_raises_update_failed(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    mock_client.fetch_nearest_rain_gauge = AsyncMock(side_effect=BrisbaneApiError("x"))
    mock_client.fetch_nearest_stream_gauge = AsyncMock(
        side_effect=BrisbaneApiError("x")
    )
    mock_client.fetch_bushfire_warnings = AsyncMock(side_effect=BrisbaneApiError("x"))
    mock_client.fetch_road_incidents = AsyncMock(side_effect=BrisbaneApiError("x"))
    mock_client.fetch_ward_and_suburb = AsyncMock(side_effect=BrisbaneApiError("x"))

    coordinator = EmergencyCoordinator(hass, mock_config_entry, mock_client)
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_coast_coordinator_throttles_seqwater_dams(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    coordinator = CoastAndWaterCoordinator(hass, mock_config_entry, mock_client)
    first = await coordinator._async_update_data()
    coordinator.data = first
    assert "wivenhoe" in first.dams
    assert mock_client.fetch_dam_levels.await_count == 1

    # Immediate second refresh skips dam scrape.
    second = await coordinator._async_update_data()
    coordinator.data = second
    assert mock_client.fetch_dam_levels.await_count == 1
    assert "wivenhoe" in second.dams

    # Once 6 hours elapse, dams refresh again.
    coordinator._last_dams_fetch = datetime.now(tz=UTC) - timedelta(hours=7)
    mock_client.fetch_dam_levels = AsyncMock(
        return_value={"wivenhoe": DamLevel("wivenhoe", "Wivenhoe", 99.5, "1")}
    )
    third = await coordinator._async_update_data()
    assert third.dams["wivenhoe"].percentage == 99.5


async def test_coast_coordinator_retries_dams_when_empty_and_all_fail(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    coordinator = CoastAndWaterCoordinator(hass, mock_config_entry, mock_client)
    assert coordinator._should_refresh_dams(CoastAndWaterData()) is True

    mock_client.fetch_storm_tide = AsyncMock(side_effect=BrisbaneApiError("x"))
    mock_client.fetch_wave_buoy = AsyncMock(side_effect=BrisbaneApiError("x"))
    mock_client.fetch_water_quality = AsyncMock(side_effect=BrisbaneApiError("x"))
    mock_client.fetch_dam_levels = AsyncMock(side_effect=BrisbaneApiError("x"))
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_community_coordinator_partial_failure_and_empty_address(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_client: MagicMock,
    sample_community_data: CommunityData,
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_ZONE: DEFAULT_ZONE, CONF_ADDRESS: ""},
    )
    entry.add_to_hass(hass)
    coordinator = CommunityCoordinator(hass, entry, mock_client)
    data = await coordinator._async_update_data()
    assert data.waste is None
    assert mock_client.fetch_waste_property.await_count == 0
    assert data.nearest_library == sample_community_data.nearest_library

    coordinator.data = data
    mock_client.fetch_upcoming_events = AsyncMock(side_effect=BrisbaneApiError("down"))
    updated = await coordinator._async_update_data()
    assert updated.events == sample_community_data.events


async def test_community_coordinator_all_fail_raises_update_failed(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    for method in (
        "fetch_waste_property",
        "fetch_property_profile",
        "fetch_upcoming_events",
        "fetch_nearest_waste_facility",
        "fetch_nearest_library",
        "fetch_nearest_swimming_pool",
        "fetch_nearest_dog_park",
        "fetch_nearest_ferry_terminal",
        "fetch_public_holidays",
        "fetch_school_holidays",
    ):
        setattr(mock_client, method, AsyncMock(side_effect=BrisbaneApiError("x")))

    coordinator = CommunityCoordinator(hass, mock_config_entry, mock_client)
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


def test_custom_polling_intervals_from_options(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_ZONE: DEFAULT_ZONE},
        options={
            CONF_EMERGENCY_INTERVAL_MIN: 15,
            CONF_COAST_INTERVAL_MIN: 45,
            CONF_COMMUNITY_INTERVAL_HOURS: 12,
        },
    )
    entry.add_to_hass(hass)
    assert EmergencyCoordinator(hass, entry, mock_client).update_interval == timedelta(
        minutes=15
    )
    assert CoastAndWaterCoordinator(
        hass, entry, mock_client
    ).update_interval == timedelta(minutes=45)
    assert CommunityCoordinator(hass, entry, mock_client).update_interval == timedelta(
        hours=12
    )
