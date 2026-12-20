"""Unit tests for all pure Brisbane & QLD Open Data payload parsers."""

from __future__ import annotations

from datetime import date

from custom_components.brisbane.client import (
    classify_enterococci_risk,
    escape_arcgis_sql,
    escape_huwise_value,
    normalise_address,
    parse_bushfire_geojson,
    parse_council_events,
    parse_enterococci_nearest,
    parse_large_item_schedule,
    parse_nager_holidays,
    parse_nearest_dog_park,
    parse_nearest_ferry_terminal,
    parse_nearest_library,
    parse_nearest_swimming_pool,
    parse_nearest_waste_facility,
    parse_planned_road_occupancies,
    parse_qld_traffic_features,
    parse_school_holidays_ics,
    parse_seqwater_dams_html,
    parse_storm_tides_csv,
    parse_stream_gauge_observation,
    parse_waste_property,
    parse_wave_buoys_csv,
)


def test_escaping_and_normalise_address() -> None:
    assert normalise_address(" 10 example st, south brisbane ") == (
        "10 EXAMPLE ST SOUTH BRISBANE"
    )
    assert escape_huwise_value('a"b\\c') == 'a""b\\\\c'
    assert escape_arcgis_sql("O'Connor") == "O''Connor"


def test_parse_waste_property_with_unit_and_suffix() -> None:
    prop = parse_waste_property(
        {
            "property_id": "900010",
            "unit_number": "3",
            "house_number": "150",
            "house_number_suffix": "A",
            "street_name": "EXAMPLE RD",
            "suburb": "BALMORAL",
            "collection_day": "TUESDAY",
            "next_red_bin": "2026-12-22",
            "next_yellow_bin": "2026-12-29",
            "next_green_bin": "2026-12-22",
            "items_out_on_footpath": "2027-02-13",
            "date_of_collection": "2027-02-15",
        }
    )
    assert prop.address == "3/150A EXAMPLE RD BALMORAL"
    assert prop.property_id == "900010"
    assert prop.next_red_bin == date(2026, 12, 22)
    assert prop.large_item_put_out == date(2027, 2, 13)
    assert prop.large_item_collection == date(2027, 2, 15)


def test_parse_large_item_schedule() -> None:
    sched = parse_large_item_schedule(
        {
            "suburb": "BRISBANE CITY",
            "week": 21,
            "items_out_on_footpath": "2027-01-09",
            "date_of_collection": "2027-01-11",
        }
    )
    assert sched is not None
    assert sched.week == 21
    assert sched.date_of_collection == date(2027, 1, 11)
    assert parse_large_item_schedule({"week": 1}) is None


def test_classify_enterococci_and_parse_nearest() -> None:
    assert classify_enterococci_risk("21", 21.0) == (21.0, "Low")
    assert classify_enterococci_risk("120", 120.0) == (120.0, "Moderate")
    assert classify_enterococci_risk("350", 350.0) == (350.0, "High")
    assert classify_enterococci_risk(">500", None) == (500.0, "High")
    assert classify_enterococci_risk("2400", 2400.0) == (2400.0, "Very high")
    assert classify_enterococci_risk("NT", None) == (None, "Not tested")

    reading = parse_enterococci_nearest(
        [
            {
                "site_no": 1,
                "site_name": "Sandgate",
                "lat": -27.303,
                "long": 153.0655,
                "date": "2026-12-01",
                "value": "5",
            },
            {
                "site_no": 1,
                "site_name": "Sandgate",
                "lat": -27.303,
                "long": 153.0655,
                "date": "2026-12-07",
                "value": "21",
            },
            {
                "site_no": 6,
                "site_name": "Lota Creek",
                "lat": -27.4742,
                "long": 153.1928,
                "date": "2026-12-07",
                "value": "25",
            },
        ],
        -27.4698,
        153.0251,
    )
    assert reading is not None
    assert reading.site_name == "Lota Creek"
    assert reading.value == 25.0
    assert reading.health_risk == "Low"


def test_parse_stream_gauge_observation_alert_and_normal() -> None:
    meta = {
        "sensor_id": "E6749",
        "location_id": "540685",
        "location_name": "Brisbane City Gauge AL",
        "latitude": -27.471,
        "longitude": 153.028,
    }
    normal = parse_stream_gauge_observation(
        meta,
        {
            "value": -0.33,
            "minor": 1.7,
            "moderate": 2.6,
            "major": 3.5,
            "major_top": 4.2,
            "flood_status": "Below minor flooding",
            "measured_text": "2026-12-20T11:50:00+10:00",
        },
        -27.4698,
        153.0251,
    )
    assert normal is not None
    assert normal.is_flood_alert is False
    assert normal.flood_margin == 2.03

    flooding = parse_stream_gauge_observation(
        meta,
        {
            "value": 1.9,
            "minor": 1.7,
            "flood_status": "Minor flooding",
        },
        -27.4698,
        153.0251,
    )
    assert flooding is not None
    assert flooding.is_flood_alert is True
    assert flooding.flood_margin == -0.2


def test_parse_planned_road_occupancies_drops_contact_pii() -> None:
    items = parse_planned_road_occupancies(
        [
            {
                "certificate": "224332-1",
                "road_primary": "EXAMPLE ST",
                "1st_cross_street": "CROSS A",
                "2nd_cross_street": "CROSS B",
                "suburb": "MORNINGSIDE",
                "ward": "Morningside",
                "closure_type": "Shuttle Flow",
                "direction": "Both Directions",
                "job_description": "Excavation",
                "period": "Overnight",
                "start_date": "2026-12-19",
                "end_date": "2026-12-30",
                "start_time": "19:00:00",
                "finish_time": "05:00:00",
                "contact": "Private Name(0400000000)",
            },
            {"road_primary": ""},
        ]
    )
    assert len(items) == 1
    assert items[0].certificate == "224332-1"
    assert not hasattr(items[0], "contact")


def test_parse_council_events() -> None:
    events = parse_council_events(
        [
            {
                "subject": "Later Event",
                "start_datetime": "2026-12-22T02:00:00+00:00",
                "end_datetime": "2026-12-22T03:00:00+00:00",
                "location": "Library",
            },
            {
                "subject": "Sooner Event",
                "start_datetime": "2026-12-20T03:00:00+00:00",
                "location": "Planetarium",
                "web_link": "https://www.brisbane.qld.gov.au/test",
            },
            {"subject": "No Start"},
        ]
    )
    assert [ev.subject for ev in events] == ["Sooner Event", "Later Event"]


def test_parse_bushfire_and_qld_traffic() -> None:
    fires = parse_bushfire_geojson(
        {
            "features": [
                {
                    "geometry": {"type": "Point", "coordinates": [153.03, -27.48]},
                    "properties": {
                        "UniqueID": "qfd-1",
                        "WarningTitle": "Near Fire",
                        "WarningLevel": "Watch and Act",
                        "CallToAction": "Prepare to leave",
                    },
                },
                {
                    "geometry": {"type": "Point", "coordinates": [145.0, -17.0]},
                    "properties": {"UniqueID": "qfd-far", "WarningTitle": "Far Fire"},
                },
            ]
        },
        -27.4698,
        153.0251,
        25.0,
    )
    assert len(fires) == 1
    assert fires[0].unique_id == "qfd-1"

    roads = parse_qld_traffic_features(
        [
            {
                "geometry": {"x": 153.0245, "y": -27.4705},
                "attributes": {
                    "id": 848283,
                    "event_type": "Special event",
                    "road_summary_road_name": "George Street",
                    "road_summary_locality": "Brisbane City",
                    "impact_impact_type": "Closures",
                    "status": "Published",
                    "last_updated": 1795042201000,
                },
            },
            {
                "geometry": {"x": 153.0245, "y": -27.4705},
                "attributes": {"id": 848283, "event_type": "Special event"},
            },
            {
                "geometry": {"x": 148.0, "y": -20.0},
                "attributes": {"id": 999, "event_type": "Far"},
            },
        ],
        -27.4698,
        153.0251,
        5.0,
    )
    assert len(roads) == 1
    assert roads[0].source == "qldtraffic"
    assert roads[0].incident_id == "848283"
    assert roads[0].last_updated is not None


def test_parse_storm_tides_and_wave_buoys_csv() -> None:
    tide_csv = (
        "Tide Data provided @ 11:05hrs on 20-12-2026\n"
        "Site, Seconds, DateTime, Water Level, Prediction, Residual, "
        "Latitude, Longitude\n"
        "whyteislandnx, 1, 2026-12-20 10:50, 1.40, 1.30, 0.10, -27.4017, 153.1574\n"
        "whyteislandnx, 2, 2026-12-20 11:00, -99.9, 1.35, -99.9, -27.4017, 153.1574\n"
        "birkdale, 2, 2026-12-20 11:00, 1.50, 1.40, 0.10, -27.4747, 153.2190\n"
    )
    tide = parse_storm_tides_csv(tide_csv, -27.4698, 153.0251)
    assert tide is not None
    assert tide.site == "whyteislandnx"
    assert tide.water_level == 1.40

    wave_csv = (
        "Wave Data provided @ 11:40hrs on 20-12-2026\n"
        "Site, SiteNumber, Seconds, DateTime, Latitude, Longitude, "
        "Hs, Hmax, Tp, Tz, SST, Direction\n"
        "Brisbane Mk4, 1, 1, 2026-12-20 11:30, -27.4895, 153.6327, "
        "1.15, 1.85, 8.2, 5.4, 24.6, 110\n"
        "Brisbane Mk4, 1, 2, 2026-12-20 11:40, -27.4895, 153.6327, "
        "-99.9, -99.9, -99.9, -99.9, -99.9, -99.9\n"
    )
    wave = parse_wave_buoys_csv(wave_csv, -27.4698, 153.0251)
    assert wave is not None
    assert wave.site == "Brisbane Mk4"
    assert wave.hs == 1.15
    assert wave.sst == 24.6


def _dam_row(source_id: str, name: str, pct: str) -> str:
    return (
        f'<li><a href="/dam-levels#source={source_id}">'
        f'<div class="dam-levels-list__name">{name}</div>'
        f'<div class="dam-levels-list__current-percentage">{pct}</div>'
        "</a></li>"
    )


def test_parse_seqwater_dams_html() -> None:
    html = "\n".join(
        [
            "<ul>",
            _dam_row("1", "Wivenhoe", "101.0%"),
            _dam_row("2", "Somerset", "100.8%"),
            _dam_row("3", "North Pine (Lake Samsonvale)", "89.5%"),
            _dam_row("4", "Leslie Harrison", "100.2%"),
            _dam_row("5", "Enoggera", "96.8%"),
            _dam_row("6", "Gold Creek", "100.1%"),
            _dam_row("7", "Lake Manchester", "80.1%"),
            _dam_row("8", "Hinze", "41.1%"),
            "</ul>",
        ]
    )
    dams = parse_seqwater_dams_html(html)
    assert len(dams) == 7
    assert dams["wivenhoe"].percentage == 101.0
    assert dams["lake_manchester"].source_id == "7"
    assert "hinze" not in dams


def test_parse_nager_and_school_holidays_ics() -> None:
    holidays = parse_nager_holidays(
        [
            {"date": "2026-01-01", "localName": "New Year's Day", "global": True},
            {
                "date": "2026-08-12",
                "localName": "Royal Queensland Show",
                "global": False,
                "counties": ["AU-QLD"],
            },
            {
                "date": "2026-11-03",
                "localName": "Melbourne Cup",
                "global": False,
                "counties": ["AU-VIC"],
            },
        ]
    )
    assert [h.name for h in holidays] == ["New Year's Day", "Royal Queensland Show"]
    assert holidays[0].end_date == date(2026, 1, 2)

    ics = (
        "BEGIN:VCALENDAR\r\n"
        "BEGIN:VEVENT\r\n"
        "SUMMARY:Summer school\r\n"
        "  holidays\r\n"
        "DESCRIPTION:Queensland state\\, schools\r\n"
        "DTSTART;VALUE=DATE:20261212\r\n"
        "DTEND;VALUE=DATE:20270125\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    school = parse_school_holidays_ics(ics)
    assert len(school) == 1
    assert school[0].name == "Summer school holidays"
    assert school[0].start_date == date(2026, 12, 12)
    assert school[0].end_date == date(2027, 1, 25)


def test_parse_nearest_amenities() -> None:
    lat, lon = -27.4698, 153.0251
    wf = parse_nearest_waste_facility(
        [
            {
                "name": "Chandler",
                "address": "728 Tilley Rd",
                "opening_hours": "6.30am - 5.45pm",
                "latitude": -27.5166,
                "longitude": 153.1518,
            }
        ],
        lat,
        lon,
    )
    assert wf is not None and wf.name == "Chandler"

    lib = parse_nearest_library(
        [
            {
                "venue": "Brisbane Square Library",
                "address": "266 George St",
                "open": "Mon-Fri",
                "website": "https://www.brisbane.qld.gov.au/lib",
                "latitude": -27.4706,
                "longitude": 153.0228,
            }
        ],
        lat,
        lon,
    )
    assert lib is not None and lib.name == "Brisbane Square Library"

    pool = parse_nearest_swimming_pool(
        [
            {
                "name": "Musgrave Park Pool",
                "address": "100 Edmonstone St",
                "opening_hours": "5am-7pm",
                "latitude": -27.48,
                "longitude": 153.0168,
            }
        ],
        lat,
        lon,
    )
    assert pool is not None and pool.name == "Musgrave Park Pool"

    dog = parse_nearest_dog_park(
        [
            {
                "park_name": "New Farm Park",
                "suburb": "NEW FARM",
                "fencing": "FULLY FENCED",
                "small_dog_enclosure": "YES",
                "lighting": "YES",
                "lat": -27.4694,
                "long": 153.0518,
            }
        ],
        lat,
        lon,
    )
    assert dog is not None
    assert dog.detail == "Fully Fenced, Small dog enclosure, Lit"

    ferry = parse_nearest_ferry_terminal(
        [
            {
                "description": "Closed Terminal",
                "status": "CLOSED",
                "latitude": -27.4700,
                "longitude": 153.0250,
            },
            {
                "description": "North Quay ferry terminal",
                "status": "ACTIVE",
                "service_type": "CityCat",
                "suburb": "Brisbane City",
                "latitude": -27.4728,
                "longitude": 153.0225,
            },
        ],
        lat,
        lon,
    )
    assert ferry is not None and ferry.name == "North Quay ferry terminal"


def test_parse_storm_tides_prediction_only_fallback() -> None:
    tide_csv = (
        "Site,Seconds,DateTime,Water Level,Prediction,Residual,Latitude,Longitude\n"
        "birkdale,1,2026-12-20 11:00,-99.9,1.25,-99.9,-27.4747,153.2190\n"
    )
    tide = parse_storm_tides_csv(tide_csv, -27.4698, 153.0251)
    assert tide is not None
    assert tide.water_level is None
    assert tide.prediction == 1.25


def test_parse_storm_tides_and_wave_buoys_empty() -> None:
    assert parse_storm_tides_csv("Site,Water Level\n", -27.47, 153.02) is None
    assert parse_wave_buoys_csv("Site,Hs\n", -27.47, 153.02) is None


def test_parse_school_holidays_filters_non_holiday_events() -> None:
    ics = (
        "BEGIN:VCALENDAR\r\n"
        "BEGIN:VEVENT\r\n"
        "SUMMARY:Student Free Day\r\n"
        "DTSTART;VALUE=DATE:20260904\r\n"
        "END:VEVENT\r\n"
        "BEGIN:VEVENT\r\n"
        "SUMMARY:Christmas Day Public Holiday\r\n"
        "DTSTART;VALUE=DATE:20261225\r\n"
        "END:VEVENT\r\n"
        "BEGIN:VEVENT\r\n"
        "SUMMARY:School Holidays\r\n"
        "DTSTART;VALUE=DATE:20260919\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    events = parse_school_holidays_ics(ics)
    assert len(events) == 1
    assert events[0].name == "School Holidays"
    assert events[0].start_date == date(2026, 9, 19)
    assert events[0].end_date == date(2026, 9, 20)


def test_parse_stream_gauge_missing_obs_and_missing_coords() -> None:
    assert parse_stream_gauge_observation({}, None, -27.47, 153.02) is None
    gauge = parse_stream_gauge_observation(
        {
            "sensor_id": "E1000",
            "location_name": "Quiet Creek",
            "latitude": -27.47,
            "longitude": 153.02,
        },
        None,
        -27.47,
        153.02,
    )
    assert gauge is not None
    assert gauge.water_level is None
    assert gauge.is_flood_alert is False
    assert gauge.flood_margin is None


def test_parse_enterococci_empty_and_nt() -> None:
    assert parse_enterococci_nearest([], -27.47, 153.02) is None
    reading = parse_enterococci_nearest(
        [
            {
                "site_no": 2,
                "site_name": "Wynnum",
                "lat": -27.44,
                "long": 153.18,
                "date": "2026-12-07",
                "value": "NT",
            }
        ],
        -27.47,
        153.02,
    )
    assert reading is not None
    assert reading.value is None
    assert reading.health_risk == "Not tested"
    assert classify_enterococci_risk("oops", None) == (None, "Unknown")


def test_parse_planned_road_occupancy_fallback_certificate() -> None:
    items = parse_planned_road_occupancies(
        [
            {
                "road_primary": "RIVER TERRACE",
                "start_date": "2026-12-20",
                "end_date": "2026-12-22",
            }
        ]
    )
    assert items[0].certificate == "RIVER TERRACE_2026-12-20"


def test_parse_bushfire_skips_missing_geometry() -> None:
    assert (
        parse_bushfire_geojson(
            {"features": [{"geometry": None, "properties": {}}]}, -27.47, 153.02, 25.0
        )
        == []
    )


def test_parse_nearest_amenities_empty_lists() -> None:
    assert parse_nearest_waste_facility([], -27.47, 153.02) is None
    assert parse_nearest_library([], -27.47, 153.02) is None
    assert parse_nearest_swimming_pool([], -27.47, 153.02) is None
    assert parse_nearest_dog_park([], -27.47, 153.02) is None
    assert parse_nearest_ferry_terminal([], -27.47, 153.02) is None
