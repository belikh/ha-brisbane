"""Async API client for Brisbane City Council and QLD Open Data feeds.

All endpoints are public and token-free:
- Brisbane City Council Huwise Explore v2.1 API (CC BY 4.0)
- Queensland Fire Department (QFD) live bushfire warnings GeoJSON
- QLDTraffic public ArcGIS FeatureServer mirror (no API key required)
- QLD DESI coastal storm-tide and wave-buoy 7-day CSV feeds (CC BY 4.0)
- Seqwater dam levels page
- Nager.Date Australian public holidays JSON (filtered to AU-QLD)
- Queensland Department of Education school holidays ICS
"""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import re
from datetime import UTC, date, datetime, timedelta
from html.parser import HTMLParser
from typing import Any

from aiohttp import ClientError, ClientResponseError, ClientSession, ClientTimeout

from .const import (
    ENTEROCOCCI_HIGH_MAX,
    ENTEROCOCCI_LOW_MAX,
    ENTEROCOCCI_MODERATE_MAX,
    EVENT_CALENDAR_LOOKAHEAD_DAYS,
    HTTP_MAX_RETRIES,
    HTTP_RETRY_BASE_DELAY,
    HTTP_TIMEOUT_SECONDS,
    MAX_CONCURRENT_REQUESTS,
    QLD_COUNTY_CODE,
    QLD_TRAFFIC_LAYERS,
    RETRYABLE_STATUS_CODES,
    SEQWATER_TARGET_DAMS,
    STORM_TIDE_SENTINEL,
    STORM_TIDE_SITES,
    URL_BIN_CALENDAR,
    URL_DOG_PARKS,
    URL_ENTEROCOCCI,
    URL_EVENTS,
    URL_FERRY_TERMINALS,
    URL_LARGE_ITEM_SCHEDULE,
    URL_LIBRARIES,
    URL_NAGER_HOLIDAYS,
    URL_QFD_BUSHFIRE,
    URL_QLD_SCHOOL_HOLIDAYS_ICS,
    URL_QLD_TRAFFIC_BASE,
    URL_ROAD_OCCUPANCIES,
    URL_SEQWATER_DAMS,
    URL_STORM_TIDES_CSV,
    URL_SUBURBS,
    URL_SWIMMING_POOLS,
    URL_TELEMETRY_METADATA,
    URL_TELEMETRY_OBS,
    URL_WARDS,
    URL_WASTE_FACILITIES,
    URL_WAVE_BUOYS_CSV,
    WAVE_BUOY_SENTINEL,
    WAVE_BUOY_SITES,
)
from .models import (
    BushfireWarning,
    CouncilEvent,
    DamLevel,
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
from .proximity import (
    bbox_envelope_str,
    feature_centroid,
    haversine_km,
    nearest_record,
    record_coordinates,
)

_LOGGER = logging.getLogger(__name__)

_ROAD_OCCUPANCY_SELECT = (
    "certificate,road_primary,`1st_cross_street`,`2nd_cross_street`,suburb,ward,"
    "closure_type,direction,job_description,period,start_date,end_date,"
    "start_time,finish_time"
)

_QLD_TRAFFIC_OUT_FIELDS = (
    "id,event_type,event_subtype,event_due_to,impact_impact_type,impact_delay,"
    "description,advice,road_summary_road_name,road_summary_locality,status,"
    "last_updated,source_provided_by"
)

_BIN_CALENDAR_SELECT = (
    "property_id,unit_number,house_number,house_number_suffix,street_name,suburb,"
    "collection_day,next_red_bin,next_yellow_bin,next_green_bin,"
    "items_out_on_footpath,date_of_collection"
)


class BrisbaneApiError(Exception):
    """Raised when an upstream Brisbane City Council or QLD data request fails."""


_STREET_SUFFIX_MAP: dict[str, str] = {
    "AVENUE": "AVE",
    "BOULEVARD": "BLVD",
    "CIRCUIT": "CCT",
    "CLOSE": "CL",
    "COURT": "CT",
    "CRESCENT": "CRES",
    "DRIVE": "DR",
    "ESPLANADE": "ESP",
    "GROVE": "GR",
    "HIGHWAY": "HWY",
    "LANE": "LN",
    "PARADE": "PDE",
    "PLACE": "PL",
    "ROAD": "RD",
    "SQUARE": "SQ",
    "STREET": "ST",
    "TERRACE": "TCE",
}


def normalise_address(address: str) -> str:
    """Normalise spacing and casing for an address or property identifier."""
    return " ".join(address.upper().replace(",", " ").strip().split())


def abbreviate_street_suffixes(address: str) -> str:
    """Convert common full street-type words to BCC abbreviated suffixes."""
    tokens = normalise_address(address).split()
    converted = [_STREET_SUFFIX_MAP.get(tok, tok) for tok in tokens]
    return " ".join(converted)


def escape_huwise_value(value: str) -> str:
    """Escape double quotes and backslashes for Huwise Explore v2.1 WHERE literals."""
    return value.replace("\\", "\\\\").replace('"', '""').strip()


def escape_arcgis_sql(value: str) -> str:
    """Escape single quotes for ArcGIS SQL WHERE clauses."""
    return value.replace("'", "''")


def _clean_str(value: Any) -> str | None:
    """Return a stripped non-empty string, or None."""
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def _clean_float(value: Any, *, sentinel: float | None = None) -> float | None:
    """Parse a float, returning None on invalid values or sentinels."""
    if value is None or value == "":
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if sentinel is not None and parsed <= sentinel:
        return None
    return parsed


def _clean_int(value: Any) -> int | None:
    """Parse an integer, returning None on invalid values."""
    if value is None or value == "":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _parse_iso_date(value: Any) -> date | None:
    """Parse an ISO YYYY-MM-DD date (or prefix) into a :class:`date`."""
    text = _clean_str(value)
    if not text or len(text) < 10:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _parse_timestamp(value: Any) -> datetime | None:
    """Parse an ArcGIS epoch-ms timestamp or ISO datetime string to UTC datetime."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        raw = float(value)
        seconds = raw / 1000.0 if abs(raw) > 1e11 else raw
        try:
            return datetime.fromtimestamp(seconds, tz=UTC)
        except (OSError, OverflowError, ValueError):
            return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
        except ValueError:
            return None
    return None


def _format_timestamp(value: Any) -> str | None:
    """Format an epoch-ms or ISO timestamp into an ISO-8601 string."""
    dt = _parse_timestamp(value)
    if dt is not None:
        return dt.isoformat()
    return _clean_str(value)


def _format_waste_address(record: dict[str, Any]) -> str:
    """Build a display address from a ``bin-collection-calendar`` record."""
    unit = _clean_str(record.get("unit_number"))
    house = _clean_str(record.get("house_number")) or ""
    suffix = _clean_str(record.get("house_number_suffix")) or ""
    street = _clean_str(record.get("street_name")) or ""
    suburb = _clean_str(record.get("suburb")) or ""
    number = f"{house}{suffix}"
    if unit and number:
        number = f"{unit}/{number}"
    parts = [part for part in (number, street, suburb) if part]
    return " ".join(parts)


def parse_waste_property(record: dict[str, Any]) -> WasteProperty:
    """Parse one ``bin-collection-calendar`` record into a :class:`WasteProperty`."""
    return WasteProperty(
        property_id=_clean_str(record.get("property_id")) or "",
        address=_format_waste_address(record),
        collection_day=_clean_str(record.get("collection_day")),
        next_red_bin=_parse_iso_date(record.get("next_red_bin")),
        next_yellow_bin=_parse_iso_date(record.get("next_yellow_bin")),
        next_green_bin=_parse_iso_date(record.get("next_green_bin")),
        large_item_put_out=_parse_iso_date(record.get("items_out_on_footpath")),
        large_item_collection=_parse_iso_date(record.get("date_of_collection")),
        suburb=_clean_str(record.get("suburb")),
        street_name=_clean_str(record.get("street_name")),
        house_number=_clean_str(record.get("house_number")),
        house_number_suffix=_clean_str(record.get("house_number_suffix")),
        unit_number=_clean_str(record.get("unit_number")),
    )


def parse_large_item_schedule(record: dict[str, Any]) -> LargeItemSchedule | None:
    """Parse one ``kerbside-large-item-collection-schedule`` record."""
    suburb = _clean_str(record.get("suburb"))
    if not suburb:
        return None
    return LargeItemSchedule(
        suburb=suburb,
        week=_clean_int(record.get("week")),
        items_out_on_footpath=_parse_iso_date(record.get("items_out_on_footpath")),
        date_of_collection=_parse_iso_date(record.get("date_of_collection")),
    )


def classify_enterococci_risk(
    raw_value: str | None, value: float | None
) -> tuple[float | None, str]:
    """Return ``(numeric_value, health_risk_label)`` from BCC enterococci metadata."""
    cleaned = (raw_value or "").strip().upper()
    if not cleaned or cleaned == "NT":
        return (None, "Not tested")
    parsed = value
    if parsed is None:
        match = re.match(r"^[<>]?\s*(\d+(?:\.\d+)?)$", cleaned)
        if match:
            parsed = float(match.group(1))
    if parsed is None:
        return (None, "Unknown")
    if parsed <= ENTEROCOCCI_LOW_MAX:
        return (parsed, "Low")
    if parsed <= ENTEROCOCCI_MODERATE_MAX:
        return (parsed, "Moderate")
    if parsed <= ENTEROCOCCI_HIGH_MAX:
        return (parsed, "High")
    return (parsed, "Very high")


def parse_enterococci_nearest(
    records: list[dict[str, Any]],
    lat: float,
    lon: float,
) -> WaterQualityReading | None:
    """Return the latest enterococci reading for the closest monitored site."""
    latest_by_site: dict[str, tuple[dict[str, Any], date | None, float, float]] = {}
    for record in records:
        site_no = _clean_str(record.get("site_no")) or _clean_str(
            record.get("site_name")
        )
        if not site_no:
            continue
        coords = record_coordinates(record)
        if coords is None:
            continue
        sample_date = _parse_iso_date(record.get("date"))
        existing = latest_by_site.get(site_no)
        if existing is not None:
            prev_date = existing[1]
            if prev_date is not None and (
                sample_date is None or sample_date <= prev_date
            ):
                continue
        latest_by_site[site_no] = (record, sample_date, coords[0], coords[1])

    if not latest_by_site:
        return None

    best_entry = min(
        latest_by_site.values(),
        key=lambda item: haversine_km(lat, lon, item[2], item[3]),
    )
    record, sample_date, site_lat, site_lon = best_entry
    raw_value = _clean_str(record.get("value"))
    numeric, risk = classify_enterococci_risk(raw_value, _clean_float(raw_value))
    return WaterQualityReading(
        site_no=_clean_str(record.get("site_no")) or "",
        site_name=_clean_str(record.get("site_name")) or "Unknown site",
        location_description=_clean_str(record.get("location_description")),
        sample_date=sample_date,
        value=numeric,
        raw_value=raw_value,
        health_risk=risk,
        latitude=site_lat,
        longitude=site_lon,
        distance_km=round(haversine_km(lat, lon, site_lat, site_lon), 2),
    )


def parse_stream_gauge_observation(
    metadata: dict[str, Any],
    observation: dict[str, Any] | None,
    lat: float,
    lon: float,
) -> StreamHeightGauge | None:
    """Combine telemetry metadata and latest stream-height observation."""
    coords = record_coordinates(metadata)
    sensor_id = _clean_str(metadata.get("sensor_id"))
    if coords is None or not sensor_id:
        return None
    obs = observation or {}
    water_level = _clean_float(obs.get("value"))
    minor = _clean_float(obs.get("minor"))
    moderate = _clean_float(obs.get("moderate"))
    major = _clean_float(obs.get("major"))
    major_top = _clean_float(obs.get("major_top"))
    flood_status = _clean_str(obs.get("flood_status"))

    margin: float | None = None
    if water_level is not None and minor is not None:
        margin = round(minor - water_level, 2)

    status_lower = (flood_status or "").lower()
    level_alert = water_level is not None and minor is not None and water_level >= minor
    status_alert = (
        bool(status_lower)
        and "below minor" not in status_lower
        and any(
            word in status_lower for word in ("minor", "moderate", "major", "flood")
        )
    )
    is_alert = level_alert or status_alert

    return StreamHeightGauge(
        sensor_id=sensor_id,
        location_id=_clean_str(metadata.get("location_id")),
        site_name=_clean_str(metadata.get("location_name")) or sensor_id,
        latitude=coords[0],
        longitude=coords[1],
        distance_km=round(haversine_km(lat, lon, coords[0], coords[1]), 2),
        water_level=water_level,
        minor_flood_level=minor,
        moderate_flood_level=moderate,
        major_flood_level=major,
        major_top_level=major_top,
        flood_status=flood_status,
        is_flood_alert=is_alert,
        flood_margin=margin,
        pdf_link=_clean_str(obs.get("pdf_link")),
        last_reading_time=_parse_timestamp(
            obs.get("measured_text") or obs.get("measured")
        ),
    )


def parse_planned_road_occupancies(
    records: list[dict[str, Any]],
) -> list[PlannedRoadOccupancy]:
    """Parse BCC planned temporary road occupancies without contact PII."""
    items: list[PlannedRoadOccupancy] = []
    for record in records:
        road = _clean_str(record.get("road_primary"))
        if not road:
            continue
        certificate = (
            _clean_str(record.get("certificate"))
            or f"{road}_{record.get('start_date') or ''}"
        )
        items.append(
            PlannedRoadOccupancy(
                certificate=certificate,
                road_primary=road,
                first_cross_street=_clean_str(record.get("1st_cross_street")),
                second_cross_street=_clean_str(record.get("2nd_cross_street")),
                suburb=_clean_str(record.get("suburb")),
                ward=_clean_str(record.get("ward")),
                closure_type=_clean_str(record.get("closure_type")),
                direction=_clean_str(record.get("direction")),
                job_description=_clean_str(record.get("job_description")),
                period=_clean_str(record.get("period")),
                start_date=_parse_iso_date(record.get("start_date")),
                end_date=_parse_iso_date(record.get("end_date")),
                start_time=_clean_str(record.get("start_time")),
                finish_time=_clean_str(record.get("finish_time")),
            )
        )
    items.sort(key=lambda item: (item.start_date or date.max, item.road_primary))
    return items


def parse_council_events(records: list[dict[str, Any]]) -> list[CouncilEvent]:
    """Parse Brisbane City Council events into typed :class:`CouncilEvent` objects."""
    events: list[CouncilEvent] = []
    for record in records:
        subject = _clean_str(record.get("subject"))
        start = _parse_timestamp(record.get("start_datetime"))
        if not subject or start is None:
            continue
        events.append(
            CouncilEvent(
                subject=subject,
                start_datetime=start,
                end_datetime=_parse_timestamp(record.get("end_datetime")),
                location=_clean_str(record.get("location")),
                web_link=_clean_str(record.get("web_link")),
                description=_clean_str(record.get("description")),
            )
        )
    events.sort(key=lambda ev: (ev.start_datetime, ev.subject))
    return events


def parse_bushfire_geojson(
    payload: dict[str, Any],
    lat: float,
    lon: float,
    radius_km: float,
) -> list[BushfireWarning]:
    """Parse QFD bushfire GeoJSON FeatureCollection and filter by *radius_km*."""
    warnings: list[BushfireWarning] = []
    for feature in payload.get("features") or []:
        props = feature.get("properties") or {}
        centroid = feature_centroid(feature.get("geometry"))
        if centroid is None:
            continue
        feat_lat, feat_lon = centroid
        distance = haversine_km(lat, lon, feat_lat, feat_lon)
        if distance > radius_km:
            continue
        unique_id = (
            _clean_str(props.get("UniqueID"))
            or _clean_str(props.get("id"))
            or f"qfd_{round(feat_lat, 4)}_{round(feat_lon, 4)}"
        )
        warnings.append(
            BushfireWarning(
                unique_id=unique_id,
                title=_clean_str(props.get("WarningTitle")) or "Bushfire Warning",
                level=_clean_str(props.get("WarningLevel")) or "Advice",
                call_to_action=_clean_str(props.get("CallToAction")),
                text=_clean_str(props.get("WarningText")),
                latitude=feat_lat,
                longitude=feat_lon,
                distance_km=round(distance, 2),
            )
        )
    warnings.sort(key=lambda item: item.distance_km)
    return warnings


def parse_qld_traffic_features(
    features: list[dict[str, Any]],
    lat: float,
    lon: float,
    radius_km: float,
) -> list[RoadIncident]:
    """Parse QLDTraffic ArcGIS features and filter by *radius_km*."""
    incidents: list[RoadIncident] = []
    seen_ids: set[str] = set()
    for feature in features:
        centroid = feature_centroid(feature.get("geometry"))
        if centroid is None:
            continue
        feat_lat, feat_lon = centroid
        distance = haversine_km(lat, lon, feat_lat, feat_lon)
        if distance > radius_km:
            continue
        attrs = feature.get("attributes") or {}
        raw_id = (
            _clean_str(attrs.get("id")) or f"{round(feat_lat, 4)}_{round(feat_lon, 4)}"
        )
        if raw_id in seen_ids:
            continue
        seen_ids.add(raw_id)
        road = _clean_str(attrs.get("road_summary_road_name"))
        event_type = _clean_str(attrs.get("event_type"))
        title = road or event_type or "Road Incident"
        incidents.append(
            RoadIncident(
                incident_id=raw_id,
                source="qldtraffic",
                title=title,
                road=road,
                suburb=_clean_str(attrs.get("road_summary_locality")),
                status=_clean_str(attrs.get("status")),
                reason=_clean_str(attrs.get("event_due_to"))
                or _clean_str(attrs.get("event_subtype")),
                event_type=event_type,
                impact_type=_clean_str(attrs.get("impact_impact_type")),
                delay=_clean_str(attrs.get("impact_delay")),
                description=_clean_str(attrs.get("description")),
                advice=_clean_str(attrs.get("advice")),
                latitude=feat_lat,
                longitude=feat_lon,
                distance_km=round(distance, 2),
                last_updated=_format_timestamp(attrs.get("last_updated")),
            )
        )
    incidents.sort(key=lambda item: item.distance_km)
    return incidents


def _csv_dict_reader(csv_text: str) -> csv.DictReader[str]:
    """Build a DictReader skipping DESI preamble lines before the header."""
    lines = csv_text.splitlines()
    start_idx = 0
    for idx, line in enumerate(lines):
        if line.lstrip().lower().startswith("site,"):
            start_idx = idx
            break
    return csv.DictReader(io.StringIO("\n".join(lines[start_idx:])))


def parse_storm_tides_csv(
    csv_text: str,
    lat: float,
    lon: float,
) -> StormTideReading | None:
    """Parse QLD DESI storm-tide CSV and return the nearest Brisbane reading."""
    reader = _csv_dict_reader(csv_text)
    latest_by_site: dict[str, StormTideReading] = {}
    cutoff = STORM_TIDE_SENTINEL + 0.5
    for raw_row in reader:
        row = {
            (k or "").strip(): (v or "").strip()
            for k, v in raw_row.items()
            if k is not None
        }
        site = row.get("Site", "")
        if site.lower() not in STORM_TIDE_SITES:
            continue
        water_level = _clean_float(row.get("Water Level"), sentinel=cutoff)
        prediction = _clean_float(row.get("Prediction"), sentinel=cutoff)
        residual = _clean_float(row.get("Residual"), sentinel=cutoff)
        site_lat = _clean_float(row.get("Latitude"))
        site_lon = _clean_float(row.get("Longitude"))
        if site_lat is None or site_lon is None:
            continue
        if water_level is None and prediction is None:
            continue
        key = site.lower()
        existing = latest_by_site.get(key)
        if (
            water_level is None
            and existing is not None
            and existing.water_level is not None
        ):
            continue
        latest_by_site[key] = StormTideReading(
            site=site,
            datetime_str=row.get("DateTime", ""),
            water_level=water_level,
            prediction=prediction,
            residual=residual,
            latitude=site_lat,
            longitude=site_lon,
            distance_km=round(haversine_km(lat, lon, site_lat, site_lon), 2),
        )
    if not latest_by_site:
        return None
    return min(latest_by_site.values(), key=lambda reading: reading.distance_km)


def parse_wave_buoys_csv(
    csv_text: str,
    lat: float,
    lon: float,
) -> WaveBuoyReading | None:
    """Parse QLD DESI wave-buoy CSV and return the nearest Brisbane reading."""
    reader = _csv_dict_reader(csv_text)
    latest_by_site: dict[str, WaveBuoyReading] = {}
    cutoff = WAVE_BUOY_SENTINEL + 0.5
    for raw_row in reader:
        row = {
            (k or "").strip(): (v or "").strip()
            for k, v in raw_row.items()
            if k is not None
        }
        site = row.get("Site", "")
        if site.lower() not in WAVE_BUOY_SITES:
            continue
        hs = _clean_float(row.get("Hs"), sentinel=cutoff)
        hmax = _clean_float(row.get("Hmax"), sentinel=cutoff)
        tp = _clean_float(row.get("Tp"), sentinel=cutoff)
        tz = _clean_float(row.get("Tz"), sentinel=cutoff)
        sst = _clean_float(row.get("SST"), sentinel=cutoff)
        direction = _clean_float(row.get("Direction"), sentinel=cutoff)
        site_lat = _clean_float(row.get("Latitude"))
        site_lon = _clean_float(row.get("Longitude"))
        if site_lat is None or site_lon is None:
            continue
        if hs is None and hmax is None and sst is None:
            continue
        latest_by_site[site.lower()] = WaveBuoyReading(
            site=site,
            datetime_str=row.get("DateTime", ""),
            hs=hs,
            hmax=hmax,
            tp=tp,
            tz=tz,
            sst=sst,
            direction=direction,
            latitude=site_lat,
            longitude=site_lon,
            distance_km=round(haversine_km(lat, lon, site_lat, site_lon), 2),
        )
    if not latest_by_site:
        return None
    return min(latest_by_site.values(), key=lambda reading: reading.distance_km)


class _SeqwaterHTMLParser(HTMLParser):
    """Stdlib HTML parser for Seqwater dam-levels rows."""

    def __init__(self) -> None:
        super().__init__()
        self._in_name = False
        self._in_pct = False
        self._buf: list[str] = []
        self._current_name: str | None = None
        self._current_pct: float | None = None
        self._current_source_id: str | None = None
        self.rows: list[tuple[str, float, str | None]] = []

    def _flush(self) -> None:
        if self._current_name is not None and self._current_pct is not None:
            self.rows.append(
                (self._current_name, self._current_pct, self._current_source_id)
            )
            self._current_name = None
            self._current_pct = None
            self._current_source_id = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        cls = attr_map.get("class") or ""
        href = attr_map.get("href") or ""
        if tag == "li":
            self._flush()
            self._current_name = None
            self._current_pct = None
            self._current_source_id = None
        if "dam-levels#source=" in href:
            match = re.search(r"source=(\d+)", href)
            if match:
                self._current_source_id = match.group(1)
        if "dam-levels-list__name" in cls:
            if self._current_name is not None and self._current_pct is not None:
                self._flush()
            self._in_name = True
            self._buf = []
        elif "dam-levels-list__current-percentage" in cls:
            if self._current_name is not None and self._current_pct is not None:
                self._flush()
            self._in_pct = True
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self._in_name or self._in_pct:
            self._buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "li":
            self._flush()
        elif self._in_name and tag == "div":
            text = " ".join("".join(self._buf).split())
            if text:
                self._current_name = text
            self._in_name = False
            self._buf = []
        elif self._in_pct and tag == "div":
            text = "".join(self._buf).strip()
            match = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
            if match:
                self._current_pct = float(match.group(1))
            self._in_pct = False
            self._buf = []

    def close(self) -> None:
        """Flush any trailing dam row at end of document."""
        self._flush()
        super().close()


def parse_seqwater_dams_html(html_text: str) -> dict[str, DamLevel]:
    """Parse Seqwater dam-levels HTML for Brisbane catchment and supply dams."""
    parser = _SeqwaterHTMLParser()
    parser.feed(html_text)
    parser.close()
    dams: dict[str, DamLevel] = {}
    for dam_name, pct, source_id in parser.rows:
        lowered = dam_name.lower()
        for key, target in SEQWATER_TARGET_DAMS.items():
            if target.lower() in lowered and key not in dams:
                dams[key] = DamLevel(
                    key=key,
                    name=dam_name,
                    percentage=pct,
                    source_id=source_id,
                )
    return dams


def parse_nager_holidays(payload: list[dict[str, Any]]) -> list[HolidayEvent]:
    """Parse Nager.Date Australian public holidays filtered to Queensland."""
    events: list[HolidayEvent] = []
    for item in payload:
        is_global = bool(item.get("global"))
        counties = item.get("counties") or []
        if not is_global and QLD_COUNTY_CODE not in counties:
            continue
        start = _parse_iso_date(item.get("date"))
        if start is None:
            continue
        name = (
            _clean_str(item.get("localName"))
            or _clean_str(item.get("name"))
            or "Public Holiday"
        )
        events.append(
            HolidayEvent(
                name=name,
                start_date=start,
                end_date=start + timedelta(days=1),
                kind="public",
                description="Queensland public holiday",
            )
        )
    events.sort(key=lambda ev: (ev.start_date, ev.name))
    return events


def _parse_ics_date(raw: str) -> date | None:
    """Parse an ICS DATE or DATE-TIME value (for example ``20260403``)."""
    digits = raw.strip().split("T", 1)[0].replace("-", "")
    if len(digits) < 8 or not digits[:8].isdigit():
        return None
    try:
        return date(int(digits[0:4]), int(digits[4:6]), int(digits[6:8]))
    except ValueError:
        return None


def parse_school_holidays_ics(ics_text: str) -> list[HolidayEvent]:
    """Parse QLD Department of Education school holidays ICS into events."""
    unfolded = re.sub(r"\r?\n[ \t]", "", ics_text)
    events: list[HolidayEvent] = []
    in_event = False
    summary = ""
    description = ""
    dtstart: date | None = None
    dtend: date | None = None

    for raw_line in unfolded.splitlines():
        line = raw_line.strip()
        if line == "BEGIN:VEVENT":
            in_event = True
            summary = ""
            description = ""
            dtstart = None
            dtend = None
            continue
        if line == "END:VEVENT":
            if (
                in_event
                and summary
                and "school holiday" in summary.lower()
                and dtstart is not None
            ):
                end = (
                    dtend
                    if dtend is not None and dtend > dtstart
                    else dtstart + timedelta(days=1)
                )
                events.append(
                    HolidayEvent(
                        name=summary,
                        start_date=dtstart,
                        end_date=end,
                        kind="school",
                        description=description,
                    )
                )
            in_event = False
            continue
        if not in_event or ":" not in line:
            continue
        prop, value = line.split(":", 1)
        prop_name = prop.split(";", 1)[0].upper()
        if prop_name == "SUMMARY":
            summary = value.replace("\\,", ",").replace("\\n", " ").strip()
        elif prop_name == "DESCRIPTION":
            description = value.replace("\\,", ",").replace("\\n", " ").strip()
        elif prop_name == "DTSTART":
            dtstart = _parse_ics_date(value)
        elif prop_name == "DTEND":
            dtend = _parse_ics_date(value)

    events.sort(key=lambda ev: (ev.start_date, ev.name))
    return events


def parse_nearest_waste_facility(
    records: list[dict[str, Any]], lat: float, lon: float
) -> NearbyAmenity | None:
    """Select the nearest BCC Resource Recovery Centre."""
    match = nearest_record(records, lat, lon)
    if match is None:
        return None
    record, rec_lat, rec_lon, dist = match
    return NearbyAmenity(
        name=_clean_str(record.get("name")) or "Resource Recovery Centre",
        amenity_type="Resource Recovery Centre",
        suburb=None,
        address=_clean_str(record.get("address")),
        detail=_clean_str(record.get("opening_hours")),
        url=None,
        latitude=rec_lat,
        longitude=rec_lon,
        distance_km=round(dist, 2),
    )


def parse_nearest_library(
    records: list[dict[str, Any]], lat: float, lon: float
) -> NearbyAmenity | None:
    """Select the nearest Brisbane City Council library."""
    match = nearest_record(records, lat, lon)
    if match is None:
        return None
    record, rec_lat, rec_lon, dist = match
    return NearbyAmenity(
        name=_clean_str(record.get("venue")) or "Library",
        amenity_type="Library",
        suburb=None,
        address=_clean_str(record.get("address")),
        detail=_clean_str(record.get("open")),
        url=_clean_str(record.get("website")),
        latitude=rec_lat,
        longitude=rec_lon,
        distance_km=round(dist, 2),
    )


def parse_nearest_swimming_pool(
    records: list[dict[str, Any]], lat: float, lon: float
) -> NearbyAmenity | None:
    """Select the nearest Brisbane City Council swimming pool or aquatic centre."""
    match = nearest_record(records, lat, lon)
    if match is None:
        return None
    record, rec_lat, rec_lon, dist = match
    return NearbyAmenity(
        name=_clean_str(record.get("name")) or "Swimming Pool",
        amenity_type="Swimming pool",
        suburb=None,
        address=_clean_str(record.get("address")),
        detail=_clean_str(record.get("opening_hours")),
        url=None,
        latitude=rec_lat,
        longitude=rec_lon,
        distance_km=round(dist, 2),
    )


def parse_nearest_dog_park(
    records: list[dict[str, Any]], lat: float, lon: float
) -> NearbyAmenity | None:
    """Select the nearest Brisbane off-leash dog park."""
    match = nearest_record(records, lat, lon)
    if match is None:
        return None
    record, rec_lat, rec_lon, dist = match
    fencing = _clean_str(record.get("fencing"))
    small_dog = _clean_str(record.get("small_dog_enclosure"))
    lighting = _clean_str(record.get("lighting"))
    detail_parts = []
    if fencing:
        detail_parts.append(fencing.title())
    if small_dog and small_dog.upper() == "YES":
        detail_parts.append("Small dog enclosure")
    if lighting and lighting.upper() == "YES":
        detail_parts.append("Lit")
    return NearbyAmenity(
        name=_clean_str(record.get("park_name"))
        or _clean_str(record.get("item_description"))
        or "Dog Off-Leash Area",
        amenity_type="Off-leash dog park",
        suburb=_clean_str(record.get("suburb")),
        address=None,
        detail=", ".join(detail_parts) or None,
        url=None,
        latitude=rec_lat,
        longitude=rec_lon,
        distance_km=round(dist, 2),
    )


def parse_nearest_ferry_terminal(
    records: list[dict[str, Any]], lat: float, lon: float
) -> NearbyAmenity | None:
    """Select the nearest active Brisbane ferry terminal."""
    active = [
        record
        for record in records
        if (_clean_str(record.get("status")) or "ACTIVE").upper() == "ACTIVE"
    ]
    match = nearest_record(active or records, lat, lon)
    if match is None:
        return None
    record, rec_lat, rec_lon, dist = match
    service_type = _clean_str(record.get("service_type")) or "Ferry"
    accessibility = _clean_str(record.get("accessibility"))
    return NearbyAmenity(
        name=_clean_str(record.get("description")) or "Ferry Terminal",
        amenity_type=service_type,
        suburb=_clean_str(record.get("suburb")),
        address=_clean_str(record.get("streetname")),
        detail=accessibility,
        url=None,
        latitude=rec_lat,
        longitude=rec_lon,
        distance_km=round(dist, 2),
    )


def _huwise_point_where(lat: float, lon: float) -> str:
    """Build a Huwise Explore v2.1 point-in-polygon WHERE clause."""
    return f"intersects(geo_shape, geom'POINT({lon} {lat})')"


class BrisbaneClient:
    """Bounded async HTTP client for Brisbane City Council and QLD Open Data."""

    def __init__(self, session: ClientSession) -> None:
        """Initialise with a shared aiohttp session."""
        self._session = session
        self._timeout = ClientTimeout(total=HTTP_TIMEOUT_SECONDS)
        self._semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)
        self._boundary_cache: dict[
            tuple[float, float], tuple[str | None, str | None]
        ] = {}

    async def _request(
        self,
        url: str,
        *,
        params: dict[str, str] | None = None,
        expect_json: bool = True,
    ) -> Any:
        """Execute a bounded HTTP GET with retries on transient failures."""
        last_error: BaseException | None = None
        for attempt in range(HTTP_MAX_RETRIES + 1):
            try:
                async with (
                    self._semaphore,
                    self._session.get(
                        url, params=params, timeout=self._timeout
                    ) as response,
                ):
                    if (
                        response.status in RETRYABLE_STATUS_CODES
                        and attempt < HTTP_MAX_RETRIES
                    ):
                        await asyncio.sleep(HTTP_RETRY_BASE_DELAY * (2**attempt))
                        continue
                    response.raise_for_status()
                    if expect_json:
                        return await response.json(content_type=None)
                    return await response.text()
            except ClientResponseError as err:
                if err.status in RETRYABLE_STATUS_CODES and attempt < HTTP_MAX_RETRIES:
                    last_error = err
                    await asyncio.sleep(HTTP_RETRY_BASE_DELAY * (2**attempt))
                    continue
                raise BrisbaneApiError(f"Request failed for {url}: {err}") from err
            except (ClientError, TimeoutError, ValueError) as err:
                last_error = err
                if attempt < HTTP_MAX_RETRIES:
                    await asyncio.sleep(HTTP_RETRY_BASE_DELAY * (2**attempt))
                    continue
                raise BrisbaneApiError(f"Request failed for {url}: {err}") from err
        raise BrisbaneApiError(f"Request failed for {url}: {last_error}")

    async def _get_json(self, url: str, params: dict[str, str] | None = None) -> Any:
        """Perform a GET and decode JSON."""
        return await self._request(url, params=params, expect_json=True)

    async def _get_text(self, url: str, params: dict[str, str] | None = None) -> str:
        """Perform a GET and return decoded text."""
        return str(await self._request(url, params=params, expect_json=False))

    async def _huwise_records(
        self, url: str, params: dict[str, str]
    ) -> list[dict[str, Any]]:
        """Query a Huwise Explore v2.1 ``/records`` endpoint."""
        payload = await self._get_json(url, params=params)
        if not isinstance(payload, dict):
            raise BrisbaneApiError(f"Unexpected payload from {url}")
        results = payload.get("results")
        if not isinstance(results, list):
            return []
        return [item for item in results if isinstance(item, dict)]

    async def _arcgis_query(
        self, url: str, params: dict[str, str]
    ) -> list[dict[str, Any]]:
        """Query an ArcGIS FeatureServer ``/query`` endpoint."""
        full_params = {"f": "json", **params}
        payload = await self._get_json(url, params=full_params)
        if not isinstance(payload, dict):
            raise BrisbaneApiError(f"Unexpected ArcGIS payload from {url}")
        if "error" in payload:
            raise BrisbaneApiError(f"ArcGIS error from {url}: {payload['error']}")
        features = payload.get("features")
        if not isinstance(features, list):
            return []
        return [item for item in features if isinstance(item, dict)]

    # ------------------------------------------------------------------
    # Waste & kerbside large item collection
    # ------------------------------------------------------------------

    async def fetch_waste_property(self, query: str) -> WasteProperty | None:
        """Look up a property by ``property_id`` or street address string."""
        cleaned = normalise_address(query)
        if not cleaned:
            return None
        if cleaned.isdigit():
            candidates = [f'property_id="{escape_huwise_value(cleaned)}"']
        else:
            abbreviated = abbreviate_street_suffixes(cleaned)
            candidates = [f'search("{escape_huwise_value(abbreviated)}")']
            if abbreviated != cleaned:
                candidates.append(f'search("{escape_huwise_value(cleaned)}")')
        for where in candidates:
            records = await self._huwise_records(
                URL_BIN_CALENDAR,
                {
                    "select": _BIN_CALENDAR_SELECT,
                    "where": where,
                    "limit": "1",
                },
            )
            if records:
                return parse_waste_property(records[0])
        return None

    async def fetch_large_item_schedule(
        self, lat: float, lon: float
    ) -> LargeItemSchedule | None:
        """Resolve suburb kerbside large item schedule from zone coordinates."""
        records = await self._huwise_records(
            URL_LARGE_ITEM_SCHEDULE,
            {
                "select": "week,suburb,items_out_on_footpath,date_of_collection",
                "where": _huwise_point_where(lat, lon),
                "limit": "1",
            },
        )
        if not records:
            return None
        return parse_large_item_schedule(records[0])

    # ------------------------------------------------------------------
    # Spatial property profile (ward & suburb)
    # ------------------------------------------------------------------

    async def fetch_ward_and_suburb(
        self, lat: float, lon: float
    ) -> tuple[str | None, str | None]:
        """Resolve ward and suburb for ``(lat, lon)`` with coordinate caching."""
        cache_key = (round(lat, 4), round(lon, 4))
        if cache_key in self._boundary_cache:
            return self._boundary_cache[cache_key]
        where = _huwise_point_where(lat, lon)
        results = await asyncio.gather(
            self._huwise_records(
                URL_WARDS, {"select": "ward", "where": where, "limit": "1"}
            ),
            self._huwise_records(
                URL_SUBURBS, {"select": "suburb_name", "where": where, "limit": "1"}
            ),
            return_exceptions=True,
        )
        ward_res: list[dict[str, Any]] | BaseException = results[0]
        suburb_res: list[dict[str, Any]] | BaseException = results[1]
        if isinstance(ward_res, BaseException) and isinstance(
            suburb_res, BaseException
        ):
            raise BrisbaneApiError(f"Ward and suburb lookups failed: {ward_res}")
        ward = (
            _clean_str(ward_res[0].get("ward"))
            if not isinstance(ward_res, BaseException) and ward_res
            else None
        )
        suburb = (
            _clean_str(suburb_res[0].get("suburb_name"))
            if not isinstance(suburb_res, BaseException) and suburb_res
            else None
        )
        self._boundary_cache[cache_key] = (ward, suburb)
        return (ward, suburb)

    async def fetch_property_profile(self, lat: float, lon: float) -> PropertyProfile:
        """Fetch ward, suburb, and suburb-level kerbside large item schedule."""
        ward_suburb, large_item = await asyncio.gather(
            self.fetch_ward_and_suburb(lat, lon),
            self.fetch_large_item_schedule(lat, lon),
            return_exceptions=True,
        )
        if isinstance(ward_suburb, BaseException) and isinstance(
            large_item, BaseException
        ):
            raise BrisbaneApiError(f"Property profile lookup failed: {ward_suburb}")
        ward, suburb = (
            (None, None) if isinstance(ward_suburb, BaseException) else ward_suburb
        )
        schedule = None if isinstance(large_item, BaseException) else large_item
        return PropertyProfile(
            ward=ward,
            suburb=suburb,
            large_item_schedule=schedule,
        )

    # ------------------------------------------------------------------
    # Live rainfall & stream height telemetry
    # ------------------------------------------------------------------

    async def _fetch_rainfall_sum(
        self, sensor_id: str, since: datetime
    ) -> float | None:
        """Return summed rainfall (mm) for *sensor_id* since UTC *since*."""
        since_iso = since.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        records = await self._huwise_records(
            URL_TELEMETRY_OBS,
            {
                "select": "gauge,sum(value) as total",
                "where": (
                    f'gauge="{escape_huwise_value(sensor_id)}" '
                    f'AND measured >= "{since_iso}"'
                ),
                "group_by": "gauge",
                "limit": "1",
            },
        )
        if not records:
            return None
        total = _clean_float(records[0].get("total"))
        return round(total, 2) if total is not None else None

    async def fetch_nearest_rain_gauge(
        self, lat: float, lon: float
    ) -> RainGauge | None:
        """Fetch the nearest rainfall gauge with 1h, 24h, and latest readings."""
        meta_records = await self._huwise_records(
            URL_TELEMETRY_METADATA,
            {
                "where": 'sensor_type="Rainfall"',
                "order_by": f"distance(geopoint, geom'POINT({lon} {lat})')",
                "limit": "1",
            },
        )
        if not meta_records:
            return None
        meta = meta_records[0]
        sensor_id = _clean_str(meta.get("sensor_id"))
        coords = record_coordinates(meta)
        if not sensor_id or coords is None:
            return None

        now = datetime.now(tz=UTC)
        latest_res, sum_1h_res, sum_24h_res = await asyncio.gather(
            self._huwise_records(
                URL_TELEMETRY_OBS,
                {
                    "where": (
                        f'gauge="{escape_huwise_value(sensor_id)}" '
                        "AND value IS NOT NULL"
                    ),
                    "order_by": "measured desc",
                    "limit": "1",
                },
            ),
            self._fetch_rainfall_sum(sensor_id, now - timedelta(hours=1)),
            self._fetch_rainfall_sum(sensor_id, now - timedelta(hours=24)),
            return_exceptions=True,
        )
        latest = (
            latest_res[0]
            if not isinstance(latest_res, BaseException) and latest_res
            else {}
        )
        rainfall_1h = None if isinstance(sum_1h_res, BaseException) else sum_1h_res
        rainfall_24h = None if isinstance(sum_24h_res, BaseException) else sum_24h_res
        return RainGauge(
            sensor_id=sensor_id,
            location_id=_clean_str(meta.get("location_id")),
            site_name=_clean_str(meta.get("location_name")) or sensor_id,
            latitude=coords[0],
            longitude=coords[1],
            distance_km=round(haversine_km(lat, lon, coords[0], coords[1]), 2),
            rainfall_1h=rainfall_1h,
            rainfall_24h=rainfall_24h,
            latest_reading=_clean_float(latest.get("value")),
            last_reading_time=_parse_timestamp(
                latest.get("measured_text") or latest.get("measured")
            ),
        )

    async def fetch_nearest_stream_gauge(
        self, lat: float, lon: float
    ) -> StreamHeightGauge | None:
        """Fetch the nearest stream-height gauge with flood thresholds."""
        meta_records = await self._huwise_records(
            URL_TELEMETRY_METADATA,
            {
                "where": 'sensor_type="Stream Height AHD"',
                "order_by": f"distance(geopoint, geom'POINT({lon} {lat})')",
                "limit": "1",
            },
        )
        if not meta_records:
            return None
        meta = meta_records[0]
        sensor_id = _clean_str(meta.get("sensor_id"))
        if not sensor_id:
            return None
        obs_records = await self._huwise_records(
            URL_TELEMETRY_OBS,
            {
                "where": (
                    f'gauge="{escape_huwise_value(sensor_id)}" AND value IS NOT NULL'
                ),
                "order_by": "measured desc",
                "limit": "1",
            },
        )
        obs = obs_records[0] if obs_records else None
        return parse_stream_gauge_observation(meta, obs, lat, lon)

    # ------------------------------------------------------------------
    # Emergency: QFD bushfire, QLDTraffic, BCC planned road occupancies
    # ------------------------------------------------------------------

    async def fetch_bushfire_warnings(
        self, lat: float, lon: float, radius_km: float
    ) -> list[BushfireWarning]:
        """Fetch active QFD bushfire warnings within *radius_km*."""
        payload = await self._get_json(URL_QFD_BUSHFIRE)
        if not isinstance(payload, dict):
            return []
        return parse_bushfire_geojson(payload, lat, lon, radius_km)

    async def fetch_road_incidents(
        self, lat: float, lon: float, radius_km: float
    ) -> list[RoadIncident]:
        """Fetch QLDTraffic road incidents within *radius_km* (token-free mirror)."""
        envelope = bbox_envelope_str(lat, lon, radius_km)
        coros = [
            self._arcgis_query(
                f"{URL_QLD_TRAFFIC_BASE}/{layer_id}/query",
                {
                    "geometry": envelope,
                    "geometryType": "esriGeometryEnvelope",
                    "inSR": "4326",
                    "outSR": "4326",
                    "spatialRel": "esriSpatialRelIntersects",
                    "outFields": _QLD_TRAFFIC_OUT_FIELDS,
                    "returnGeometry": "true",
                    "resultRecordCount": "200",
                },
            )
            for layer_id in QLD_TRAFFIC_LAYERS
        ]
        results = await asyncio.gather(*coros, return_exceptions=True)
        features: list[dict[str, Any]] = []
        errors: list[BaseException] = []
        for res in results:
            if isinstance(res, BaseException):
                errors.append(res)
            else:
                features.extend(res)
        if len(errors) == len(results):
            raise BrisbaneApiError(f"QLDTraffic mirror fetch failed: {errors[0]}")
        return parse_qld_traffic_features(features, lat, lon, radius_km)

    async def fetch_planned_road_occupancies(
        self,
        *,
        suburb: str | None,
        ward: str | None,
        on_date: date | None = None,
    ) -> list[PlannedRoadOccupancy]:
        """Fetch active BCC planned temporary road occupancies for suburb or ward."""
        target = on_date or datetime.now(tz=UTC).date()
        date_str = target.isoformat()
        area_clauses: list[str] = []
        if suburb:
            area_clauses.append(f'suburb="{escape_huwise_value(suburb.upper())}"')
        if ward:
            area_clauses.append(f'ward="{escape_huwise_value(ward.upper())}"')
        if not area_clauses:
            return []
        where = (
            f'start_date <= "{date_str}" AND end_date >= "{date_str}" '
            f"AND ({' OR '.join(area_clauses)})"
        )
        records = await self._huwise_records(
            URL_ROAD_OCCUPANCIES,
            {
                "select": _ROAD_OCCUPANCY_SELECT,
                "where": where,
                "limit": "100",
            },
        )
        return parse_planned_road_occupancies(records)

    # ------------------------------------------------------------------
    # Coast & Water: DESI tides/waves, Enterococci, Seqwater dams
    # ------------------------------------------------------------------

    async def fetch_storm_tide(self, lat: float, lon: float) -> StormTideReading | None:
        """Fetch the nearest Brisbane DESI storm-tide reading."""
        csv_text = await self._get_text(URL_STORM_TIDES_CSV)
        return parse_storm_tides_csv(csv_text, lat, lon)

    async def fetch_wave_buoy(self, lat: float, lon: float) -> WaveBuoyReading | None:
        """Fetch the nearest Brisbane/Moreton Bay DESI wave-buoy reading."""
        csv_text = await self._get_text(URL_WAVE_BUOYS_CSV)
        return parse_wave_buoys_csv(csv_text, lat, lon)

    async def fetch_water_quality(
        self, lat: float, lon: float
    ) -> WaterQualityReading | None:
        """Fetch the latest BCC enterococci reading for the closest swim site."""
        records = await self._huwise_records(
            URL_ENTEROCOCCI,
            {
                "order_by": "date desc",
                "limit": "50",
            },
        )
        return parse_enterococci_nearest(records, lat, lon)

    async def fetch_dam_levels(self) -> dict[str, DamLevel]:
        """Fetch Seqwater dam storage percentages for Brisbane catchment dams."""
        html_text = await self._get_text(URL_SEQWATER_DAMS)
        return parse_seqwater_dams_html(html_text)

    # ------------------------------------------------------------------
    # Community: Events, amenities, holidays
    # ------------------------------------------------------------------

    async def fetch_upcoming_events(
        self, lookahead_days: int = EVENT_CALENDAR_LOOKAHEAD_DAYS
    ) -> list[CouncilEvent]:
        """Fetch upcoming Brisbane City Council events."""
        now = datetime.now(tz=UTC)
        end = now + timedelta(days=lookahead_days)
        start_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        end_iso = end.strftime("%Y-%m-%dT%H:%M:%SZ")
        records = await self._huwise_records(
            URL_EVENTS,
            {
                "select": (
                    "subject,start_datetime,end_datetime,location,web_link,description"
                ),
                "where": (
                    f'start_datetime >= "{start_iso}" AND start_datetime <= "{end_iso}"'
                ),
                "order_by": "start_datetime asc",
                "limit": "100",
            },
        )
        return parse_council_events(records)

    async def fetch_nearest_waste_facility(
        self, lat: float, lon: float
    ) -> NearbyAmenity | None:
        """Fetch the nearest BCC Resource Recovery Centre."""
        records = await self._huwise_records(
            URL_WASTE_FACILITIES,
            {"limit": "20"},
        )
        return parse_nearest_waste_facility(records, lat, lon)

    async def fetch_nearest_library(
        self, lat: float, lon: float
    ) -> NearbyAmenity | None:
        """Fetch the nearest Brisbane City Council library."""
        records = await self._huwise_records(
            URL_LIBRARIES,
            {"limit": "50"},
        )
        return parse_nearest_library(records, lat, lon)

    async def fetch_nearest_swimming_pool(
        self, lat: float, lon: float
    ) -> NearbyAmenity | None:
        """Fetch the nearest Brisbane City Council swimming pool."""
        records = await self._huwise_records(
            URL_SWIMMING_POOLS,
            {"limit": "50"},
        )
        return parse_nearest_swimming_pool(records, lat, lon)

    async def fetch_nearest_dog_park(
        self, lat: float, lon: float
    ) -> NearbyAmenity | None:
        """Fetch the nearest Brisbane off-leash dog park."""
        records = await self._huwise_records(
            URL_DOG_PARKS,
            {
                "select": (
                    "park_name,item_description,suburb,fencing,lighting,"
                    "small_dog_enclosure,lat,long,geo_point_2d"
                ),
                "order_by": f"distance(geo_point_2d, geom'POINT({lon} {lat})')",
                "limit": "1",
            },
        )
        return parse_nearest_dog_park(records, lat, lon)

    async def fetch_nearest_ferry_terminal(
        self, lat: float, lon: float
    ) -> NearbyAmenity | None:
        """Fetch the nearest active Brisbane ferry terminal."""
        records = await self._huwise_records(
            URL_FERRY_TERMINALS,
            {
                "select": (
                    "description,streetname,suburb,service_type,status,"
                    "accessibility,latitude,longitude"
                ),
                "limit": "50",
            },
        )
        return parse_nearest_ferry_terminal(records, lat, lon)

    async def fetch_public_holidays(
        self, year: int | None = None
    ) -> list[HolidayEvent]:
        """Fetch QLD public holidays for current and next year from Nager.Date."""
        base_year = year or datetime.now(tz=UTC).year
        results = await asyncio.gather(
            self._get_json(URL_NAGER_HOLIDAYS.format(year=base_year)),
            self._get_json(URL_NAGER_HOLIDAYS.format(year=base_year + 1)),
            return_exceptions=True,
        )
        events: list[HolidayEvent] = []
        errors: list[BaseException] = []
        for res in results:
            if isinstance(res, BaseException):
                errors.append(res)
            elif isinstance(res, list):
                events.extend(parse_nager_holidays(res))
        if len(errors) == len(results):
            raise BrisbaneApiError(f"Public holiday fetch failed: {errors[0]}")
        events.sort(key=lambda ev: (ev.start_date, ev.name))
        return events

    async def fetch_school_holidays(self) -> list[HolidayEvent]:
        """Fetch QLD state school holidays ICS feed."""
        ics_text = await self._get_text(URL_QLD_SCHOOL_HOLIDAYS_ICS)
        return parse_school_holidays_ics(ics_text)
