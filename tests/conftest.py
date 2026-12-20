"""Shared pytest fixtures for the Brisbane City Council integration tests."""

from __future__ import annotations

from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.brisbane.client import BrisbaneClient
from custom_components.brisbane.const import (
    CONF_ADDRESS,
    CONF_BUSHFIRE_RADIUS_KM,
    CONF_RADIUS_KM,
    CONF_ZONE,
    DEFAULT_BUSHFIRE_RADIUS_KM,
    DEFAULT_RADIUS_KM,
    DEFAULT_ZONE,
    DOMAIN,
)
from custom_components.brisbane.models import (
    BushfireWarning,
    CoastAndWaterData,
    CommunityData,
    CouncilEvent,
    DamLevel,
    EmergencyData,
    HolidayEvent,
    LargeItemSchedule,
    NearbyAmenity,
    PlannedRoadOccupancy,
    PropertyProfile,
    RainGauge,
    RoadIncident,
    StormTideReading,
    StreamHeightGauge,
    WasteProperty,
    WaterQualityReading,
    WaveBuoyReading,
)

# Public civic reference coordinates: Brisbane City Hall.
BRISBANE_LAT = -27.4698
BRISBANE_LON = 153.0251
SAMPLE_PROPERTY_ID = "900001"
SAMPLE_ADDRESS = "10 EXAMPLE ST SOUTH BRISBANE"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Enable loading custom_components in every Home Assistant test."""
    return


@pytest.fixture
def setup_home_zone(hass: HomeAssistant) -> None:
    """Register zone.home at Brisbane City Hall coordinates."""
    hass.states.async_set(
        DEFAULT_ZONE,
        "0",
        {
            "latitude": BRISBANE_LAT,
            "longitude": BRISBANE_LON,
            "radius": 100,
            "friendly_name": "Home",
        },
    )


@pytest.fixture
def sample_waste_property() -> WasteProperty:
    """Return a synthetic Brisbane WasteProperty matching real API schema."""
    return WasteProperty(
        property_id=SAMPLE_PROPERTY_ID,
        address=SAMPLE_ADDRESS,
        collection_day="THURSDAY",
        next_red_bin=date(2026, 12, 24),
        next_yellow_bin=date(2026, 12, 31),
        next_green_bin=date(2026, 12, 24),
        large_item_put_out=date(2027, 4, 17),
        large_item_collection=date(2027, 4, 19),
        suburb="SOUTH BRISBANE",
        street_name="EXAMPLE ST",
        house_number="10",
    )


@pytest.fixture
def sample_emergency_data() -> EmergencyData:
    """Return populated EmergencyData covering all emergency & flood entities."""
    reading_time = datetime(2026, 12, 20, 1, 50, tzinfo=UTC)
    return EmergencyData(
        rain_gauge=RainGauge(
            sensor_id="E1507",
            location_id="540110",
            site_name="Mt Coot-tha Test Gauge",
            latitude=-27.4642,
            longitude=152.9477,
            distance_km=1.4,
            rainfall_1h=2.0,
            rainfall_24h=12.0,
            latest_reading=1.0,
            last_reading_time=reading_time,
        ),
        stream_gauge=StreamHeightGauge(
            sensor_id="E6749",
            location_id="540685",
            site_name="Brisbane City Gauge AL",
            latitude=-27.4710,
            longitude=153.0280,
            distance_km=0.35,
            water_level=1.9,
            minor_flood_level=1.7,
            moderate_flood_level=2.6,
            major_flood_level=3.5,
            major_top_level=4.2,
            flood_status="Minor flooding",
            is_flood_alert=True,
            flood_margin=-0.2,
            last_reading_time=reading_time,
        ),
        bushfire_warnings=(
            BushfireWarning(
                unique_id="qfd-001",
                title="Mt Coot-tha Advice",
                level="Advice",
                call_to_action="Stay informed",
                text="Smoke may affect nearby suburbs.",
                latitude=-27.4750,
                longitude=152.9600,
                distance_km=6.5,
            ),
        ),
        road_incidents=(
            RoadIncident(
                incident_id="road-101",
                source="qldtraffic",
                title="George Street",
                road="George Street",
                suburb="Brisbane City",
                status="Published",
                reason="Special event",
                event_type="Special event",
                impact_type="Closures",
                delay="Delays expected",
                description="Temporary closure for event.",
                advice="Use alternative route",
                latitude=-27.4705,
                longitude=153.0245,
                distance_km=0.12,
                last_updated="2026-12-20T01:00:00+00:00",
            ),
        ),
        planned_road_occupancies=(
            PlannedRoadOccupancy(
                certificate="224001-1",
                road_primary="EXAMPLE STREET",
                first_cross_street="ALPHA STREET",
                second_cross_street="BETA STREET",
                suburb="BRISBANE CITY",
                ward="Central",
                closure_type="1 of 2 Lanes",
                direction="Southbound",
                job_description="Excavation",
                period="Daily",
                start_date=date(2026, 12, 15),
                end_date=date(2026, 12, 30),
                start_time="07:00:00",
                finish_time="17:00:00",
            ),
        ),
    )


@pytest.fixture
def sample_coast_data() -> CoastAndWaterData:
    """Return populated CoastAndWaterData covering tides, waves, water quality, dams."""
    return CoastAndWaterData(
        storm_tide=StormTideReading(
            site="whyteislandnx",
            datetime_str="2026-12-20 11:00",
            water_level=1.42,
            prediction=1.30,
            residual=0.12,
            latitude=-27.4017,
            longitude=153.1574,
            distance_km=15.05,
        ),
        wave_buoy=WaveBuoyReading(
            site="Brisbane Mk4",
            datetime_str="2026-12-20 11:30",
            hs=1.15,
            hmax=1.85,
            tp=8.2,
            tz=5.4,
            sst=24.6,
            direction=110.0,
            latitude=-27.4895,
            longitude=153.6327,
            distance_km=59.9,
        ),
        water_quality=WaterQualityReading(
            site_no="1",
            site_name="Sandgate",
            location_description="Sandgate Foreshore",
            sample_date=date(2026, 12, 7),
            value=21.0,
            raw_value="21",
            health_risk="Low",
            latitude=-27.303,
            longitude=153.0655,
            distance_km=18.96,
        ),
        dams={
            "wivenhoe": DamLevel("wivenhoe", "Wivenhoe", 101.0, "1"),
            "somerset": DamLevel("somerset", "Somerset", 100.8, "2"),
            "north_pine": DamLevel(
                "north_pine", "North Pine (Lake Samsonvale)", 89.5, "3"
            ),
            "leslie_harrison": DamLevel(
                "leslie_harrison", "Leslie Harrison", 100.2, "4"
            ),
            "enoggera": DamLevel("enoggera", "Enoggera", 96.8, "5"),
            "gold_creek": DamLevel("gold_creek", "Gold Creek", 100.1, "6"),
            "lake_manchester": DamLevel(
                "lake_manchester", "Lake Manchester", 80.1, "7"
            ),
        },
    )


@pytest.fixture
def sample_community_data(sample_waste_property: WasteProperty) -> CommunityData:
    """Return populated CommunityData covering waste, events, amenities, holidays."""
    return CommunityData(
        waste=sample_waste_property,
        property_profile=PropertyProfile(
            ward="CENTRAL",
            suburb="BRISBANE CITY",
            large_item_schedule=LargeItemSchedule(
                suburb="BRISBANE CITY",
                week=21,
                items_out_on_footpath=date(2027, 1, 9),
                date_of_collection=date(2027, 1, 11),
            ),
        ),
        events=(
            CouncilEvent(
                subject="Planetarium Show",
                start_datetime=datetime(2026, 12, 20, 3, 0, tzinfo=UTC),
                end_datetime=datetime(2026, 12, 20, 3, 45, tzinfo=UTC),
                location="Sir Thomas Brisbane Planetarium",
                web_link="https://www.brisbane.qld.gov.au/events/example",
                description="Afternoon astronomy session.",
            ),
            CouncilEvent(
                subject="Library Talk",
                start_datetime=datetime(2026, 12, 22, 0, 30, tzinfo=UTC),
                end_datetime=None,
                location="Brisbane Square Library",
            ),
        ),
        nearest_waste_facility=NearbyAmenity(
            name="Chandler",
            amenity_type="Resource Recovery Centre",
            suburb=None,
            address="728 Tilley Road, Chandler",
            detail="6.30am - 5.45pm",
            url=None,
            latitude=-27.5166,
            longitude=153.1518,
            distance_km=13.5,
        ),
        nearest_library=NearbyAmenity(
            name="Brisbane Square Library",
            amenity_type="Library",
            suburb=None,
            address="266 George St, Brisbane City",
            detail="Mon-Fri 9am-6pm",
            url="https://www.brisbane.qld.gov.au/libraries",
            latitude=-27.4706,
            longitude=153.0228,
            distance_km=0.25,
        ),
        nearest_swimming_pool=NearbyAmenity(
            name="Musgrave Park Swimming Centre",
            amenity_type="Swimming pool",
            suburb=None,
            address="100 Edmonstone St, South Brisbane",
            detail="5am-7.30pm",
            url=None,
            latitude=-27.4800,
            longitude=153.0168,
            distance_km=1.4,
        ),
        nearest_dog_park=NearbyAmenity(
            name="New Farm Park",
            amenity_type="Off-leash dog park",
            suburb="NEW FARM",
            address=None,
            detail="Fully Fenced, Lit",
            url=None,
            latitude=-27.4694,
            longitude=153.0518,
            distance_km=2.6,
        ),
        nearest_ferry_terminal=NearbyAmenity(
            name="North Quay ferry terminal",
            amenity_type="CityCat",
            suburb="Brisbane City",
            address="Queens Wharf Road",
            detail="Disabled Access",
            url=None,
            latitude=-27.4728,
            longitude=153.0225,
            distance_km=0.42,
        ),
        public_holidays=(
            HolidayEvent(
                name="Christmas Day",
                start_date=date(2026, 12, 25),
                end_date=date(2026, 12, 26),
                kind="public",
                description="Queensland public holiday",
            ),
        ),
        school_holidays=(
            HolidayEvent(
                name="Summer school holidays",
                start_date=date(2026, 12, 12),
                end_date=date(2027, 1, 25),
                kind="school",
                description="Queensland state school holidays",
            ),
        ),
    )


@pytest.fixture
def mock_client(
    sample_waste_property: WasteProperty,
    sample_emergency_data: EmergencyData,
    sample_coast_data: CoastAndWaterData,
    sample_community_data: CommunityData,
) -> MagicMock:
    """Return a mocked BrisbaneClient whose methods return populated sample data."""
    client = MagicMock(spec=BrisbaneClient)
    client.fetch_nearest_rain_gauge = AsyncMock(
        return_value=sample_emergency_data.rain_gauge
    )
    client.fetch_nearest_stream_gauge = AsyncMock(
        return_value=sample_emergency_data.stream_gauge
    )
    client.fetch_bushfire_warnings = AsyncMock(
        return_value=list(sample_emergency_data.bushfire_warnings)
    )
    client.fetch_road_incidents = AsyncMock(
        return_value=list(sample_emergency_data.road_incidents)
    )
    client.fetch_planned_road_occupancies = AsyncMock(
        return_value=list(sample_emergency_data.planned_road_occupancies)
    )
    client.fetch_ward_and_suburb = AsyncMock(return_value=("CENTRAL", "BRISBANE CITY"))
    client.fetch_storm_tide = AsyncMock(return_value=sample_coast_data.storm_tide)
    client.fetch_wave_buoy = AsyncMock(return_value=sample_coast_data.wave_buoy)
    client.fetch_water_quality = AsyncMock(return_value=sample_coast_data.water_quality)
    client.fetch_dam_levels = AsyncMock(return_value=dict(sample_coast_data.dams))
    client.fetch_waste_property = AsyncMock(return_value=sample_waste_property)
    client.fetch_property_profile = AsyncMock(
        return_value=sample_community_data.property_profile
    )
    client.fetch_upcoming_events = AsyncMock(
        return_value=list(sample_community_data.events)
    )
    client.fetch_nearest_waste_facility = AsyncMock(
        return_value=sample_community_data.nearest_waste_facility
    )
    client.fetch_nearest_library = AsyncMock(
        return_value=sample_community_data.nearest_library
    )
    client.fetch_nearest_swimming_pool = AsyncMock(
        return_value=sample_community_data.nearest_swimming_pool
    )
    client.fetch_nearest_dog_park = AsyncMock(
        return_value=sample_community_data.nearest_dog_park
    )
    client.fetch_nearest_ferry_terminal = AsyncMock(
        return_value=sample_community_data.nearest_ferry_terminal
    )
    client.fetch_public_holidays = AsyncMock(
        return_value=list(sample_community_data.public_holidays)
    )
    client.fetch_school_holidays = AsyncMock(
        return_value=list(sample_community_data.school_holidays)
    )
    return client


@pytest.fixture
def mock_config_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Create and register a Brisbane City Council MockConfigEntry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Brisbane City Council (Home)",
        unique_id=f"{DEFAULT_ZONE}_{SAMPLE_PROPERTY_ID}",
        data={
            CONF_ZONE: DEFAULT_ZONE,
            CONF_RADIUS_KM: DEFAULT_RADIUS_KM,
            CONF_BUSHFIRE_RADIUS_KM: DEFAULT_BUSHFIRE_RADIUS_KM,
            CONF_ADDRESS: SAMPLE_PROPERTY_ID,
        },
        options={},
    )
    entry.add_to_hass(hass)
    return entry
