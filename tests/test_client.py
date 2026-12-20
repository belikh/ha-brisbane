"""Tests for BrisbaneClient HTTP retry, caching, privacy, and query methods."""

from __future__ import annotations

from datetime import date
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import ClientConnectionError, ClientResponseError, RequestInfo
from yarl import URL

from custom_components.brisbane.client import BrisbaneApiError, BrisbaneClient


def _mock_response(
    *,
    status: int = 200,
    json_data: Any = None,
    text_data: str = "",
) -> MagicMock:
    resp = MagicMock()
    resp.status = status
    resp.json = AsyncMock(return_value=json_data)
    resp.text = AsyncMock(return_value=text_data)
    if status >= 400 and status not in (429, 502, 503, 504):
        req_info = RequestInfo(
            url=URL("https://example.test"),
            method="GET",
            headers={},  # type: ignore[arg-type]
            real_url=URL("https://example.test"),
        )
        resp.raise_for_status = MagicMock(
            side_effect=ClientResponseError(req_info, (), status=status)
        )
    else:
        resp.raise_for_status = MagicMock()
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=resp)
    cm.__aexit__ = AsyncMock(return_value=False)
    return cm


async def test_request_retries_on_503_then_succeeds() -> None:
    session = MagicMock()
    session.get = MagicMock(
        side_effect=[
            _mock_response(status=503),
            _mock_response(status=200, json_data={"results": [{"ok": True}]}),
        ]
    )
    client = BrisbaneClient(session)
    with patch("custom_components.brisbane.client.asyncio.sleep", AsyncMock()):
        payload = await client._get_json("https://example.test/api")
    assert payload == {"results": [{"ok": True}]}
    assert session.get.call_count == 2


async def test_request_raises_immediately_on_404() -> None:
    session = MagicMock()
    session.get = MagicMock(return_value=_mock_response(status=404))
    client = BrisbaneClient(session)
    with pytest.raises(BrisbaneApiError):
        await client._get_json("https://example.test/missing")
    assert session.get.call_count == 1


async def test_request_retries_connection_error_then_raises() -> None:
    session = MagicMock()
    session.get = MagicMock(side_effect=ClientConnectionError("boom"))
    client = BrisbaneClient(session)
    with (
        patch("custom_components.brisbane.client.asyncio.sleep", AsyncMock()),
        pytest.raises(BrisbaneApiError),
    ):
        await client._get_json("https://example.test/down")
    assert session.get.call_count == 3


async def test_fetch_waste_property_id_vs_search() -> None:
    session = MagicMock()
    session.get = MagicMock(
        return_value=_mock_response(
            json_data={
                "results": [
                    {
                        "property_id": "900001",
                        "house_number": "10",
                        "street_name": "EXAMPLE ST",
                        "suburb": "SOUTH BRISBANE",
                        "collection_day": "THURSDAY",
                        "next_red_bin": "2026-12-24",
                    }
                ]
            }
        )
    )
    client = BrisbaneClient(session)
    prop = await client.fetch_waste_property("900001")
    assert prop is not None and prop.property_id == "900001"
    id_params = session.get.call_args.kwargs["params"]
    assert id_params["where"] == 'property_id="900001"'

    await client.fetch_waste_property("10 Example Street, South Brisbane")
    addr_params = session.get.call_args.kwargs["params"]
    assert addr_params["where"] == 'search("10 EXAMPLE ST SOUTH BRISBANE")'

    # Falls back to raw normalised query if abbreviated suffix returns no hits.
    session.get = MagicMock(
        side_effect=[
            _mock_response(json_data={"results": []}),
            _mock_response(
                json_data={
                    "results": [
                        {
                            "property_id": "900002",
                            "house_number": "10",
                            "street_name": "EXAMPLE STREET",
                            "suburb": "SOUTH BRISBANE",
                        }
                    ]
                }
            ),
        ]
    )
    fallback = await client.fetch_waste_property("10 Example Street, South Brisbane")
    assert fallback is not None and fallback.property_id == "900002"
    assert session.get.call_count == 2
    assert (
        session.get.call_args.kwargs["params"]["where"]
        == 'search("10 EXAMPLE STREET SOUTH BRISBANE")'
    )

    assert await client.fetch_waste_property("   ") is None


async def test_fetch_ward_and_suburb_caches_by_coordinates() -> None:
    session = MagicMock()
    session.get = MagicMock(
        side_effect=[
            _mock_response(json_data={"results": [{"ward": "CENTRAL"}]}),
            _mock_response(json_data={"results": [{"suburb_name": "BRISBANE CITY"}]}),
        ]
    )
    client = BrisbaneClient(session)
    first = await client.fetch_ward_and_suburb(-27.4698, 153.0251)
    second = await client.fetch_ward_and_suburb(-27.46981, 153.02511)
    assert first == ("CENTRAL", "BRISBANE CITY")
    assert second == first
    assert session.get.call_count == 2


async def test_fetch_planned_road_occupancies_omits_contact_field() -> None:
    session = MagicMock()
    session.get = MagicMock(
        return_value=_mock_response(
            json_data={
                "results": [
                    {
                        "certificate": "224001-1",
                        "road_primary": "EXAMPLE ST",
                        "suburb": "BRISBANE CITY",
                        "ward": "Central",
                        "start_date": "2026-12-19",
                        "end_date": "2026-12-30",
                    }
                ]
            }
        )
    )
    client = BrisbaneClient(session)
    items = await client.fetch_planned_road_occupancies(
        suburb="BRISBANE CITY",
        ward="CENTRAL",
        on_date=date(2026, 12, 20),
    )
    assert len(items) == 1
    params = session.get.call_args.kwargs["params"]
    assert "contact" not in params["select"]
    assert "`1st_cross_street`" in params["select"]
    assert "`2nd_cross_street`" in params["select"]
    assert "upper(" not in params["where"]
    assert 'suburb="BRISBANE CITY"' in params["where"]
    assert 'ward="CENTRAL"' in params["where"]
    assert int(params["limit"]) <= 100
    assert await client.fetch_planned_road_occupancies(suburb=None, ward=None) == []


async def test_fetch_nearest_rain_gauge_and_stream_gauge() -> None:
    session = MagicMock()
    session.get = MagicMock(
        side_effect=[
            _mock_response(
                json_data={
                    "results": [
                        {
                            "sensor_id": "E1507",
                            "location_id": "540110",
                            "location_name": "Test Rain Gauge",
                            "latitude": -27.46,
                            "longitude": 153.02,
                        }
                    ]
                }
            ),
            _mock_response(
                json_data={
                    "results": [
                        {"value": 1.0, "measured_text": "2026-12-20T11:50:00+10:00"}
                    ]
                }
            ),
            _mock_response(json_data={"results": [{"gauge": "E1507", "total": 2.0}]}),
            _mock_response(json_data={"results": [{"gauge": "E1507", "total": 12.0}]}),
        ]
    )
    client = BrisbaneClient(session)
    gauge = await client.fetch_nearest_rain_gauge(-27.4698, 153.0251)
    assert gauge is not None
    assert gauge.sensor_id == "E1507"
    assert gauge.rainfall_1h == 2.0
    assert gauge.rainfall_24h == 12.0
    assert gauge.latest_reading == 1.0

    session.get = MagicMock(
        side_effect=[
            _mock_response(
                json_data={
                    "results": [
                        {
                            "sensor_id": "E6749",
                            "location_id": "540685",
                            "location_name": "Brisbane City Gauge AL",
                            "latitude": -27.471,
                            "longitude": 153.028,
                        }
                    ]
                }
            ),
            _mock_response(
                json_data={
                    "results": [
                        {
                            "value": -0.33,
                            "minor": 1.7,
                            "flood_status": "Below minor flooding",
                        }
                    ]
                }
            ),
        ]
    )
    stream = await client.fetch_nearest_stream_gauge(-27.4698, 153.0251)
    assert stream is not None
    assert stream.sensor_id == "E6749"
    assert stream.water_level == -0.33


async def test_fetch_road_incidents_partial_layer_failure() -> None:
    session = MagicMock()
    session.get = MagicMock(
        side_effect=[
            _mock_response(
                json_data={
                    "features": [
                        {
                            "geometry": {"x": 153.0245, "y": -27.4705},
                            "attributes": {
                                "id": 100,
                                "road_summary_road_name": "George Street",
                                "event_type": "Special event",
                            },
                        }
                    ]
                }
            ),
            _mock_response(status=404),
            _mock_response(json_data={"features": []}),
        ]
    )
    client = BrisbaneClient(session)
    incidents = await client.fetch_road_incidents(-27.4698, 153.0251, 5.0)
    assert len(incidents) == 1
    assert incidents[0].incident_id == "100"


async def test_fetch_public_holidays_partial_year_failure() -> None:
    session = MagicMock()
    session.get = MagicMock(
        side_effect=[
            _mock_response(
                json_data=[
                    {
                        "date": "2026-01-01",
                        "localName": "New Year's Day",
                        "global": True,
                    }
                ]
            ),
            _mock_response(status=404),
        ]
    )
    client = BrisbaneClient(session)
    holidays = await client.fetch_public_holidays(2026)
    assert len(holidays) == 1
    assert holidays[0].name == "New Year's Day"


async def test_request_retries_429_and_handles_invalid_json() -> None:
    session = MagicMock()
    session.get = MagicMock(
        side_effect=[
            _mock_response(status=429),
            _mock_response(status=200, json_data={"ok": 1}),
        ]
    )
    client = BrisbaneClient(session)
    with patch("custom_components.brisbane.client.asyncio.sleep", AsyncMock()):
        assert await client._get_json("https://example.test/rl") == {"ok": 1}

    bad_resp = _mock_response(status=200)
    bad_resp.__aenter__.return_value.json = AsyncMock(side_effect=ValueError("bad"))
    session.get = MagicMock(return_value=bad_resp)
    with (
        patch("custom_components.brisbane.client.asyncio.sleep", AsyncMock()),
        pytest.raises(BrisbaneApiError),
    ):
        await client._get_json("https://example.test/badjson")


async def test_arcgis_query_raises_on_error_payload() -> None:
    session = MagicMock()
    session.get = MagicMock(
        return_value=_mock_response(json_data={"error": {"code": 400}})
    )
    client = BrisbaneClient(session)
    with pytest.raises(BrisbaneApiError):
        await client._arcgis_query("https://example.test/fs/query", {"where": "1=1"})


async def test_fetch_road_incidents_all_layers_fail_raises() -> None:
    session = MagicMock()
    session.get = MagicMock(return_value=_mock_response(status=404))
    client = BrisbaneClient(session)
    with pytest.raises(BrisbaneApiError):
        await client.fetch_road_incidents(-27.4698, 153.0251, 5.0)


async def test_fetch_public_holidays_all_years_fail_raises() -> None:
    session = MagicMock()
    session.get = MagicMock(return_value=_mock_response(status=404))
    client = BrisbaneClient(session)
    with pytest.raises(BrisbaneApiError):
        await client.fetch_public_holidays(2026)


async def test_fetch_property_profile_partial_and_all_fail() -> None:
    def _route(url: str, **kwargs: Any) -> MagicMock:
        if "ward-boundaries" in url:
            return _mock_response(json_data={"results": [{"ward": "CENTRAL"}]})
        if "suburb-boundaries" in url:
            return _mock_response(
                json_data={"results": [{"suburb_name": "BRISBANE CITY"}]}
            )
        return _mock_response(status=404)

    session = MagicMock()
    session.get = MagicMock(side_effect=_route)
    client = BrisbaneClient(session)
    profile = await client.fetch_property_profile(-27.4698, 153.0251)
    assert profile.ward == "CENTRAL"
    assert profile.suburb == "BRISBANE CITY"
    assert profile.large_item_schedule is None

    session.get = MagicMock(return_value=_mock_response(status=404))
    with pytest.raises(BrisbaneApiError):
        await client.fetch_property_profile(-27.5, 153.1)


async def test_fetch_large_item_schedule_and_wrappers() -> None:
    session = MagicMock()
    session.get = MagicMock(
        return_value=_mock_response(
            json_data={
                "results": [
                    {
                        "suburb": "BRISBANE CITY",
                        "week": 21,
                        "items_out_on_footpath": "2027-01-09",
                        "date_of_collection": "2027-01-11",
                    }
                ]
            }
        )
    )
    client = BrisbaneClient(session)
    sched = await client.fetch_large_item_schedule(-27.4698, 153.0251)
    assert sched is not None and sched.week == 21

    session.get = MagicMock(
        return_value=_mock_response(
            json_data={"type": "FeatureCollection", "features": []}
        )
    )
    assert await client.fetch_bushfire_warnings(-27.47, 153.02, 25.0) == []

    session.get = MagicMock(return_value=_mock_response(text_data="Site,Water Level\n"))
    assert await client.fetch_storm_tide(-27.47, 153.02) is None
    assert await client.fetch_wave_buoy(-27.47, 153.02) is None

    session.get = MagicMock(return_value=_mock_response(text_data="<html></html>"))
    assert await client.fetch_dam_levels() == {}

    session.get = MagicMock(
        return_value=_mock_response(text_data="BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n")
    )
    assert await client.fetch_school_holidays() == []


async def test_fetch_amenity_and_events_wrappers() -> None:
    session = MagicMock()
    session.get = MagicMock(return_value=_mock_response(json_data={"results": []}))
    client = BrisbaneClient(session)
    assert await client.fetch_water_quality(-27.47, 153.02) is None
    assert await client.fetch_upcoming_events() == []
    assert await client.fetch_nearest_waste_facility(-27.47, 153.02) is None
    assert await client.fetch_nearest_library(-27.47, 153.02) is None
    assert await client.fetch_nearest_swimming_pool(-27.47, 153.02) is None
    assert await client.fetch_nearest_dog_park(-27.47, 153.02) is None
    dog_params = session.get.call_args.kwargs["params"]
    assert int(dog_params["limit"]) <= 100
    assert "distance(geo_point_2d" in dog_params["order_by"]
    assert await client.fetch_nearest_ferry_terminal(-27.47, 153.02) is None
