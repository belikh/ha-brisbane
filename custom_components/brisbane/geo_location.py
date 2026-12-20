"""Geolocation entities for live Brisbane bushfire and road incidents."""

from __future__ import annotations

from typing import Any

from homeassistant.components.geo_location import GeolocationEvent
from homeassistant.const import UnitOfLength
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import BrisbaneConfigEntry
from .const import DEVICE_EMERGENCY, DOMAIN
from .entity import device_info_for
from .models import BushfireWarning, EmergencyData, RoadIncident
from .proximity import is_valid_coordinate

_DEVICE_EMERGENCY_NAME = "Brisbane Emergency"


class BrisbaneBushfireGeoEvent(GeolocationEvent):
    """Live QFD bushfire warning pin for the Home Assistant Map card."""

    _attr_source = DOMAIN
    _attr_should_poll = False
    _attr_icon = "mdi:fire-alert"
    _attr_unit_of_measurement = UnitOfLength.KILOMETERS

    def __init__(self, entry_id: str, warning: BushfireWarning) -> None:
        """Initialise a bushfire geolocation event entity."""
        self._attr_unique_id = f"{entry_id}_geo_bushfire_{warning.unique_id}"
        self._attr_device_info = device_info_for(
            entry_id, DEVICE_EMERGENCY, _DEVICE_EMERGENCY_NAME
        )
        self._apply_warning(warning)

    def _apply_warning(self, warning: BushfireWarning) -> None:
        """Apply bushfire warning fields to entity attributes."""
        self._attr_name = warning.title or f"Bushfire Warning ({warning.level})"
        self._attr_latitude = warning.latitude
        self._attr_longitude = warning.longitude
        self._attr_distance = round(warning.distance_km, 2)
        self._attr_extra_state_attributes: dict[str, Any] = {
            "incident_type": "bushfire",
            "warning_id": warning.unique_id,
            "title": warning.title,
            "level": warning.level,
            "call_to_action": warning.call_to_action,
            "text": warning.text,
            "distance_km": round(warning.distance_km, 2),
        }

    @callback
    def async_update_warning(self, warning: BushfireWarning) -> None:
        """Update this entity in place from a refreshed warning."""
        self._apply_warning(warning)
        if self.hass is not None:
            self.async_write_ha_state()


class BrisbaneRoadGeoEvent(GeolocationEvent):
    """Live QLDTraffic road incident pin for the Home Assistant Map card."""

    _attr_source = DOMAIN
    _attr_should_poll = False
    _attr_icon = "mdi:road-variant"
    _attr_unit_of_measurement = UnitOfLength.KILOMETERS

    def __init__(self, entry_id: str, incident: RoadIncident) -> None:
        """Initialise a road incident geolocation event entity."""
        self._attr_unique_id = (
            f"{entry_id}_geo_road_{incident.source}_{incident.incident_id}"
        )
        self._attr_device_info = device_info_for(
            entry_id, DEVICE_EMERGENCY, _DEVICE_EMERGENCY_NAME
        )
        self._apply_incident(incident)

    def _apply_incident(self, incident: RoadIncident) -> None:
        """Apply road incident fields to entity attributes."""
        self._attr_name = incident.title or incident.road or "Road Incident"
        self._attr_latitude = incident.latitude
        self._attr_longitude = incident.longitude
        self._attr_distance = round(incident.distance_km, 2)
        self._attr_extra_state_attributes: dict[str, Any] = {
            "incident_type": "road_incident",
            "incident_id": incident.incident_id,
            "data_source": incident.source,
            "title": incident.title,
            "road": incident.road,
            "suburb": incident.suburb,
            "status": incident.status,
            "reason": incident.reason,
            "event_type": incident.event_type,
            "impact_type": incident.impact_type,
            "delay": incident.delay,
            "description": incident.description,
            "advice": incident.advice,
            "last_updated": incident.last_updated,
            "distance_km": round(incident.distance_km, 2),
        }

    @callback
    def async_update_incident(self, incident: RoadIncident) -> None:
        """Update this entity in place from a refreshed road incident."""
        self._apply_incident(incident)
        if self.hass is not None:
            self.async_write_ha_state()


async def _async_remove_geo_entity(
    hass: HomeAssistant, entity: GeolocationEvent
) -> None:
    """Remove a cleared geolocation entity from state machine and registry."""
    entity_id = entity.entity_id
    if entity.hass is not None:
        await entity.async_remove(force_remove=True)
    if entity_id:
        ent_reg = er.async_get(hass)
        if ent_reg.async_get(entity_id) is not None:
            ent_reg.async_remove(entity_id)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BrisbaneConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up dynamic Brisbane City Council geolocation entities."""
    coordinator = entry.runtime_data.emergency
    tracked_bushfires: dict[str, BrisbaneBushfireGeoEvent] = {}
    tracked_roads: dict[str, BrisbaneRoadGeoEvent] = {}

    @callback
    def _async_sync_entities() -> None:
        """Synchronise geolocation entities with the latest emergency data."""
        data: EmergencyData = coordinator.data or EmergencyData()
        new_entities: list[GeolocationEvent] = []

        current_fires: dict[str, BushfireWarning] = {
            warning.unique_id: warning
            for warning in data.bushfire_warnings
            if warning.unique_id
            and is_valid_coordinate(warning.latitude, warning.longitude)
        }
        for uid, warning in current_fires.items():
            existing_fire = tracked_bushfires.get(uid)
            if existing_fire is None:
                fire_entity = BrisbaneBushfireGeoEvent(entry.entry_id, warning)
                tracked_bushfires[uid] = fire_entity
                new_entities.append(fire_entity)
            else:
                existing_fire.async_update_warning(warning)

        for stale_uid in tuple(tracked_bushfires):
            if stale_uid not in current_fires:
                stale_fire = tracked_bushfires.pop(stale_uid)
                hass.async_create_task(_async_remove_geo_entity(hass, stale_fire))

        current_roads: dict[str, RoadIncident] = {
            f"{incident.source}:{incident.incident_id}": incident
            for incident in data.road_incidents
            if incident.incident_id
            and is_valid_coordinate(incident.latitude, incident.longitude)
        }
        for iid, incident in current_roads.items():
            existing_road = tracked_roads.get(iid)
            if existing_road is None:
                road_entity = BrisbaneRoadGeoEvent(entry.entry_id, incident)
                tracked_roads[iid] = road_entity
                new_entities.append(road_entity)
            else:
                existing_road.async_update_incident(incident)

        for stale_iid in tuple(tracked_roads):
            if stale_iid not in current_roads:
                stale_road = tracked_roads.pop(stale_iid)
                hass.async_create_task(_async_remove_geo_entity(hass, stale_road))

        if new_entities:
            async_add_entities(new_entities)

    entry.async_on_unload(coordinator.async_add_listener(_async_sync_entities))
    _async_sync_entities()
