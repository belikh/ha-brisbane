"""Sensor platform for the Brisbane City Council integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfLength,
    UnitOfPrecipitationDepth,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import BrisbaneConfigEntry
from .const import (
    DEVICE_COAST,
    DEVICE_COMMUNITY,
    DEVICE_EMERGENCY,
    DEVICE_FLOOD,
    DEVICE_PROPERTY,
    DEVICE_WASTE,
    EVENT_LOOKAHEAD_DAYS,
    SEQWATER_TARGET_DAMS,
)
from .entity import BrisbaneEntity
from .models import (
    BushfireWarning,
    CoastAndWaterData,
    CommunityData,
    EmergencyData,
    NearbyAmenity,
)
from .waste import (
    collection_type,
    effective_large_item_dates,
    next_collection_date,
    next_green_date,
    next_recycling_date,
    this_week_bins,
)

DEVICE_NAME_WASTE = "Brisbane Waste"
DEVICE_NAME_EMERGENCY = "Brisbane Emergency"
DEVICE_NAME_FLOOD = "Brisbane Flood & Rain"
DEVICE_NAME_COAST = "Brisbane Coast & Water"
DEVICE_NAME_COMMUNITY = "Brisbane Community"
DEVICE_NAME_PROPERTY = "Brisbane Property"


@dataclass(frozen=True, kw_only=True)
class BrisbaneSensorDescription[DataT](SensorEntityDescription):
    """Describe a Brisbane City Council sensor entity."""

    device_group: str
    device_name: str
    value_fn: Callable[[DataT], StateType | date | datetime]
    attrs_fn: Callable[[DataT], dict[str, Any]] | None = None


def _today() -> date:
    """Return today's local date using Home Assistant's configured timezone."""
    return dt_util.now().date()


def _bushfire_severity_rank(level: str) -> int:
    """Rank QFD bushfire warning levels from lowest to highest severity."""
    lowered = level.lower()
    if "emergency" in lowered:
        return 3
    if "watch" in lowered:
        return 2
    if "advice" in lowered:
        return 1
    return 0


def _highest_bushfire_level(warnings: tuple[BushfireWarning, ...]) -> str | None:
    """Return the highest-severity warning level among active bushfire warnings."""
    if not warnings:
        return None
    return max(warnings, key=lambda item: _bushfire_severity_rank(item.level)).level


def _amenity_attrs(amenity: NearbyAmenity | None) -> dict[str, Any]:
    """Return common attributes for a nearest-amenity sensor."""
    if amenity is None:
        return {
            "amenity_type": None,
            "suburb": None,
            "address": None,
            "detail": None,
            "url": None,
            "distance_km": None,
        }
    return {
        "amenity_type": amenity.amenity_type,
        "suburb": amenity.suburb,
        "address": amenity.address,
        "detail": amenity.detail,
        "url": amenity.url,
        "distance_km": amenity.distance_km,
    }


def _next_bin_value(data: CommunityData) -> date | None:
    """Return the next general waste (red bin) collection date."""
    return next_collection_date(data.waste, _today())


def _next_bin_attrs(data: CommunityData) -> dict[str, Any]:
    """Return attributes for the next bin collection sensor."""
    today = _today()
    nxt = next_collection_date(data.waste, today)
    bins = list(this_week_bins(data.waste, today))
    return {
        "collection_day": data.waste.collection_day if data.waste else None,
        "bins": bins,
        "days_until": (nxt - today).days if nxt is not None else None,
        "address": data.waste.address if data.waste else None,
    }


def _next_recycle_value(data: CommunityData) -> date | None:
    """Return the next yellow recycling collection date."""
    return next_recycling_date(data.waste, _today())


def _next_recycle_attrs(data: CommunityData) -> dict[str, Any]:
    """Return attributes for the next recycling collection sensor."""
    today = _today()
    nxt = next_recycling_date(data.waste, today)
    return {
        "days_until": (nxt - today).days if nxt is not None else None,
        "collection_day": data.waste.collection_day if data.waste else None,
    }


def _next_green_value(data: CommunityData) -> date | None:
    """Return the next green waste collection date."""
    return next_green_date(data.waste, _today())


def _next_green_attrs(data: CommunityData) -> dict[str, Any]:
    """Return attributes for the next green waste collection sensor."""
    today = _today()
    nxt = next_green_date(data.waste, today)
    return {
        "days_until": (nxt - today).days if nxt is not None else None,
        "collection_day": data.waste.collection_day if data.waste else None,
    }


def _bin_day_value(data: CommunityData) -> str | None:
    """Return the title-cased kerbside collection weekday."""
    if data.waste is None or not data.waste.collection_day:
        return None
    cleaned = data.waste.collection_day.strip()
    return cleaned.title() if cleaned else None


def _this_week_bins_value(data: CommunityData) -> str | None:
    """Return a readable summary of bins due on the next collection day."""
    bins = this_week_bins(data.waste, _today())
    return " & ".join(bins) if bins else None


def _this_week_bins_attrs(data: CommunityData) -> dict[str, Any]:
    """Return attributes for the this-week bins sensor."""
    today = _today()
    return {
        "bins": list(this_week_bins(data.waste, today)),
        "collection_type": collection_type(data.waste, today),
    }


def _large_item_dates(data: CommunityData) -> tuple[date | None, date | None]:
    """Return effective kerbside large item ``(put_out, collection)`` dates."""
    schedule = (
        data.property_profile.large_item_schedule
        if data.property_profile is not None
        else None
    )
    return effective_large_item_dates(data.waste, schedule)


def _large_item_attrs(data: CommunityData, target: date | None) -> dict[str, Any]:
    """Return attributes for kerbside large item sensors."""
    today = _today()
    schedule = (
        data.property_profile.large_item_schedule
        if data.property_profile is not None
        else None
    )
    source = (
        "property"
        if data.waste is not None
        and (
            data.waste.large_item_put_out is not None
            or data.waste.large_item_collection is not None
        )
        else ("suburb" if schedule is not None else None)
    )
    return {
        "days_until": (target - today).days if target is not None else None,
        "week": schedule.week if schedule is not None else None,
        "suburb": (
            data.waste.suburb
            if data.waste is not None and data.waste.suburb
            else (schedule.suburb if schedule is not None else None)
        ),
        "source": source,
    }


def _bushfire_attrs(data: EmergencyData) -> dict[str, Any]:
    """Return attributes for the QFD bushfire warnings sensor."""
    nearest_km = min(
        (warning.distance_km for warning in data.bushfire_warnings),
        default=None,
    )
    return {
        "highest_level": _highest_bushfire_level(data.bushfire_warnings),
        "nearest_km": nearest_km,
        "warnings": [
            {
                "title": warning.title,
                "level": warning.level,
                "call_to_action": warning.call_to_action,
                "distance_km": warning.distance_km,
            }
            for warning in data.bushfire_warnings[:10]
        ],
    }


def _road_incidents_attrs(data: EmergencyData) -> dict[str, Any]:
    """Return attributes for the QLDTraffic road incidents sensor."""
    nearest_km = min(
        (incident.distance_km for incident in data.road_incidents),
        default=None,
    )
    return {
        "nearest_km": nearest_km,
        "incidents": [
            {
                "title": incident.title,
                "road": incident.road,
                "suburb": incident.suburb,
                "status": incident.status,
                "reason": incident.reason,
                "event_type": incident.event_type,
                "impact_type": incident.impact_type,
                "delay": incident.delay,
                "distance_km": incident.distance_km,
            }
            for incident in data.road_incidents[:15]
        ],
    }


def _planned_occupancies_attrs(data: EmergencyData) -> dict[str, Any]:
    """Return attributes for active BCC planned road occupancies (no PII)."""
    return {
        "occupancies": [
            {
                "certificate": occ.certificate,
                "road_primary": occ.road_primary,
                "first_cross_street": occ.first_cross_street,
                "second_cross_street": occ.second_cross_street,
                "suburb": occ.suburb,
                "ward": occ.ward,
                "closure_type": occ.closure_type,
                "direction": occ.direction,
                "job_description": occ.job_description,
                "period": occ.period,
                "start_date": occ.start_date.isoformat() if occ.start_date else None,
                "end_date": occ.end_date.isoformat() if occ.end_date else None,
                "start_time": occ.start_time,
                "finish_time": occ.finish_time,
            }
            for occ in data.planned_road_occupancies[:15]
        ]
    }


def _upcoming_events_window(data: CommunityData) -> list[Any]:
    """Return events starting within the next ``EVENT_LOOKAHEAD_DAYS`` days."""
    now = dt_util.now().astimezone(UTC)
    horizon = now + timedelta(days=EVENT_LOOKAHEAD_DAYS)
    return [ev for ev in data.events if now <= ev.start_datetime <= horizon]


def _make_dam_description(
    key: str, label: str
) -> BrisbaneSensorDescription[CoastAndWaterData]:
    """Build a Seqwater dam storage percentage sensor description."""

    def _value(data: CoastAndWaterData) -> StateType:
        return data.dams[key].percentage if key in data.dams else None

    def _attrs(data: CoastAndWaterData) -> dict[str, Any]:
        return {
            "dam_name": data.dams[key].name if key in data.dams else label,
            "source_id": data.dams[key].source_id if key in data.dams else None,
        }

    return BrisbaneSensorDescription[CoastAndWaterData](
        key=f"dam_{key}",
        translation_key=f"dam_{key}",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:water-percent",
        device_group=DEVICE_COAST,
        device_name=DEVICE_NAME_COAST,
        value_fn=_value,
        attrs_fn=_attrs,
    )


EMERGENCY_SENSORS: tuple[BrisbaneSensorDescription[EmergencyData], ...] = (
    BrisbaneSensorDescription[EmergencyData](
        key="bushfire_warnings",
        translation_key="bushfire_warnings",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:fire-alert",
        device_group=DEVICE_EMERGENCY,
        device_name=DEVICE_NAME_EMERGENCY,
        value_fn=lambda data: len(data.bushfire_warnings),
        attrs_fn=_bushfire_attrs,
    ),
    BrisbaneSensorDescription[EmergencyData](
        key="road_incidents",
        translation_key="road_incidents",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:road-variant",
        device_group=DEVICE_EMERGENCY,
        device_name=DEVICE_NAME_EMERGENCY,
        value_fn=lambda data: len(data.road_incidents),
        attrs_fn=_road_incidents_attrs,
    ),
    BrisbaneSensorDescription[EmergencyData](
        key="planned_road_occupancies",
        translation_key="planned_road_occupancies",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:traffic-cone",
        device_group=DEVICE_EMERGENCY,
        device_name=DEVICE_NAME_EMERGENCY,
        value_fn=lambda data: len(data.planned_road_occupancies),
        attrs_fn=_planned_occupancies_attrs,
    ),
    BrisbaneSensorDescription[EmergencyData](
        key="nearest_rainfall_1h",
        translation_key="nearest_rainfall_1h",
        device_class=SensorDeviceClass.PRECIPITATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPrecipitationDepth.MILLIMETERS,
        icon="mdi:weather-pouring",
        device_group=DEVICE_FLOOD,
        device_name=DEVICE_NAME_FLOOD,
        value_fn=lambda data: data.rain_gauge.rainfall_1h if data.rain_gauge else None,
        attrs_fn=lambda data: (
            {
                "site_name": data.rain_gauge.site_name,
                "sensor_id": data.rain_gauge.sensor_id,
                "location_id": data.rain_gauge.location_id,
                "distance_km": data.rain_gauge.distance_km,
                "latest_reading": data.rain_gauge.latest_reading,
                "last_reading_time": (
                    data.rain_gauge.last_reading_time.isoformat()
                    if data.rain_gauge.last_reading_time
                    else None
                ),
            }
            if data.rain_gauge
            else {}
        ),
    ),
    BrisbaneSensorDescription[EmergencyData](
        key="nearest_rainfall_24h",
        translation_key="nearest_rainfall_24h",
        device_class=SensorDeviceClass.PRECIPITATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPrecipitationDepth.MILLIMETERS,
        icon="mdi:weather-rainy",
        device_group=DEVICE_FLOOD,
        device_name=DEVICE_NAME_FLOOD,
        value_fn=lambda data: data.rain_gauge.rainfall_24h if data.rain_gauge else None,
        attrs_fn=lambda data: (
            {
                "site_name": data.rain_gauge.site_name,
                "sensor_id": data.rain_gauge.sensor_id,
                "distance_km": data.rain_gauge.distance_km,
            }
            if data.rain_gauge
            else {}
        ),
    ),
    BrisbaneSensorDescription[EmergencyData](
        key="nearest_stream_level",
        translation_key="nearest_stream_level",
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfLength.METERS,
        icon="mdi:waves-arrow-up",
        device_group=DEVICE_FLOOD,
        device_name=DEVICE_NAME_FLOOD,
        value_fn=lambda data: (
            data.stream_gauge.water_level if data.stream_gauge else None
        ),
        attrs_fn=lambda data: (
            {
                "site_name": data.stream_gauge.site_name,
                "sensor_id": data.stream_gauge.sensor_id,
                "location_id": data.stream_gauge.location_id,
                "distance_km": data.stream_gauge.distance_km,
                "minor_flood_level": data.stream_gauge.minor_flood_level,
                "moderate_flood_level": data.stream_gauge.moderate_flood_level,
                "major_flood_level": data.stream_gauge.major_flood_level,
                "major_top_level": data.stream_gauge.major_top_level,
                "flood_status": data.stream_gauge.flood_status,
                "flood_margin": data.stream_gauge.flood_margin,
                "is_flood_alert": data.stream_gauge.is_flood_alert,
                "last_reading_time": (
                    data.stream_gauge.last_reading_time.isoformat()
                    if data.stream_gauge.last_reading_time
                    else None
                ),
            }
            if data.stream_gauge
            else {}
        ),
    ),
)

COAST_SENSORS: tuple[BrisbaneSensorDescription[CoastAndWaterData], ...] = (
    BrisbaneSensorDescription[CoastAndWaterData](
        key="storm_tide_level",
        translation_key="storm_tide_level",
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfLength.METERS,
        icon="mdi:tide-high",
        device_group=DEVICE_COAST,
        device_name=DEVICE_NAME_COAST,
        value_fn=lambda data: data.storm_tide.water_level if data.storm_tide else None,
        attrs_fn=lambda data: (
            {
                "site": data.storm_tide.site,
                "prediction": data.storm_tide.prediction,
                "residual": data.storm_tide.residual,
                "distance_km": data.storm_tide.distance_km,
                "datetime": data.storm_tide.datetime_str,
            }
            if data.storm_tide
            else {}
        ),
    ),
    BrisbaneSensorDescription[CoastAndWaterData](
        key="storm_tide_residual",
        translation_key="storm_tide_residual",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfLength.METERS,
        icon="mdi:wave",
        device_group=DEVICE_COAST,
        device_name=DEVICE_NAME_COAST,
        value_fn=lambda data: data.storm_tide.residual if data.storm_tide else None,
        attrs_fn=lambda data: (
            {
                "site": data.storm_tide.site,
                "distance_km": data.storm_tide.distance_km,
            }
            if data.storm_tide
            else {}
        ),
    ),
    BrisbaneSensorDescription[CoastAndWaterData](
        key="wave_height",
        translation_key="wave_height",
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfLength.METERS,
        icon="mdi:waves",
        device_group=DEVICE_COAST,
        device_name=DEVICE_NAME_COAST,
        value_fn=lambda data: data.wave_buoy.hs if data.wave_buoy else None,
        attrs_fn=lambda data: (
            {
                "site": data.wave_buoy.site,
                "hmax": data.wave_buoy.hmax,
                "tp": data.wave_buoy.tp,
                "tz": data.wave_buoy.tz,
                "direction": data.wave_buoy.direction,
                "distance_km": data.wave_buoy.distance_km,
                "datetime": data.wave_buoy.datetime_str,
            }
            if data.wave_buoy
            else {}
        ),
    ),
    BrisbaneSensorDescription[CoastAndWaterData](
        key="sea_temperature",
        translation_key="sea_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        icon="mdi:thermometer-water",
        device_group=DEVICE_COAST,
        device_name=DEVICE_NAME_COAST,
        value_fn=lambda data: data.wave_buoy.sst if data.wave_buoy else None,
        attrs_fn=lambda data: (
            {
                "site": data.wave_buoy.site,
                "distance_km": data.wave_buoy.distance_km,
            }
            if data.wave_buoy
            else {}
        ),
    ),
    BrisbaneSensorDescription[CoastAndWaterData](
        key="water_quality_enterococci",
        translation_key="water_quality_enterococci",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="CFU/100 mL",
        icon="mdi:water-check",
        device_group=DEVICE_COAST,
        device_name=DEVICE_NAME_COAST,
        value_fn=lambda data: data.water_quality.value if data.water_quality else None,
        attrs_fn=lambda data: (
            {
                "site_name": data.water_quality.site_name,
                "site_no": data.water_quality.site_no,
                "location_description": data.water_quality.location_description,
                "sample_date": (
                    data.water_quality.sample_date.isoformat()
                    if data.water_quality.sample_date
                    else None
                ),
                "raw_value": data.water_quality.raw_value,
                "health_risk": data.water_quality.health_risk,
                "distance_km": data.water_quality.distance_km,
            }
            if data.water_quality
            else {}
        ),
    ),
    *(
        _make_dam_description(dam_key, dam_name)
        for dam_key, dam_name in SEQWATER_TARGET_DAMS.items()
    ),
)

COMMUNITY_SENSORS: tuple[BrisbaneSensorDescription[CommunityData], ...] = (
    BrisbaneSensorDescription[CommunityData](
        key="next_bin_collection",
        translation_key="next_bin_collection",
        device_class=SensorDeviceClass.DATE,
        icon="mdi:trash-can-outline",
        device_group=DEVICE_WASTE,
        device_name=DEVICE_NAME_WASTE,
        value_fn=_next_bin_value,
        attrs_fn=_next_bin_attrs,
    ),
    BrisbaneSensorDescription[CommunityData](
        key="next_recycling_collection",
        translation_key="next_recycling_collection",
        device_class=SensorDeviceClass.DATE,
        icon="mdi:recycle",
        device_group=DEVICE_WASTE,
        device_name=DEVICE_NAME_WASTE,
        value_fn=_next_recycle_value,
        attrs_fn=_next_recycle_attrs,
    ),
    BrisbaneSensorDescription[CommunityData](
        key="next_green_collection",
        translation_key="next_green_collection",
        device_class=SensorDeviceClass.DATE,
        icon="mdi:leaf",
        device_group=DEVICE_WASTE,
        device_name=DEVICE_NAME_WASTE,
        value_fn=_next_green_value,
        attrs_fn=_next_green_attrs,
    ),
    BrisbaneSensorDescription[CommunityData](
        key="bin_day",
        translation_key="bin_day",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:calendar-week",
        device_group=DEVICE_WASTE,
        device_name=DEVICE_NAME_WASTE,
        value_fn=_bin_day_value,
        attrs_fn=lambda data: {
            "address": data.waste.address if data.waste else None,
            "suburb": data.waste.suburb if data.waste else None,
        },
    ),
    BrisbaneSensorDescription[CommunityData](
        key="this_week_bins",
        translation_key="this_week_bins",
        icon="mdi:delete-variant",
        device_group=DEVICE_WASTE,
        device_name=DEVICE_NAME_WASTE,
        value_fn=_this_week_bins_value,
        attrs_fn=_this_week_bins_attrs,
    ),
    BrisbaneSensorDescription[CommunityData](
        key="large_item_put_out",
        translation_key="large_item_put_out",
        device_class=SensorDeviceClass.DATE,
        icon="mdi:sofa-outline",
        device_group=DEVICE_WASTE,
        device_name=DEVICE_NAME_WASTE,
        value_fn=lambda data: _large_item_dates(data)[0],
        attrs_fn=lambda data: _large_item_attrs(data, _large_item_dates(data)[0]),
    ),
    BrisbaneSensorDescription[CommunityData](
        key="large_item_collection",
        translation_key="large_item_collection",
        device_class=SensorDeviceClass.DATE,
        icon="mdi:truck-outline",
        device_group=DEVICE_WASTE,
        device_name=DEVICE_NAME_WASTE,
        value_fn=lambda data: _large_item_dates(data)[1],
        attrs_fn=lambda data: _large_item_attrs(data, _large_item_dates(data)[1]),
    ),
    BrisbaneSensorDescription[CommunityData](
        key="upcoming_events",
        translation_key="upcoming_events",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:calendar-multiple",
        device_group=DEVICE_COMMUNITY,
        device_name=DEVICE_NAME_COMMUNITY,
        value_fn=lambda data: len(_upcoming_events_window(data)),
        attrs_fn=lambda data: {
            "window_days": EVENT_LOOKAHEAD_DAYS,
            "events": [
                {
                    "subject": ev.subject,
                    "start": dt_util.as_local(ev.start_datetime).isoformat(),
                    "location": ev.location,
                }
                for ev in _upcoming_events_window(data)[:10]
            ],
        },
    ),
    BrisbaneSensorDescription[CommunityData](
        key="next_event",
        translation_key="next_event",
        icon="mdi:calendar-clock",
        device_group=DEVICE_COMMUNITY,
        device_name=DEVICE_NAME_COMMUNITY,
        value_fn=lambda data: data.events[0].subject if data.events else None,
        attrs_fn=lambda data: (
            {
                "start": dt_util.as_local(data.events[0].start_datetime).isoformat(),
                "end": (
                    dt_util.as_local(data.events[0].end_datetime).isoformat()
                    if data.events[0].end_datetime
                    else None
                ),
                "location": data.events[0].location,
                "web_link": data.events[0].web_link,
            }
            if data.events
            else {}
        ),
    ),
    BrisbaneSensorDescription[CommunityData](
        key="nearest_waste_facility",
        translation_key="nearest_waste_facility",
        icon="mdi:dump-truck",
        device_group=DEVICE_COMMUNITY,
        device_name=DEVICE_NAME_COMMUNITY,
        value_fn=lambda data: (
            data.nearest_waste_facility.name if data.nearest_waste_facility else None
        ),
        attrs_fn=lambda data: _amenity_attrs(data.nearest_waste_facility),
    ),
    BrisbaneSensorDescription[CommunityData](
        key="nearest_library",
        translation_key="nearest_library",
        icon="mdi:library",
        device_group=DEVICE_COMMUNITY,
        device_name=DEVICE_NAME_COMMUNITY,
        value_fn=lambda data: (
            data.nearest_library.name if data.nearest_library else None
        ),
        attrs_fn=lambda data: _amenity_attrs(data.nearest_library),
    ),
    BrisbaneSensorDescription[CommunityData](
        key="nearest_swimming_pool",
        translation_key="nearest_swimming_pool",
        icon="mdi:pool",
        device_group=DEVICE_COMMUNITY,
        device_name=DEVICE_NAME_COMMUNITY,
        value_fn=lambda data: (
            data.nearest_swimming_pool.name if data.nearest_swimming_pool else None
        ),
        attrs_fn=lambda data: _amenity_attrs(data.nearest_swimming_pool),
    ),
    BrisbaneSensorDescription[CommunityData](
        key="nearest_dog_park",
        translation_key="nearest_dog_park",
        icon="mdi:dog-side",
        device_group=DEVICE_COMMUNITY,
        device_name=DEVICE_NAME_COMMUNITY,
        value_fn=lambda data: (
            data.nearest_dog_park.name if data.nearest_dog_park else None
        ),
        attrs_fn=lambda data: _amenity_attrs(data.nearest_dog_park),
    ),
    BrisbaneSensorDescription[CommunityData](
        key="nearest_ferry_terminal",
        translation_key="nearest_ferry_terminal",
        icon="mdi:ferry",
        device_group=DEVICE_COMMUNITY,
        device_name=DEVICE_NAME_COMMUNITY,
        value_fn=lambda data: (
            data.nearest_ferry_terminal.name if data.nearest_ferry_terminal else None
        ),
        attrs_fn=lambda data: _amenity_attrs(data.nearest_ferry_terminal),
    ),
    BrisbaneSensorDescription[CommunityData](
        key="council_ward",
        translation_key="council_ward",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:map-marker-radius",
        device_group=DEVICE_PROPERTY,
        device_name=DEVICE_NAME_PROPERTY,
        value_fn=lambda data: (
            data.property_profile.ward.title()
            if data.property_profile and data.property_profile.ward
            else None
        ),
    ),
    BrisbaneSensorDescription[CommunityData](
        key="suburb",
        translation_key="suburb",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:home-city-outline",
        device_group=DEVICE_PROPERTY,
        device_name=DEVICE_NAME_PROPERTY,
        value_fn=lambda data: (
            data.property_profile.suburb.title()
            if data.property_profile and data.property_profile.suburb
            else None
        ),
    ),
)


class BrisbaneSensor[DataT](BrisbaneEntity[DataUpdateCoordinator[DataT]], SensorEntity):
    """Coordinator-backed sensor entity for Brisbane City Council."""

    entity_description: BrisbaneSensorDescription[DataT]

    def __init__(
        self,
        coordinator: DataUpdateCoordinator[DataT],
        entry_id: str,
        description: BrisbaneSensorDescription[DataT],
    ) -> None:
        """Initialise the sensor from its entity description."""
        super().__init__(
            coordinator=coordinator,
            entry_id=entry_id,
            group_key=description.device_group,
            device_name=description.device_name,
            unique_suffix=description.key,
        )
        self.entity_description = description

    @property
    def native_value(self) -> StateType | date | datetime:
        """Return the sensor value from coordinator data."""
        if self.coordinator.data is None:
            return None
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra state attributes from coordinator data."""
        if self.coordinator.data is None or self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BrisbaneConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Brisbane City Council sensor entities from a config entry."""
    runtime = entry.runtime_data
    entities: list[SensorEntity] = [
        *(
            BrisbaneSensor(runtime.emergency, entry.entry_id, desc)
            for desc in EMERGENCY_SENSORS
        ),
        *(
            BrisbaneSensor(runtime.coast, entry.entry_id, desc)
            for desc in COAST_SENSORS
        ),
        *(
            BrisbaneSensor(runtime.community, entry.entry_id, desc)
            for desc in COMMUNITY_SENSORS
        ),
    ]
    async_add_entities(entities)
