"""Unit tests for Brisbane waste, recycling, green waste, and large item schedules."""

from __future__ import annotations

from datetime import date

from custom_components.brisbane.models import LargeItemSchedule, WasteProperty
from custom_components.brisbane.waste import (
    BIN_GREEN,
    BIN_RED,
    BIN_YELLOW,
    bins_for_date,
    collection_type,
    effective_large_item_dates,
    green_bin_out_tonight,
    large_item_put_out_soon,
    next_collection_date,
    next_green_date,
    next_recycling_date,
    normalise_weekday,
    put_bins_out_tonight,
    recycling_out_tonight,
    this_week_bins,
    upcoming_events,
)


def _sample_property() -> WasteProperty:
    return WasteProperty(
        property_id="900001",
        address="10 EXAMPLE ST SOUTH BRISBANE",
        collection_day="THURSDAY",
        next_red_bin=date(2026, 12, 24),
        next_yellow_bin=date(2026, 12, 31),
        next_green_bin=date(2026, 12, 24),
        large_item_put_out=date(2027, 4, 17),
        large_item_collection=date(2027, 4, 19),
    )


def test_normalise_weekday() -> None:
    assert normalise_weekday(" thursday ") == "THURSDAY"
    assert normalise_weekday("funday") is None
    assert normalise_weekday(None) is None


def test_next_dates_from_anchors() -> None:
    prop = _sample_property()
    assert next_collection_date(prop, date(2026, 12, 20)) == date(2026, 12, 24)
    assert next_collection_date(prop, date(2026, 12, 24)) == date(2026, 12, 24)
    assert next_collection_date(prop, date(2026, 12, 25)) == date(2026, 12, 31)
    assert next_recycling_date(prop, date(2026, 12, 20)) == date(2026, 12, 31)
    assert next_recycling_date(prop, date(2027, 1, 1)) == date(2027, 1, 14)
    assert next_green_date(prop, date(2026, 12, 20)) == date(2026, 12, 24)
    assert next_green_date(prop, date(2026, 12, 25)) == date(2027, 1, 7)


def test_next_collection_steps_back_if_anchor_far_ahead() -> None:
    prop = WasteProperty(
        property_id="900002",
        address="12 EXAMPLE ST",
        next_red_bin=date(2027, 1, 7),
        next_yellow_bin=date(2027, 1, 14),
    )
    assert next_collection_date(prop, date(2026, 12, 20)) == date(2026, 12, 24)
    assert next_recycling_date(prop, date(2026, 12, 20)) == date(2026, 12, 31)


def test_next_collection_falls_back_to_weekday() -> None:
    prop = WasteProperty(
        property_id="900003", address="14 EXAMPLE ST", collection_day="TUESDAY"
    )
    assert next_collection_date(prop, date(2026, 12, 20)) == date(2026, 12, 22)
    assert bins_for_date(prop, date(2026, 12, 22)) == (BIN_RED,)
    assert collection_type(prop, date(2026, 12, 20)) == "General Waste only"


def test_missing_waste_or_green_bin() -> None:
    assert next_collection_date(None, date(2026, 12, 20)) is None
    assert next_recycling_date(None, date(2026, 12, 20)) is None
    assert next_green_date(None, date(2026, 12, 20)) is None
    assert this_week_bins(None, date(2026, 12, 20)) == ()
    assert collection_type(None, date(2026, 12, 20)) == "Unknown"

    no_green = WasteProperty(
        property_id="900004",
        address="16 EXAMPLE ST",
        collection_day="THURSDAY",
        next_red_bin=date(2026, 12, 24),
        next_yellow_bin=date(2026, 12, 24),
        next_green_bin=None,
    )
    assert next_green_date(no_green, date(2026, 12, 20)) is None
    assert bins_for_date(no_green, date(2026, 12, 24)) == (BIN_RED, BIN_YELLOW)
    assert collection_type(no_green, date(2026, 12, 20)) == "Recycling"


def test_put_out_tonight_helpers() -> None:
    prop = _sample_property()
    assert put_bins_out_tonight(prop, date(2026, 12, 23)) is True
    assert green_bin_out_tonight(prop, date(2026, 12, 23)) is True
    assert recycling_out_tonight(prop, date(2026, 12, 23)) is False

    assert put_bins_out_tonight(prop, date(2026, 12, 30)) is True
    assert recycling_out_tonight(prop, date(2026, 12, 30)) is True
    assert green_bin_out_tonight(prop, date(2026, 12, 30)) is False

    assert put_bins_out_tonight(prop, date(2026, 12, 22)) is False


def test_collection_type_variants() -> None:
    prop = _sample_property()
    assert collection_type(prop, date(2026, 12, 20)) == "Green Waste"
    assert collection_type(prop, date(2026, 12, 25)) == "Recycling"

    same_day = WasteProperty(
        property_id="900005",
        address="18 EXAMPLE ST",
        next_red_bin=date(2026, 12, 24),
        next_yellow_bin=date(2026, 12, 24),
        next_green_bin=date(2026, 12, 24),
    )
    assert collection_type(same_day, date(2026, 12, 20)) == "Recycling & Green Waste"


def test_effective_large_item_dates_and_soon_flag() -> None:
    prop = _sample_property()
    suburb_sched = LargeItemSchedule(
        suburb="SOUTH BRISBANE",
        week=10,
        items_out_on_footpath=date(2027, 1, 9),
        date_of_collection=date(2027, 1, 11),
    )
    assert effective_large_item_dates(prop, suburb_sched) == (
        date(2027, 4, 17),
        date(2027, 4, 19),
    )
    assert effective_large_item_dates(None, suburb_sched) == (
        date(2027, 1, 9),
        date(2027, 1, 11),
    )
    assert effective_large_item_dates(None, None) == (None, None)

    assert (
        large_item_put_out_soon(date(2027, 1, 9), date(2027, 1, 11), date(2027, 1, 1))
        is False
    )
    assert (
        large_item_put_out_soon(date(2027, 1, 9), date(2027, 1, 11), date(2027, 1, 2))
        is True
    )
    assert (
        large_item_put_out_soon(date(2027, 1, 9), date(2027, 1, 11), date(2027, 1, 11))
        is True
    )
    assert (
        large_item_put_out_soon(date(2027, 1, 9), date(2027, 1, 11), date(2027, 1, 12))
        is False
    )
    assert large_item_put_out_soon(None, None, date(2027, 1, 1)) is False


def test_upcoming_events_includes_bins_and_large_items() -> None:
    prop = _sample_property()
    events = upcoming_events(prop, None, date(2026, 12, 20), date(2027, 1, 2))
    assert [ev.start_date for ev in events] == [date(2026, 12, 24), date(2026, 12, 31)]
    assert events[0].bins == (BIN_RED, BIN_GREEN)
    assert events[1].bins == (BIN_RED, BIN_YELLOW)

    events_with_li = upcoming_events(
        None,
        LargeItemSchedule(
            suburb="BRISBANE CITY",
            week=21,
            items_out_on_footpath=date(2027, 1, 9),
            date_of_collection=date(2027, 1, 11),
        ),
        date(2027, 1, 1),
        date(2027, 1, 20),
    )
    assert len(events_with_li) == 2
    assert events_with_li[0].kind == "large_item"
    assert events_with_li[0].start_date == date(2027, 1, 9)
    assert events_with_li[1].start_date == date(2027, 1, 11)

    assert upcoming_events(prop, None, date(2026, 12, 25), date(2026, 12, 20)) == []


def test_large_item_put_out_soon_single_bound() -> None:
    assert large_item_put_out_soon(date(2027, 1, 9), None, date(2027, 1, 5)) is True
    assert large_item_put_out_soon(None, date(2027, 1, 11), date(2027, 1, 10)) is True
    assert large_item_put_out_soon(None, date(2027, 1, 11), date(2027, 1, 12)) is False


def test_bins_for_date_non_collection_day_and_none() -> None:
    prop = _sample_property()
    assert bins_for_date(prop, date(2026, 12, 23)) == ()
    assert bins_for_date(None, date(2026, 12, 24)) == ()
