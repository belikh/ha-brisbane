"""Tests for Brisbane City Council platforms, calendars, geo pins, and metadata."""

from __future__ import annotations

import json
import pathlib
from datetime import UTC, date, datetime
from typing import Any
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.brisbane.binary_sensor import (
    COMMUNITY_BINARY_SENSORS,
    EMERGENCY_BINARY_SENSORS,
)
from custom_components.brisbane.const import DOMAIN
from custom_components.brisbane.diagnostics import async_get_config_entry_diagnostics
from custom_components.brisbane.models import (
    BushfireWarning,
    EmergencyData,
    RoadIncident,
)
from custom_components.brisbane.sensor import (
    COAST_SENSORS,
    COMMUNITY_SENSORS,
    EMERGENCY_SENSORS,
)

BRISBANE_TZ = ZoneInfo("Australia/Brisbane")


def _entity_id(
    ent_reg: er.EntityRegistry, domain: str, entry_id: str, suffix: str
) -> str:
    eid = ent_reg.async_get_entity_id(domain, DOMAIN, f"{entry_id}_{suffix}")
    assert eid is not None, f"Missing entity {domain} {entry_id}_{suffix}"
    return eid


async def _setup_integration(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    await hass.config.async_set_time_zone("Australia/Brisbane")
    with patch(
        "custom_components.brisbane.BrisbaneClient",
        return_value=mock_client,
    ):
        assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()


async def test_full_setup_registers_all_entities_and_unloads(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    await _setup_integration(hass, mock_config_entry, mock_client)
    ent_reg = er.async_get(hass)

    def _state(domain: str, suffix: str):
        st = hass.states.get(
            _entity_id(ent_reg, domain, mock_config_entry.entry_id, suffix)
        )
        assert st is not None
        return st

    assert _state("sensor", "nearest_rainfall_1h").state == "2.0"
    assert _state("sensor", "nearest_stream_level").state == "1.9"
    assert _state("sensor", "storm_tide_level").state == "1.42"
    assert _state("sensor", "water_quality_enterococci").state == "21.0"
    assert _state("sensor", "dam_wivenhoe").state == "101.0"
    assert _state("sensor", "nearest_library").state == "Brisbane Square Library"
    assert _state("sensor", "council_ward").state == "Central"
    assert _state("sensor", "suburb").state == "Brisbane City"

    occ_state = _state("sensor", "planned_road_occupancies")
    assert occ_state.state == "1"
    assert "contact" not in occ_state.attributes["occupancies"][0]

    assert _state("binary_sensor", "local_flood_alert").state == "on"
    assert _state("binary_sensor", "bushfire_warning_nearby").state == "on"
    assert _state("binary_sensor", "road_incidents_nearby").state == "on"

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()


async def test_calendars_local_timezone_and_exclusive_dtend(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    await _setup_integration(hass, mock_config_entry, mock_client)
    ent_reg = er.async_get(hass)
    component = hass.data["entity_components"]["calendar"]

    waste_eid = _entity_id(
        ent_reg, "calendar", mock_config_entry.entry_id, "waste_calendar"
    )
    events_eid = _entity_id(
        ent_reg, "calendar", mock_config_entry.entry_id, "events_calendar"
    )
    holidays_eid = _entity_id(
        ent_reg, "calendar", mock_config_entry.entry_id, "holidays_calendar"
    )

    waste_cal = component.get_entity(waste_eid)
    waste_events = await waste_cal.async_get_events(
        hass,
        datetime(2026, 12, 20, 0, 0, tzinfo=BRISBANE_TZ),
        datetime(2027, 4, 25, 0, 0, tzinfo=BRISBANE_TZ),
    )
    assert any("General Waste" in ev.summary for ev in waste_events)
    assert any("large item" in ev.summary.lower() for ev in waste_events)
    for ev in waste_events:
        assert ev.end > ev.start

    council_cal = component.get_entity(events_eid)
    council_events = await council_cal.async_get_events(
        hass,
        datetime(2026, 12, 20, 0, 0, tzinfo=BRISBANE_TZ),
        datetime(2026, 12, 25, 0, 0, tzinfo=BRISBANE_TZ),
    )
    assert len(council_events) == 2
    assert council_events[0].start.utcoffset().total_seconds() == 10 * 3600
    assert council_events[0].start.hour == 13
    assert council_events[1].end > council_events[1].start

    hol_cal = component.get_entity(holidays_eid)
    hol_events = await hol_cal.async_get_events(
        hass,
        datetime(2026, 12, 20, 0, 0, tzinfo=BRISBANE_TZ),
        datetime(2026, 12, 31, 0, 0, tzinfo=BRISBANE_TZ),
    )
    by_name = {ev.summary: ev for ev in hol_events}
    assert by_name["Christmas Day"].start == date(2026, 12, 25)
    assert by_name["Christmas Day"].end == date(2026, 12, 26)
    assert by_name["Summer school holidays"].start == date(2026, 12, 12)
    assert by_name["Summer school holidays"].end == date(2027, 1, 25)


async def test_dynamic_geo_location_add_update_and_remove(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    await _setup_integration(hass, mock_config_entry, mock_client)
    ent_reg = er.async_get(hass)

    fire1_eid = _entity_id(
        ent_reg, "geo_location", mock_config_entry.entry_id, "geo_bushfire_qfd-001"
    )
    road1_eid = _entity_id(
        ent_reg,
        "geo_location",
        mock_config_entry.entry_id,
        "geo_road_qldtraffic_road-101",
    )
    assert hass.states.get(fire1_eid) is not None
    assert hass.states.get(road1_eid) is not None

    emergency = mock_config_entry.runtime_data.emergency
    emergency.async_set_updated_data(
        EmergencyData(
            bushfire_warnings=(
                BushfireWarning(
                    unique_id="qfd-001",
                    title="Mt Coot-tha Watch and Act",
                    level="Watch and Act",
                    call_to_action="Prepare to leave",
                    text="Updated",
                    latitude=-27.475,
                    longitude=152.96,
                    distance_km=5.2,
                ),
                BushfireWarning(
                    unique_id="qfd-bad",
                    title="Invalid coords",
                    level="Advice",
                    call_to_action=None,
                    text=None,
                    latitude=999.0,
                    longitude=153.0,
                    distance_km=1.0,
                ),
            ),
            road_incidents=(
                RoadIncident(
                    incident_id="road-202",
                    source="qldtraffic",
                    title="Coronation Drive",
                    road="Coronation Drive",
                    suburb="Milton",
                    status="Published",
                    reason="Crash",
                    event_type="Crash",
                    impact_type="Lanes affected",
                    delay="Minor delays",
                    description=None,
                    advice=None,
                    latitude=-27.471,
                    longitude=153.005,
                    distance_km=2.0,
                ),
            ),
        )
    )
    await hass.async_block_till_done()

    fire1_state = hass.states.get(fire1_eid)
    assert fire1_state is not None
    assert fire1_state.attributes["level"] == "Watch and Act"
    assert hass.states.get(road1_eid) is None
    assert (
        ent_reg.async_get_entity_id(
            "geo_location", DOMAIN, f"{mock_config_entry.entry_id}_geo_bushfire_qfd-bad"
        )
        is None
    )
    road2_eid = _entity_id(
        ent_reg,
        "geo_location",
        mock_config_entry.entry_id,
        "geo_road_qldtraffic_road-202",
    )
    assert hass.states.get(road2_eid) is not None


async def test_diagnostics_redacts_pii(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    await _setup_integration(hass, mock_config_entry, mock_client)
    diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    assert diag["entry"]["data"]["address"] == "**REDACTED**"
    waste = diag["coordinators"]["community"]["data"]["waste"]
    assert waste["address"] == "**REDACTED**"
    assert waste["property_id"] == "**REDACTED**"
    assert waste["street_name"] == "**REDACTED**"
    assert waste["house_number"] == "**REDACTED**"

    rain = diag["coordinators"]["emergency"]["data"]["rain_gauge"]
    assert rain["latitude"] == "**REDACTED**"
    assert rain["longitude"] == "**REDACTED**"

    raw_text = json.dumps(diag)
    assert "900001" not in raw_text
    assert "10 EXAMPLE ST" not in raw_text
    assert "-27.4642" not in raw_text
    assert "152.9477" not in raw_text


def test_strings_translations_and_manifest_parity() -> None:
    root = pathlib.Path("custom_components/brisbane")
    strings = json.loads((root / "strings.json").read_text(encoding="utf-8"))
    en = json.loads((root / "translations/en.json").read_text(encoding="utf-8"))
    assert strings == en

    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    hacs = json.loads(pathlib.Path("hacs.json").read_text(encoding="utf-8"))
    assert manifest["domain"] == DOMAIN
    assert manifest["version"] == "1.0.0"
    assert manifest["requirements"] == []
    assert hacs["name"] == manifest["name"]

    all_sensors: list[Any] = [
        *EMERGENCY_SENSORS,
        *COAST_SENSORS,
        *COMMUNITY_SENSORS,
    ]
    all_binary: list[Any] = [
        *EMERGENCY_BINARY_SENSORS,
        *COMMUNITY_BINARY_SENSORS,
    ]
    expected_sensors = {desc.translation_key for desc in all_sensors}
    expected_binary = {desc.translation_key for desc in all_binary}
    assert expected_sensors == set(strings["entity"]["sensor"])
    assert expected_binary == set(strings["entity"]["binary_sensor"])
    assert {"waste_calendar", "events_calendar", "holidays_calendar"} == set(
        strings["entity"]["calendar"]
    )
    assert (root / "brand/icon.png").exists()
    assert (root / "brand/icon@2x.png").exists()


async def test_events_calendar_boundary_and_empty_state(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    await _setup_integration(hass, mock_config_entry, mock_client)
    ent_reg = er.async_get(hass)
    events_eid = _entity_id(
        ent_reg, "calendar", mock_config_entry.entry_id, "events_calendar"
    )
    council_cal = hass.data["entity_components"]["calendar"].get_entity(events_eid)
    # Inverted window returns empty list.
    assert (
        await council_cal.async_get_events(
            hass,
            datetime(2026, 12, 25, 0, 0, tzinfo=UTC),
            datetime(2026, 12, 20, 0, 0, tzinfo=UTC),
        )
        == []
    )
    assert council_cal.event is None or council_cal.event.end > council_cal.event.start


async def test_readme_automation_entity_ids_exist(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    await _setup_integration(hass, mock_config_entry, mock_client)
    for entity_id in (
        "binary_sensor.brisbane_waste_put_bins_out_tonight",
        "sensor.brisbane_waste_this_week_s_bins",
        "binary_sensor.brisbane_emergency_bushfire_warning_nearby",
        "binary_sensor.brisbane_flood_rain_local_flood_alert",
    ):
        assert hass.states.get(entity_id) is not None, f"Missing {entity_id}"


async def test_all_remaining_sensors_and_binary_sensors_populated(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    await _setup_integration(hass, mock_config_entry, mock_client)
    ent_reg = er.async_get(hass)

    expected = {
        "nearest_rainfall_24h": "12.0",
        "bushfire_warnings": "1",
        "road_incidents": "1",
        "storm_tide_residual": "0.12",
        "wave_height": "1.15",
        "sea_temperature": "24.6",
        "dam_somerset": "100.8",
        "dam_north_pine": "89.5",
        "dam_leslie_harrison": "100.2",
        "dam_enoggera": "96.8",
        "dam_gold_creek": "100.1",
        "dam_lake_manchester": "80.1",
        "bin_day": "Thursday",
        "next_event": "Planetarium Show",
        "nearest_waste_facility": "Chandler",
        "nearest_swimming_pool": "Musgrave Park Swimming Centre",
        "nearest_dog_park": "New Farm Park",
        "nearest_ferry_terminal": "North Quay ferry terminal",
    }
    for key, value in expected.items():
        state = hass.states.get(
            _entity_id(ent_reg, "sensor", mock_config_entry.entry_id, key)
        )
        assert state is not None and state.state == value, key

    for bkey in (
        "put_bins_out_tonight",
        "recycling_out_tonight",
        "green_bin_out_tonight",
        "large_item_put_out_soon",
        "qld_public_holiday",
        "qld_school_holidays",
    ):
        bstate = hass.states.get(
            _entity_id(ent_reg, "binary_sensor", mock_config_entry.entry_id, bkey)
        )
        assert bstate is not None and bstate.state in ("on", "off")


async def test_sensor_and_binary_sensor_handle_none_data(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    await _setup_integration(hass, mock_config_entry, mock_client)
    mock_config_entry.runtime_data.emergency.async_set_updated_data(None)  # type: ignore[arg-type]
    mock_config_entry.runtime_data.community.async_set_updated_data(None)  # type: ignore[arg-type]
    await hass.async_block_till_done()
    ent_reg = er.async_get(hass)
    rain = hass.states.get(
        _entity_id(ent_reg, "sensor", mock_config_entry.entry_id, "nearest_rainfall_1h")
    )
    assert rain is not None and rain.state == "unknown"
    fire = hass.states.get(
        _entity_id(
            ent_reg,
            "binary_sensor",
            mock_config_entry.entry_id,
            "bushfire_warning_nearby",
        )
    )
    assert fire is not None and fire.state == "unknown"


async def test_waste_and_holidays_calendar_event_properties(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    await _setup_integration(hass, mock_config_entry, mock_client)
    ent_reg = er.async_get(hass)
    comp = hass.data["entity_components"]["calendar"]

    with patch(
        "custom_components.brisbane.calendar.dt_util.now",
        return_value=datetime(2026, 12, 20, 12, 0, tzinfo=BRISBANE_TZ),
    ):
        waste_cal = comp.get_entity(
            _entity_id(
                ent_reg, "calendar", mock_config_entry.entry_id, "waste_calendar"
            )
        )
        ev = waste_cal.event
        assert ev is not None and ev.start == date(2026, 12, 24)
        assert ev.end == date(2026, 12, 25)

        hol_cal = comp.get_entity(
            _entity_id(
                ent_reg, "calendar", mock_config_entry.entry_id, "holidays_calendar"
            )
        )
        hev = hol_cal.event
        assert hev is not None and hev.end > hev.start

        events_cal = comp.get_entity(
            _entity_id(
                ent_reg, "calendar", mock_config_entry.entry_id, "events_calendar"
            )
        )
        cev = events_cal.event
        assert cev is not None and cev.summary == "Planetarium Show"


async def test_suburb_large_item_fallback_when_no_waste_property(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_client: MagicMock,
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"zone": "zone.home", "address": ""},
    )
    entry.add_to_hass(hass)
    await _setup_integration(hass, entry, mock_client)
    ent_reg = er.async_get(hass)
    li = hass.states.get(
        _entity_id(ent_reg, "sensor", entry.entry_id, "large_item_collection")
    )
    assert li is not None
    assert li.state == "2027-01-11"
    assert li.attributes["source"] == "suburb"
