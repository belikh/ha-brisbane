"""Binary sensor platform for the Brisbane City Council integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import BrisbaneConfigEntry
from .const import (
    DEVICE_EMERGENCY,
    DEVICE_FLOOD,
    DEVICE_HOLIDAYS,
    DEVICE_WASTE,
)
from .entity import BrisbaneEntity
from .models import CommunityData, EmergencyData, HolidayEvent
from .waste import (
    effective_large_item_dates,
    green_bin_out_tonight,
    large_item_put_out_soon,
    put_bins_out_tonight,
    recycling_out_tonight,
)

DEVICE_NAME_WASTE = "Brisbane Waste"
DEVICE_NAME_EMERGENCY = "Brisbane Emergency"
DEVICE_NAME_FLOOD = "Brisbane Flood & Rain"
DEVICE_NAME_HOLIDAYS = "Brisbane Holidays"


@dataclass(frozen=True, kw_only=True)
class BrisbaneBinarySensorDescription[DataT](BinarySensorEntityDescription):
    """Describe a Brisbane City Council binary sensor entity."""

    device_group: str
    device_name: str
    is_on_fn: Callable[[DataT], bool | None]
    attrs_fn: Callable[[DataT], dict[str, Any]] | None = None


def _today() -> date:
    """Return today's local date using Home Assistant's configured timezone."""
    return dt_util.now().date()


def _waste_attrs(data: CommunityData) -> dict[str, Any]:
    """Return common attributes for bin-night binary sensors."""
    if data.waste is None:
        return {"collection_day": None, "address": None}
    return {
        "collection_day": data.waste.collection_day,
        "address": data.waste.address,
    }


def _large_item_is_on(data: CommunityData) -> bool:
    """Return True when kerbside large item put-out is upcoming or active."""
    schedule = (
        data.property_profile.large_item_schedule
        if data.property_profile is not None
        else None
    )
    put_out, collection = effective_large_item_dates(data.waste, schedule)
    return large_item_put_out_soon(put_out, collection, _today())


def _large_item_attrs(data: CommunityData) -> dict[str, Any]:
    """Return dates for the kerbside large item alert binary sensor."""
    schedule = (
        data.property_profile.large_item_schedule
        if data.property_profile is not None
        else None
    )
    put_out, collection = effective_large_item_dates(data.waste, schedule)
    return {
        "items_out_on_footpath": put_out.isoformat() if put_out else None,
        "date_of_collection": collection.isoformat() if collection else None,
    }


def _active_holiday(
    events: tuple[HolidayEvent, ...], today: date
) -> HolidayEvent | None:
    """Return the holiday covering *today*, if any."""
    for event in events:
        if event.start_date == today or (event.start_date <= today < event.end_date):
            return event
    return None


def _next_holiday_after(
    events: tuple[HolidayEvent, ...], today: date
) -> HolidayEvent | None:
    """Return the earliest holiday starting strictly after *today*."""
    upcoming = [event for event in events if event.start_date > today]
    if not upcoming:
        return None
    return min(upcoming, key=lambda event: event.start_date)


def _public_holiday_attrs(data: CommunityData) -> dict[str, Any]:
    """Return attributes for the QLD public holiday binary sensor."""
    today = _today()
    active = _active_holiday(data.public_holidays, today)
    nxt = _next_holiday_after(data.public_holidays, today)
    return {
        "holiday_name": active.name if active is not None else None,
        "next_holiday": nxt.name if nxt is not None else None,
        "next_holiday_date": nxt.start_date.isoformat() if nxt is not None else None,
    }


def _school_holiday_attrs(data: CommunityData) -> dict[str, Any]:
    """Return attributes for the QLD school holidays binary sensor."""
    today = _today()
    active = _active_holiday(data.school_holidays, today)
    nxt = _next_holiday_after(data.school_holidays, today)
    return {
        "current_period": active.name if active is not None else None,
        "next_holiday_name": nxt.name if nxt is not None else None,
        "next_holiday_start": nxt.start_date.isoformat() if nxt is not None else None,
    }


EMERGENCY_BINARY_SENSORS: tuple[BrisbaneBinarySensorDescription[EmergencyData], ...] = (
    BrisbaneBinarySensorDescription[EmergencyData](
        key="bushfire_warning_nearby",
        translation_key="bushfire_warning_nearby",
        device_class=BinarySensorDeviceClass.SAFETY,
        icon="mdi:fire-alert",
        device_group=DEVICE_EMERGENCY,
        device_name=DEVICE_NAME_EMERGENCY,
        is_on_fn=lambda data: bool(data.bushfire_warnings),
    ),
    BrisbaneBinarySensorDescription[EmergencyData](
        key="road_incidents_nearby",
        translation_key="road_incidents_nearby",
        device_class=BinarySensorDeviceClass.PROBLEM,
        icon="mdi:road-variant",
        device_group=DEVICE_EMERGENCY,
        device_name=DEVICE_NAME_EMERGENCY,
        is_on_fn=lambda data: bool(data.road_incidents),
    ),
    BrisbaneBinarySensorDescription[EmergencyData](
        key="local_flood_alert",
        translation_key="local_flood_alert",
        device_class=BinarySensorDeviceClass.SAFETY,
        icon="mdi:home-flood",
        device_group=DEVICE_FLOOD,
        device_name=DEVICE_NAME_FLOOD,
        is_on_fn=lambda data: bool(
            data.stream_gauge and data.stream_gauge.is_flood_alert
        ),
    ),
)

COMMUNITY_BINARY_SENSORS: tuple[BrisbaneBinarySensorDescription[CommunityData], ...] = (
    BrisbaneBinarySensorDescription[CommunityData](
        key="put_bins_out_tonight",
        translation_key="put_bins_out_tonight",
        icon="mdi:trash-can-outline",
        device_group=DEVICE_WASTE,
        device_name=DEVICE_NAME_WASTE,
        is_on_fn=lambda data: put_bins_out_tonight(data.waste, _today()),
        attrs_fn=_waste_attrs,
    ),
    BrisbaneBinarySensorDescription[CommunityData](
        key="recycling_out_tonight",
        translation_key="recycling_out_tonight",
        icon="mdi:recycle",
        device_group=DEVICE_WASTE,
        device_name=DEVICE_NAME_WASTE,
        is_on_fn=lambda data: recycling_out_tonight(data.waste, _today()),
        attrs_fn=_waste_attrs,
    ),
    BrisbaneBinarySensorDescription[CommunityData](
        key="green_bin_out_tonight",
        translation_key="green_bin_out_tonight",
        icon="mdi:leaf",
        device_group=DEVICE_WASTE,
        device_name=DEVICE_NAME_WASTE,
        is_on_fn=lambda data: green_bin_out_tonight(data.waste, _today()),
        attrs_fn=_waste_attrs,
    ),
    BrisbaneBinarySensorDescription[CommunityData](
        key="large_item_put_out_soon",
        translation_key="large_item_put_out_soon",
        icon="mdi:sofa-outline",
        device_group=DEVICE_WASTE,
        device_name=DEVICE_NAME_WASTE,
        is_on_fn=_large_item_is_on,
        attrs_fn=_large_item_attrs,
    ),
    BrisbaneBinarySensorDescription[CommunityData](
        key="qld_public_holiday",
        translation_key="qld_public_holiday",
        icon="mdi:calendar-star",
        device_group=DEVICE_HOLIDAYS,
        device_name=DEVICE_NAME_HOLIDAYS,
        is_on_fn=lambda data: (
            _active_holiday(data.public_holidays, _today()) is not None
        ),
        attrs_fn=_public_holiday_attrs,
    ),
    BrisbaneBinarySensorDescription[CommunityData](
        key="qld_school_holidays",
        translation_key="qld_school_holidays",
        icon="mdi:school-outline",
        device_group=DEVICE_HOLIDAYS,
        device_name=DEVICE_NAME_HOLIDAYS,
        is_on_fn=lambda data: (
            _active_holiday(data.school_holidays, _today()) is not None
        ),
        attrs_fn=_school_holiday_attrs,
    ),
)


class BrisbaneBinarySensor[DataT](
    BrisbaneEntity[DataUpdateCoordinator[DataT]], BinarySensorEntity
):
    """Coordinator-backed binary sensor entity for Brisbane City Council."""

    entity_description: BrisbaneBinarySensorDescription[DataT]

    def __init__(
        self,
        coordinator: DataUpdateCoordinator[DataT],
        entry_id: str,
        description: BrisbaneBinarySensorDescription[DataT],
    ) -> None:
        """Initialise the binary sensor from its entity description."""
        super().__init__(
            coordinator=coordinator,
            entry_id=entry_id,
            group_key=description.device_group,
            device_name=description.device_name,
            unique_suffix=description.key,
        )
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Return True if the binary sensor condition is active."""
        if self.coordinator.data is None:
            return None
        return self.entity_description.is_on_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra state attributes for the binary sensor."""
        if self.coordinator.data is None or self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BrisbaneConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Brisbane City Council binary sensor entities from a config entry."""
    runtime = entry.runtime_data
    entities: list[BinarySensorEntity] = [
        *(
            BrisbaneBinarySensor(runtime.emergency, entry.entry_id, desc)
            for desc in EMERGENCY_BINARY_SENSORS
        ),
        *(
            BrisbaneBinarySensor(runtime.community, entry.entry_id, desc)
            for desc in COMMUNITY_BINARY_SENSORS
        ),
    ]
    async_add_entities(entities)
