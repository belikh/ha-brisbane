"""Pure waste, recycling, green waste, and kerbside large item calculations.

Calculations anchor directly on Brisbane City Council's published per-property
``next_red_bin``, ``next_yellow_bin``, and ``next_green_bin`` dates from the
``bin-collection-calendar`` dataset (updated daily). Red bins repeat every
7 days; yellow and green bins repeat every 14 days from their anchor dates.
"""

from __future__ import annotations

from datetime import date, timedelta

from .const import LARGE_ITEM_SOON_DAYS
from .models import LargeItemSchedule, WasteEvent, WasteProperty

BIN_RED = "General Waste (Red)"
BIN_YELLOW = "Recycling (Yellow)"
BIN_GREEN = "Green Waste (Green)"

_WEEKDAY_NAMES: dict[str, int] = {
    "MONDAY": 0,
    "TUESDAY": 1,
    "WEDNESDAY": 2,
    "THURSDAY": 3,
    "FRIDAY": 4,
    "SATURDAY": 5,
    "SUNDAY": 6,
}


def normalise_weekday(bin_day: str | None) -> str | None:
    """Return the upper-cased weekday name, or None if invalid."""
    value = (bin_day or "").strip().upper()
    return value if value in _WEEKDAY_NAMES else None


def _next_recurring(
    anchor: date | None,
    step_days: int,
    on_date: date,
) -> date | None:
    """Return the first date ``>= on_date`` aligned with *anchor* every *step_days*."""
    if anchor is None or step_days <= 0:
        return None
    delta = (on_date - anchor).days
    if delta <= 0:
        # Step backwards if anchor is more than one full cycle ahead.
        steps_back = (-delta) // step_days
        return anchor - timedelta(days=steps_back * step_days)
    remainder = delta % step_days
    if remainder == 0:
        return on_date
    return on_date + timedelta(days=step_days - remainder)


def _matches_cycle(anchor: date | None, step_days: int, on_date: date) -> bool:
    """Return True if *on_date* falls on the recurring cycle anchored at *anchor*."""
    if anchor is None or step_days <= 0:
        return False
    return (on_date - anchor).days % step_days == 0


def next_collection_date(
    waste: WasteProperty | None,
    today: date,
) -> date | None:
    """Return the next general waste (red bin) collection date on or after *today*."""
    if waste is None:
        return None
    if waste.next_red_bin is not None:
        return _next_recurring(waste.next_red_bin, 7, today)
    weekday = normalise_weekday(waste.collection_day)
    if weekday is None:
        return None
    delta = (_WEEKDAY_NAMES[weekday] - today.weekday()) % 7
    return today + timedelta(days=delta)


def next_recycling_date(
    waste: WasteProperty | None,
    today: date,
) -> date | None:
    """Return the next yellow-lid recycling collection date on or after *today*."""
    if waste is None:
        return None
    return _next_recurring(waste.next_yellow_bin, 14, today)


def next_green_date(
    waste: WasteProperty | None,
    today: date,
) -> date | None:
    """Return the next green-lid garden organics collection date on or after *today*."""
    if waste is None:
        return None
    return _next_recurring(waste.next_green_bin, 14, today)


def bins_for_date(waste: WasteProperty | None, on_date: date) -> tuple[str, ...]:
    """Return the tuple of bins collected on *on_date* (empty if no pickup)."""
    if waste is None:
        return ()
    bins: list[str] = []
    if waste.next_red_bin is not None:
        if _matches_cycle(waste.next_red_bin, 7, on_date):
            bins.append(BIN_RED)
    else:
        weekday = normalise_weekday(waste.collection_day)
        if weekday is not None and on_date.weekday() == _WEEKDAY_NAMES[weekday]:
            bins.append(BIN_RED)
    if _matches_cycle(waste.next_yellow_bin, 14, on_date):
        bins.append(BIN_YELLOW)
    if _matches_cycle(waste.next_green_bin, 14, on_date):
        bins.append(BIN_GREEN)
    return tuple(bins)


def this_week_bins(waste: WasteProperty | None, today: date) -> tuple[str, ...]:
    """Return the bins due on the next upcoming collection day from *today*."""
    if waste is None:
        return ()
    candidates = [
        d
        for d in (
            next_collection_date(waste, today),
            next_recycling_date(waste, today),
            next_green_date(waste, today),
        )
        if d is not None
    ]
    if not candidates:
        return ()
    return bins_for_date(waste, min(candidates))


def put_bins_out_tonight(waste: WasteProperty | None, today: date) -> bool:
    """Return True if any bin is due for collection tomorrow."""
    return bool(bins_for_date(waste, today + timedelta(days=1)))


def recycling_out_tonight(waste: WasteProperty | None, today: date) -> bool:
    """Return True if the yellow recycling bin is due for collection tomorrow."""
    return BIN_YELLOW in bins_for_date(waste, today + timedelta(days=1))


def green_bin_out_tonight(waste: WasteProperty | None, today: date) -> bool:
    """Return True if the green waste bin is due for collection tomorrow."""
    return BIN_GREEN in bins_for_date(waste, today + timedelta(days=1))


def effective_large_item_dates(
    waste: WasteProperty | None,
    schedule: LargeItemSchedule | None,
) -> tuple[date | None, date | None]:
    """Return ``(put_out_date, collection_date)`` preferring property data."""
    if waste is not None and (
        waste.large_item_put_out is not None or waste.large_item_collection is not None
    ):
        return (waste.large_item_put_out, waste.large_item_collection)
    if schedule is not None:
        return (schedule.items_out_on_footpath, schedule.date_of_collection)
    return (None, None)


def large_item_put_out_soon(
    put_out: date | None,
    collection: date | None,
    today: date,
    within_days: int = LARGE_ITEM_SOON_DAYS,
) -> bool:
    """Return True when kerbside large item put-out is within *within_days* or active.

    Remains True from ``put_out - within_days`` up to (but not after) the
    ``collection`` date itself.
    """
    if put_out is None and collection is None:
        return False
    start = put_out if put_out is not None else collection
    end = collection if collection is not None else put_out
    assert start is not None and end is not None
    if today > end:
        return False
    return (start - today).days <= within_days


def collection_type(waste: WasteProperty | None, today: date) -> str:
    """Return a concise label for the next collection."""
    bins = this_week_bins(waste, today)
    if not bins:
        return "Unknown"
    has_yellow = BIN_YELLOW in bins
    has_green = BIN_GREEN in bins
    if has_yellow and has_green:
        return "Recycling & Green Waste"
    if has_yellow:
        return "Recycling"
    if has_green:
        return "Green Waste"
    return "General Waste only"


def upcoming_events(
    waste: WasteProperty | None,
    schedule: LargeItemSchedule | None,
    start: date,
    end: date,
) -> list[WasteEvent]:
    """Return bin and kerbside large item events between *start* and *end* inclusive."""
    if end < start:
        return []
    events: list[WasteEvent] = []
    if waste is not None:
        cursor = start
        while cursor <= end:
            bins = bins_for_date(waste, cursor)
            if bins:
                summary = " & ".join(bins)
                events.append(
                    WasteEvent(
                        start_date=cursor,
                        end_date=cursor + timedelta(days=1),
                        summary=summary,
                        description=(
                            f"Brisbane City Council kerbside collection: "
                            f"{', '.join(bins)}."
                        ),
                        bins=bins,
                        kind="bin",
                    )
                )
            cursor += timedelta(days=1)

    put_out, collection = effective_large_item_dates(waste, schedule)
    if put_out is not None and start <= put_out <= end:
        events.append(
            WasteEvent(
                start_date=put_out,
                end_date=put_out + timedelta(days=1),
                summary="Kerbside large items out on footpath",
                description=(
                    "Earliest date to place kerbside large items on the footpath."
                ),
                kind="large_item",
            )
        )
    if collection is not None and start <= collection <= end:
        events.append(
            WasteEvent(
                start_date=collection,
                end_date=collection + timedelta(days=1),
                summary="Kerbside large item collection week",
                description=(
                    "Brisbane City Council kerbside large item collection week begins."
                ),
                kind="large_item",
            )
        )

    events.sort(key=lambda ev: (ev.start_date, ev.kind, ev.summary))
    return events
