"""Tiered DataUpdateCoordinators for Brisbane City Council."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .client import BrisbaneClient
from .const import (
    CONF_ADDRESS,
    CONF_BUSHFIRE_RADIUS_KM,
    CONF_COAST_INTERVAL_MIN,
    CONF_COMMUNITY_INTERVAL_HOURS,
    CONF_EMERGENCY_INTERVAL_MIN,
    CONF_RADIUS_KM,
    CONF_SCAN_INTERVAL,
    CONF_ZONE,
    DEFAULT_BUSHFIRE_RADIUS_KM,
    DEFAULT_COAST_INTERVAL,
    DEFAULT_COMMUNITY_INTERVAL,
    DEFAULT_DAM_REFRESH_INTERVAL,
    DEFAULT_EMERGENCY_INTERVAL,
    DEFAULT_RADIUS_KM,
    DEFAULT_ZONE,
    DOMAIN,
)
from .models import (
    CoastAndWaterData,
    CommunityData,
    EmergencyData,
    PlannedRoadOccupancy,
)

_LOGGER = logging.getLogger(__name__)


def get_entry_option(entry: ConfigEntry, key: str, default: Any = None) -> Any:
    """Return a config setting where options always override data."""
    if key in entry.options and entry.options[key] is not None:
        return entry.options[key]
    if key in entry.data and entry.data[key] is not None:
        return entry.data[key]
    return default


def resolve_coordinates(hass: HomeAssistant, entry: ConfigEntry) -> tuple[float, float]:
    """Resolve ``(latitude, longitude)`` from the configured zone or HA home config."""
    zone_entity = str(get_entry_option(entry, CONF_ZONE, DEFAULT_ZONE) or DEFAULT_ZONE)
    zone_state = hass.states.get(zone_entity)
    if zone_state is not None:
        raw_lat = zone_state.attributes.get("latitude")
        raw_lon = zone_state.attributes.get("longitude")
        if raw_lat is not None and raw_lon is not None:
            try:
                return (float(raw_lat), float(raw_lon))
            except (TypeError, ValueError):
                _LOGGER.debug(
                    "Invalid coordinates on %s; falling back to HA home coordinates",
                    zone_entity,
                )
    return (float(hass.config.latitude), float(hass.config.longitude))


def _float_option(entry: ConfigEntry, key: str, default: float) -> float:
    """Parse a positive float setting from options or data."""
    raw = get_entry_option(entry, key, default)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


class EmergencyCoordinator(DataUpdateCoordinator[EmergencyData]):
    """Fast-cadence coordinator for telemetry, bushfires, and road disruptions."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: BrisbaneClient,
    ) -> None:
        """Initialise the emergency telemetry coordinator."""
        interval_min = _float_option(
            entry,
            CONF_EMERGENCY_INTERVAL_MIN,
            DEFAULT_EMERGENCY_INTERVAL.total_seconds() / 60.0,
        )
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_emergency",
            update_interval=timedelta(minutes=interval_min),
        )
        self.client = client

    @property
    def radius_km(self) -> float:
        """Return configured local proximity radius in kilometres."""
        return _float_option(self.config_entry, CONF_RADIUS_KM, DEFAULT_RADIUS_KM)

    @property
    def bushfire_radius_km(self) -> float:
        """Return configured bushfire warning radius in kilometres."""
        return _float_option(
            self.config_entry, CONF_BUSHFIRE_RADIUS_KM, DEFAULT_BUSHFIRE_RADIUS_KM
        )

    async def _fetch_planned_occupancies(
        self, lat: float, lon: float
    ) -> list[PlannedRoadOccupancy]:
        """Resolve ward/suburb (cached) and fetch active planned road occupancies."""
        ward, suburb = await self.client.fetch_ward_and_suburb(lat, lon)
        return await self.client.fetch_planned_road_occupancies(
            suburb=suburb,
            ward=ward,
            on_date=dt_util.now().date(),
        )

    async def _async_update_data(self) -> EmergencyData:
        """Fetch live emergency telemetry with partial-failure resilience."""
        lat, lon = resolve_coordinates(self.hass, self.config_entry)
        prev = self.data or EmergencyData()

        results = await asyncio.gather(
            self.client.fetch_nearest_rain_gauge(lat, lon),
            self.client.fetch_nearest_stream_gauge(lat, lon),
            self.client.fetch_bushfire_warnings(lat, lon, self.bushfire_radius_km),
            self.client.fetch_road_incidents(lat, lon, self.radius_km),
            self._fetch_planned_occupancies(lat, lon),
            return_exceptions=True,
        )

        labels = (
            "rain_gauge",
            "stream_gauge",
            "bushfire_warnings",
            "road_incidents",
            "planned_road_occupancies",
        )
        failures = 0
        for label, res in zip(labels, results, strict=True):
            if isinstance(res, BaseException):
                failures += 1
                _LOGGER.warning("Brisbane emergency source %s failed: %s", label, res)

        if failures == len(results):
            raise UpdateFailed("All Brisbane emergency data sources failed")

        rain_res, stream_res, fire_res, road_res, occ_res = results
        return EmergencyData(
            rain_gauge=(
                prev.rain_gauge if isinstance(rain_res, BaseException) else rain_res
            ),
            stream_gauge=(
                prev.stream_gauge
                if isinstance(stream_res, BaseException)
                else stream_res
            ),
            bushfire_warnings=(
                prev.bushfire_warnings
                if isinstance(fire_res, BaseException)
                else tuple(fire_res)
            ),
            road_incidents=(
                prev.road_incidents
                if isinstance(road_res, BaseException)
                else tuple(road_res)
            ),
            planned_road_occupancies=(
                prev.planned_road_occupancies
                if isinstance(occ_res, BaseException)
                else tuple(occ_res)
            ),
        )


class CoastAndWaterCoordinator(DataUpdateCoordinator[CoastAndWaterData]):
    """Medium-cadence coordinator for tides, waves, water quality, and dams."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: BrisbaneClient,
    ) -> None:
        """Initialise the coastal and water coordinator."""
        interval_min = _float_option(
            entry,
            CONF_COAST_INTERVAL_MIN,
            DEFAULT_COAST_INTERVAL.total_seconds() / 60.0,
        )
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_coast",
            update_interval=timedelta(minutes=interval_min),
        )
        self.client = client
        self._last_dams_fetch: datetime | None = None

    def _should_refresh_dams(self, prev: CoastAndWaterData) -> bool:
        """Return True if Seqwater dam levels are due for a refresh (every 6 h)."""
        if self._last_dams_fetch is None or not prev.dams:
            return True
        return (datetime.now(tz=UTC) - self._last_dams_fetch) >= (
            DEFAULT_DAM_REFRESH_INTERVAL
        )

    async def _async_update_data(self) -> CoastAndWaterData:
        """Fetch coastal feeds, enterococci results, and throttled Seqwater dams."""
        lat, lon = resolve_coordinates(self.hass, self.config_entry)
        prev = self.data or CoastAndWaterData()
        refresh_dams = self._should_refresh_dams(prev)

        coros: list[Any] = [
            self.client.fetch_storm_tide(lat, lon),
            self.client.fetch_wave_buoy(lat, lon),
            self.client.fetch_water_quality(lat, lon),
        ]
        labels = ["storm_tide", "wave_buoy", "water_quality"]
        if refresh_dams:
            coros.append(self.client.fetch_dam_levels())
            labels.append("dams")

        results = await asyncio.gather(*coros, return_exceptions=True)
        failures = 0
        for label, res in zip(labels, results, strict=True):
            if isinstance(res, BaseException):
                failures += 1
                _LOGGER.warning("Brisbane coast source %s failed: %s", label, res)

        if failures == len(results):
            raise UpdateFailed("All Brisbane coastal and water sources failed")

        tide_res, wave_res, wq_res = results[0], results[1], results[2]
        dams = prev.dams
        if refresh_dams:
            dam_res = results[3]
            if not isinstance(dam_res, BaseException):
                dams = dam_res
                self._last_dams_fetch = datetime.now(tz=UTC)

        return CoastAndWaterData(
            storm_tide=(
                prev.storm_tide if isinstance(tide_res, BaseException) else tide_res
            ),
            wave_buoy=(
                prev.wave_buoy if isinstance(wave_res, BaseException) else wave_res
            ),
            water_quality=(
                prev.water_quality if isinstance(wq_res, BaseException) else wq_res
            ),
            dams=dams,
        )


class CommunityCoordinator(DataUpdateCoordinator[CommunityData]):
    """Slow-cadence coordinator for waste, events, amenities, profile, and holidays."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: BrisbaneClient,
    ) -> None:
        """Initialise the community coordinator."""
        default_hours = DEFAULT_COMMUNITY_INTERVAL.total_seconds() / 3600.0
        if CONF_COMMUNITY_INTERVAL_HOURS in entry.options or (
            CONF_COMMUNITY_INTERVAL_HOURS in entry.data
        ):
            interval_hours = _float_option(
                entry, CONF_COMMUNITY_INTERVAL_HOURS, default_hours
            )
        else:
            interval_hours = _float_option(entry, CONF_SCAN_INTERVAL, default_hours)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_community",
            update_interval=timedelta(hours=interval_hours),
        )
        self.client = client

    @property
    def address(self) -> str | None:
        """Return configured waste property ID or address override, if any."""
        raw = get_entry_option(self.config_entry, CONF_ADDRESS)
        text = str(raw).strip() if raw else ""
        return text or None

    async def _fetch_waste(self) -> Any:
        """Fetch configured property waste schedule, or return None if unset."""
        if not self.address:
            return None
        return await self.client.fetch_waste_property(self.address)

    async def _async_update_data(self) -> CommunityData:
        """Fetch waste, profile, events, local amenities, and QLD holidays."""
        lat, lon = resolve_coordinates(self.hass, self.config_entry)
        prev = self.data or CommunityData()

        batch_a, batch_b = await asyncio.gather(
            asyncio.gather(
                self._fetch_waste(),
                self.client.fetch_property_profile(lat, lon),
                self.client.fetch_upcoming_events(),
                self.client.fetch_nearest_waste_facility(lat, lon),
                self.client.fetch_nearest_library(lat, lon),
                return_exceptions=True,
            ),
            asyncio.gather(
                self.client.fetch_nearest_swimming_pool(lat, lon),
                self.client.fetch_nearest_dog_park(lat, lon),
                self.client.fetch_nearest_ferry_terminal(lat, lon),
                self.client.fetch_public_holidays(),
                self.client.fetch_school_holidays(),
                return_exceptions=True,
            ),
        )

        waste_res, prof_res, ev_res, wf_res, lib_res = batch_a
        pool_res, dog_res, ferry_res, pub_res, sch_res = batch_b

        all_results: tuple[tuple[str, Any], ...] = (
            ("waste", waste_res),
            ("property_profile", prof_res),
            ("events", ev_res),
            ("nearest_waste_facility", wf_res),
            ("nearest_library", lib_res),
            ("nearest_swimming_pool", pool_res),
            ("nearest_dog_park", dog_res),
            ("nearest_ferry_terminal", ferry_res),
            ("public_holidays", pub_res),
            ("school_holidays", sch_res),
        )
        failures = 0
        for label, res in all_results:
            if isinstance(res, BaseException):
                failures += 1
                _LOGGER.warning("Brisbane community source %s failed: %s", label, res)

        if failures == len(all_results):
            raise UpdateFailed("All Brisbane community data sources failed")

        return CommunityData(
            waste=prev.waste if isinstance(waste_res, BaseException) else waste_res,
            property_profile=(
                prev.property_profile
                if isinstance(prof_res, BaseException)
                else prof_res
            ),
            events=(
                prev.events if isinstance(ev_res, BaseException) else tuple(ev_res)
            ),
            nearest_waste_facility=(
                prev.nearest_waste_facility
                if isinstance(wf_res, BaseException)
                else wf_res
            ),
            nearest_library=(
                prev.nearest_library if isinstance(lib_res, BaseException) else lib_res
            ),
            nearest_swimming_pool=(
                prev.nearest_swimming_pool
                if isinstance(pool_res, BaseException)
                else pool_res
            ),
            nearest_dog_park=(
                prev.nearest_dog_park if isinstance(dog_res, BaseException) else dog_res
            ),
            nearest_ferry_terminal=(
                prev.nearest_ferry_terminal
                if isinstance(ferry_res, BaseException)
                else ferry_res
            ),
            public_holidays=(
                prev.public_holidays
                if isinstance(pub_res, BaseException)
                else tuple(pub_res)
            ),
            school_holidays=(
                prev.school_holidays
                if isinstance(sch_res, BaseException)
                else tuple(sch_res)
            ),
        )
