"""Spatial proximity and geometry helpers (WGS84)."""

from __future__ import annotations

import math
from typing import Any

EARTH_RADIUS_KM = 6371.0088
KM_PER_DEG_LAT = 111.32


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return great-circle distance in kilometres between two WGS84 points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    )
    clamped = min(1.0, max(0.0, a))
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(clamped))


def is_valid_coordinate(latitude: float | None, longitude: float | None) -> bool:
    """Return True when *latitude* and *longitude* are finite WGS84 values."""
    if latitude is None or longitude is None:
        return False
    return (
        math.isfinite(latitude)
        and math.isfinite(longitude)
        and -90.0 <= latitude <= 90.0
        and -180.0 <= longitude <= 180.0
    )


def _mean_lon_lat(coords: list[tuple[float, float]]) -> tuple[float, float] | None:
    """Return (latitude, longitude) centroid from a list of (lon, lat) pairs."""
    if not coords:
        return None
    lon_sum = sum(pt[0] for pt in coords)
    lat_sum = sum(pt[1] for pt in coords)
    count = len(coords)
    return (lat_sum / count, lon_sum / count)


def _extract_pairs(raw: Any) -> list[tuple[float, float]]:
    """Recursively extract (lon, lat) coordinate pairs from nested lists."""
    if not isinstance(raw, list) or not raw:
        return []
    first = raw[0]
    if isinstance(first, (int, float)) and len(raw) >= 2:
        second = raw[1]
        if isinstance(second, (int, float)):
            return [(float(first), float(second))]
        return []
    pairs: list[tuple[float, float]] = []
    for item in raw:
        pairs.extend(_extract_pairs(item))
    return pairs


def feature_centroid(geometry: dict[str, Any] | None) -> tuple[float, float] | None:
    """Return ``(latitude, longitude)`` centroid for ArcGIS or GeoJSON geometry.

    Supports ArcGIS ``Point``, ``MultiPoint``, ``Polyline``, and ``Polygon``,
    plus GeoJSON ``Point``, ``MultiPoint``, ``LineString``, ``MultiLineString``,
    ``Polygon``, ``MultiPolygon``, and Huwise ``Feature`` wrappers.
    """
    if not isinstance(geometry, dict) or not geometry:
        return None

    # Huwise geo_shape wraps GeoJSON geometry inside a Feature object.
    if geometry.get("type") == "Feature" and isinstance(geometry.get("geometry"), dict):
        return feature_centroid(geometry["geometry"])

    # ArcGIS Point
    if "x" in geometry and "y" in geometry:
        x = geometry.get("x")
        y = geometry.get("y")
        if isinstance(x, (int, float)) and isinstance(y, (int, float)):
            return (float(y), float(x))
        return None

    # ArcGIS MultiPoint / Polyline / Polygon
    for key in ("points", "paths", "rings"):
        if key in geometry:
            return _mean_lon_lat(_extract_pairs(geometry.get(key)))

    # GeoJSON geometries
    geo_type = geometry.get("type")
    coords = geometry.get("coordinates")
    if isinstance(geo_type, str) and coords is not None:
        if geo_type == "Point":
            if (
                isinstance(coords, list)
                and len(coords) >= 2
                and isinstance(coords[0], (int, float))
                and isinstance(coords[1], (int, float))
            ):
                return (float(coords[1]), float(coords[0]))
            return None
        if geo_type in (
            "MultiPoint",
            "LineString",
            "MultiLineString",
            "Polygon",
            "MultiPolygon",
        ):
            return _mean_lon_lat(_extract_pairs(coords))

    return None


def record_coordinates(record: dict[str, Any]) -> tuple[float, float] | None:
    """Extract ``(latitude, longitude)`` from a Huwise record dict."""
    raw_lat = record.get("latitude", record.get("lat"))
    raw_lon = record.get("longitude", record.get("long", record.get("lon")))
    if isinstance(raw_lat, (int, float)) and isinstance(raw_lon, (int, float)):
        lat, lon = float(raw_lat), float(raw_lon)
        if is_valid_coordinate(lat, lon):
            return (lat, lon)

    for key in ("geolocation", "geopoint", "geo_point_2d"):
        point = record.get(key)
        if isinstance(point, dict):
            plat = point.get("lat")
            plon = point.get("lon")
            if isinstance(plat, (int, float)) and isinstance(plon, (int, float)):
                lat, lon = float(plat), float(plon)
                if is_valid_coordinate(lat, lon):
                    return (lat, lon)

    centroid = feature_centroid(record.get("geo_shape"))
    if centroid is not None and is_valid_coordinate(centroid[0], centroid[1]):
        return centroid
    return None


def bbox_envelope(
    lat: float,
    lon: float,
    radius_km: float,
) -> tuple[float, float, float, float]:
    """Return ``(xmin, ymin, xmax, ymax)`` WGS84 bounding box around ``(lat, lon)``.

    Uses ``cos(radians(lat))`` to scale longitude degrees accurately.
    """
    dlat = radius_km / KM_PER_DEG_LAT
    cos_lat = max(math.cos(math.radians(lat)), 1e-6)
    dlon = radius_km / (KM_PER_DEG_LAT * cos_lat)
    return (lon - dlon, lat - dlat, lon + dlon, lat + dlat)


def bbox_envelope_str(lat: float, lon: float, radius_km: float) -> str:
    """Return an ArcGIS ``xmin,ymin,xmax,ymax`` envelope string."""
    xmin, ymin, xmax, ymax = bbox_envelope(lat, lon, radius_km)
    return f"{xmin},{ymin},{xmax},{ymax}"


def count_nearby(
    features: list[dict[str, Any]],
    *,
    latitude: float,
    longitude: float,
    radius_km: float,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Filter ArcGIS or GeoJSON features within *radius_km* of a coordinate.

    Returns matching attribute dicts sorted by ``distance_km`` ascending.
    """
    nearby: list[dict[str, Any]] = []
    for feature in features:
        centroid = feature_centroid(feature.get("geometry"))
        if centroid is None:
            continue
        feat_lat, feat_lon = centroid
        distance = haversine_km(latitude, longitude, feat_lat, feat_lon)
        if distance <= radius_km:
            raw_attrs = feature.get("attributes") or feature.get("properties") or {}
            attributes = dict(raw_attrs)
            attributes["distance_km"] = round(distance, 3)
            attributes["latitude"] = feat_lat
            attributes["longitude"] = feat_lon
            nearby.append(attributes)
    nearby.sort(key=lambda item: item["distance_km"])
    if limit is not None:
        return nearby[:limit]
    return nearby


def nearest_record(
    records: list[dict[str, Any]],
    latitude: float,
    longitude: float,
) -> tuple[dict[str, Any], float, float, float] | None:
    """Return ``(record, lat, lon, distance_km)`` for the closest Huwise record."""
    best: tuple[dict[str, Any], float, float, float] | None = None
    for record in records:
        coords = record_coordinates(record)
        if coords is None:
            continue
        rec_lat, rec_lon = coords
        dist = haversine_km(latitude, longitude, rec_lat, rec_lon)
        if best is None or dist < best[3]:
            best = (record, rec_lat, rec_lon, dist)
    return best
