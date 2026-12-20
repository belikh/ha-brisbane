"""Domain data models for the Brisbane City Council integration."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .client import BrisbaneClient
    from .coordinator import (
        CoastAndWaterCoordinator,
        CommunityCoordinator,
        EmergencyCoordinator,
    )


@dataclass(frozen=True)
class WasteProperty:
    """Waste and kerbside large item calendar for one Brisbane property."""

    property_id: str
    address: str
    collection_day: str | None = None
    next_red_bin: date | None = None
    next_yellow_bin: date | None = None
    next_green_bin: date | None = None
    large_item_put_out: date | None = None
    large_item_collection: date | None = None
    suburb: str | None = None
    street_name: str | None = None
    house_number: str | None = None
    house_number_suffix: str | None = None
    unit_number: str | None = None


@dataclass(frozen=True)
class LargeItemSchedule:
    """Suburb-level kerbside large item collection schedule."""

    suburb: str
    week: int | None = None
    items_out_on_footpath: date | None = None
    date_of_collection: date | None = None


@dataclass(frozen=True)
class WasteEvent:
    """One scheduled waste or kerbside large item calendar event."""

    start_date: date
    end_date: date
    summary: str
    description: str
    bins: tuple[str, ...] = ()
    kind: str = "bin"


@dataclass(frozen=True)
class RainGauge:
    """Nearest live Brisbane City Council rainfall telemetry gauge."""

    sensor_id: str
    location_id: str | None
    site_name: str
    latitude: float
    longitude: float
    distance_km: float
    rainfall_1h: float | None = None
    rainfall_24h: float | None = None
    latest_reading: float | None = None
    last_reading_time: datetime | None = None


@dataclass(frozen=True)
class StreamHeightGauge:
    """Nearest live Brisbane City Council stream-height telemetry gauge."""

    sensor_id: str
    location_id: str | None
    site_name: str
    latitude: float
    longitude: float
    distance_km: float
    water_level: float | None = None
    minor_flood_level: float | None = None
    moderate_flood_level: float | None = None
    major_flood_level: float | None = None
    major_top_level: float | None = None
    flood_status: str | None = None
    is_flood_alert: bool = False
    flood_margin: float | None = None
    pdf_link: str | None = None
    last_reading_time: datetime | None = None


@dataclass(frozen=True)
class BushfireWarning:
    """Active Queensland Fire Department bushfire warning."""

    unique_id: str
    title: str
    level: str
    call_to_action: str | None
    text: str | None
    latitude: float
    longitude: float
    distance_km: float


@dataclass(frozen=True)
class RoadIncident:
    """QLDTraffic road condition or closure incident."""

    incident_id: str
    source: str
    title: str
    road: str | None
    suburb: str | None
    status: str | None
    reason: str | None
    event_type: str | None
    impact_type: str | None
    delay: str | None
    description: str | None
    advice: str | None
    latitude: float
    longitude: float
    distance_km: float
    last_updated: str | None = None


@dataclass(frozen=True)
class PlannedRoadOccupancy:
    """Active Brisbane City Council planned temporary road occupancy.

    Individual contact details published upstream are intentionally omitted.
    """

    certificate: str
    road_primary: str
    first_cross_street: str | None = None
    second_cross_street: str | None = None
    suburb: str | None = None
    ward: str | None = None
    closure_type: str | None = None
    direction: str | None = None
    job_description: str | None = None
    period: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    start_time: str | None = None
    finish_time: str | None = None


@dataclass(frozen=True)
class StormTideReading:
    """Latest QLD DESI storm-tide gauge reading near Brisbane."""

    site: str
    datetime_str: str
    water_level: float | None
    prediction: float | None
    residual: float | None
    latitude: float
    longitude: float
    distance_km: float


@dataclass(frozen=True)
class WaveBuoyReading:
    """Latest QLD DESI coastal wave-buoy reading near Brisbane."""

    site: str
    datetime_str: str
    hs: float | None
    hmax: float | None
    tp: float | None
    tz: float | None
    sst: float | None
    direction: float | None
    latitude: float
    longitude: float
    distance_km: float


@dataclass(frozen=True)
class DamLevel:
    """Seqwater dam storage level percentage."""

    key: str
    name: str
    percentage: float
    source_id: str | None = None


@dataclass(frozen=True)
class WaterQualityReading:
    """Latest BCC recreational waterway enterococci reading at one site."""

    site_no: str
    site_name: str
    location_description: str | None
    sample_date: date | None
    value: float | None
    raw_value: str | None
    health_risk: str
    latitude: float
    longitude: float
    distance_km: float


@dataclass(frozen=True)
class CouncilEvent:
    """Upcoming Brisbane City Council event."""

    subject: str
    start_datetime: datetime
    end_datetime: datetime | None = None
    location: str | None = None
    web_link: str | None = None
    description: str | None = None


@dataclass(frozen=True)
class HolidayEvent:
    """Queensland public holiday or state school holiday period."""

    name: str
    start_date: date
    end_date: date
    kind: str
    description: str = ""


@dataclass(frozen=True)
class PropertyProfile:
    """Spatial ward, suburb, and kerbside large item schedule for a zone."""

    ward: str | None = None
    suburb: str | None = None
    large_item_schedule: LargeItemSchedule | None = None


@dataclass(frozen=True)
class NearbyAmenity:
    """Nearest Brisbane City Council facility or amenity."""

    name: str
    amenity_type: str | None
    suburb: str | None
    address: str | None
    detail: str | None
    url: str | None
    latitude: float
    longitude: float
    distance_km: float


@dataclass(frozen=True)
class EmergencyData:
    """Aggregated fast-cadence telemetry, bushfire, and road incident data."""

    rain_gauge: RainGauge | None = None
    stream_gauge: StreamHeightGauge | None = None
    bushfire_warnings: tuple[BushfireWarning, ...] = ()
    road_incidents: tuple[RoadIncident, ...] = ()
    planned_road_occupancies: tuple[PlannedRoadOccupancy, ...] = ()


@dataclass(frozen=True)
class CoastAndWaterData:
    """Aggregated storm-tide, wave-buoy, waterway quality, and dam data."""

    storm_tide: StormTideReading | None = None
    wave_buoy: WaveBuoyReading | None = None
    water_quality: WaterQualityReading | None = None
    dams: dict[str, DamLevel] = field(default_factory=dict)


@dataclass(frozen=True)
class CommunityData:
    """Aggregated slow-cadence waste, events, amenities, profile, and holidays."""

    waste: WasteProperty | None = None
    property_profile: PropertyProfile | None = None
    events: tuple[CouncilEvent, ...] = ()
    nearest_waste_facility: NearbyAmenity | None = None
    nearest_library: NearbyAmenity | None = None
    nearest_swimming_pool: NearbyAmenity | None = None
    nearest_dog_park: NearbyAmenity | None = None
    nearest_ferry_terminal: NearbyAmenity | None = None
    public_holidays: tuple[HolidayEvent, ...] = ()
    school_holidays: tuple[HolidayEvent, ...] = ()


@dataclass
class BrisbaneRuntimeData:
    """Runtime data attached to the Home Assistant config entry."""

    client: BrisbaneClient
    emergency: EmergencyCoordinator
    coast: CoastAndWaterCoordinator
    community: CommunityCoordinator
