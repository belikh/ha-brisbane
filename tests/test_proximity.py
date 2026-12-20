"""Unit tests for WGS84 spatial proximity and geometry helpers."""

from __future__ import annotations

import math

import pytest

from custom_components.brisbane.proximity import (
    bbox_envelope,
    bbox_envelope_str,
    count_nearby,
    feature_centroid,
    haversine_km,
    is_valid_coordinate,
    nearest_record,
    record_coordinates,
)


def test_haversine_km_zero_and_known_distance() -> None:
    assert haversine_km(-27.4698, 153.0251, -27.4698, 153.0251) == 0.0
    # Brisbane City Hall to Whyte Island (~15 km)
    dist = haversine_km(-27.4698, 153.0251, -27.4017, 153.1574)
    assert 14.0 < dist < 16.0


def test_is_valid_coordinate() -> None:
    assert is_valid_coordinate(-27.4698, 153.0251) is True
    assert is_valid_coordinate(None, 153.0) is False
    assert is_valid_coordinate(math.nan, 153.0) is False
    assert is_valid_coordinate(95.0, 153.0) is False
    assert is_valid_coordinate(-27.0, 190.0) is False


def test_feature_centroid_arcgis_geometries() -> None:
    assert feature_centroid({"x": 153.02, "y": -27.47}) == (-27.47, 153.02)
    assert feature_centroid({"points": [[153.0, -27.4], [153.2, -27.6]]}) == (
        pytest.approx(-27.5),
        pytest.approx(153.1),
    )
    assert feature_centroid({"paths": [[[153.0, -27.4], [153.4, -27.8]]]}) == (
        pytest.approx(-27.6),
        pytest.approx(153.2),
    )
    assert feature_centroid(
        {"rings": [[[153.0, -27.4], [153.2, -27.4], [153.2, -27.6], [153.0, -27.6]]]}
    ) == (pytest.approx(-27.5), pytest.approx(153.1))


def test_feature_centroid_geojson_and_feature_wrapper() -> None:
    assert feature_centroid({"type": "Point", "coordinates": [153.02, -27.47]}) == (
        -27.47,
        153.02,
    )
    assert feature_centroid(
        {
            "type": "Feature",
            "geometry": {
                "type": "Polygon",
                "coordinates": [
                    [[153.0, -27.4], [153.2, -27.4], [153.2, -27.6], [153.0, -27.6]]
                ],
            },
        }
    ) == (pytest.approx(-27.5), pytest.approx(153.1))
    assert feature_centroid({}) is None
    assert feature_centroid(None) is None
    assert feature_centroid({"type": "Point", "coordinates": ["bad", "data"]}) is None


def test_record_coordinates_variants() -> None:
    assert record_coordinates({"latitude": -27.47, "longitude": 153.02}) == (
        -27.47,
        153.02,
    )
    assert record_coordinates({"lat": -27.30, "long": 153.06}) == (-27.30, 153.06)
    assert record_coordinates({"geopoint": {"lat": -27.5, "lon": 153.1}}) == (
        -27.5,
        153.1,
    )
    assert record_coordinates({"geo_point_2d": {"lat": -27.4, "lon": 153.0}}) == (
        -27.4,
        153.0,
    )
    assert record_coordinates({"latitude": 999.0, "longitude": 153.0}) is None
    assert record_coordinates({}) is None


def test_bbox_envelope_scales_longitude_by_cosine() -> None:
    xmin, ymin, xmax, ymax = bbox_envelope(-27.4698, 153.0251, 10.0)
    assert (ymax - ymin) < (xmax - xmin)
    assert xmin < 153.0251 < xmax
    assert ymin < -27.4698 < ymax
    env_str = bbox_envelope_str(-27.4698, 153.0251, 10.0)
    assert len(env_str.split(",")) == 4


def test_count_nearby_and_nearest_record() -> None:
    features: list[dict[str, object]] = [
        {"geometry": {"x": 153.0251, "y": -27.4698}, "attributes": {"name": "Here"}},
        {"geometry": {"x": 153.05, "y": -27.47}, "attributes": {"name": "East"}},
        {"geometry": {"x": 154.0, "y": -28.0}, "attributes": {"name": "Far"}},
        {"geometry": None, "attributes": {"name": "Invalid"}},
    ]
    hits = count_nearby(features, latitude=-27.4698, longitude=153.0251, radius_km=5.0)
    assert [h["name"] for h in hits] == ["Here", "East"]
    assert hits[0]["distance_km"] <= hits[1]["distance_km"]
    assert (
        len(
            count_nearby(
                features,
                latitude=-27.4698,
                longitude=153.0251,
                radius_km=5.0,
                limit=1,
            )
        )
        == 1
    )

    records: list[dict[str, object]] = [
        {"name": "Far", "latitude": -27.6, "longitude": 153.2},
        {"name": "Near", "latitude": -27.471, "longitude": 153.026},
        {"name": "NoCoords"},
    ]
    nearest = nearest_record(records, -27.4698, 153.0251)
    assert nearest is not None
    assert nearest[0]["name"] == "Near"
    assert nearest_record([{"name": "Empty"}], -27.4698, 153.0251) is None


def test_feature_centroid_additional_geojson_types() -> None:
    assert feature_centroid(
        {"type": "MultiPoint", "coordinates": [[153.0, -27.4], [153.2, -27.6]]}
    ) == (pytest.approx(-27.5), pytest.approx(153.1))
    assert feature_centroid(
        {"type": "LineString", "coordinates": [[153.0, -27.4], [153.2, -27.6]]}
    ) == (pytest.approx(-27.5), pytest.approx(153.1))
    assert feature_centroid(
        {
            "type": "MultiLineString",
            "coordinates": [[[153.0, -27.4], [153.2, -27.6]]],
        }
    ) == (pytest.approx(-27.5), pytest.approx(153.1))
    assert feature_centroid(
        {
            "type": "MultiPolygon",
            "coordinates": [[[[153.0, -27.4], [153.2, -27.6]]]],
        }
    ) == (pytest.approx(-27.5), pytest.approx(153.1))
    assert record_coordinates(
        {"geo_shape": {"type": "Point", "coordinates": [153.025, -27.47]}}
    ) == (-27.47, 153.025)
