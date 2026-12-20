"""Calendar entities for Brisbane waste, Council events, and QLD holidays."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import BrisbaneConfigEntry, waste
from .const import DEVICE_COMMUNITY, DEVICE_HOLIDAYS, DEVICE_WASTE
from .coordinator import CommunityCoordinator
from .entity import BrisbaneEntity
from .models import CouncilEvent, HolidayEvent

_WASTE_LOOKAHEAD_DAYS = 90
_DEVICE_WASTE_NAME = "Brisbane Waste"
_DEVICE_COMMUNITY_NAME = "Brisbane Community"
_DEVICE_HOLIDAYS_NAME = "Brisbane Holidays"


def _exclusive_end_date(start: date, end: date) -> date:
    """Return an exclusive end date strictly after *start* for HA all-day events."""
    if end > start:
        return end
    return start + timedelta(days=1)


def _holiday_to_calendar_event(holiday: HolidayEvent) -> CalendarEvent:
    """Convert a :class:`HolidayEvent` into a Home Assistant :class:`CalendarEvent`."""
    end = _exclusive_end_date(holiday.start_date, holiday.end_date)
    description = holiday.description.strip()
    if not description and holiday.kind:
        description = f"Queensland {holiday.kind} holiday"
    return CalendarEvent(
        start=holiday.start_date,
        end=end,
        summary=holiday.name,
        description=description or None,
    )


def _council_event_to_calendar_event(event: CouncilEvent) -> CalendarEvent:
    """Convert a :class:`CouncilEvent` to local time with ``end > start``."""
    start = dt_util.as_local(event.start_datetime)
    if event.end_datetime is not None and event.end_datetime > event.start_datetime:
        end = dt_util.as_local(event.end_datetime)
    else:
        end = start + timedelta(hours=1)
    desc_parts = [part for part in (event.description, event.web_link) if part]
    return CalendarEvent(
        start=start,
        end=end,
        summary=event.subject,
        location=event.location,
        description="\n".join(desc_parts) or None,
    )


class BrisbaneWasteCalendar(BrisbaneEntity[CommunityCoordinator], CalendarEntity):
    """Calendar of kerbside red/yellow/green bins and large item collections."""

    _attr_has_entity_name = True
    _attr_translation_key = "waste_calendar"
    _attr_icon = "mdi:trash-can-outline"

    def __init__(self, coordinator: CommunityCoordinator, entry_id: str) -> None:
        """Initialise the waste collection calendar entity."""
        super().__init__(
            coordinator=coordinator,
            entry_id=entry_id,
            group_key=DEVICE_WASTE,
            device_name=_DEVICE_WASTE_NAME,
            unique_suffix="waste_calendar",
        )

    def _build_events(self, start: date, end: date) -> list[CalendarEvent]:
        """Build all-day waste and large item events between *start* and *end*."""
        data = self.coordinator.data
        if data is None:
            return []
        schedule = (
            data.property_profile.large_item_schedule
            if data.property_profile is not None
            else None
        )
        raw_events = waste.upcoming_events(data.waste, schedule, start, end)
        return [
            CalendarEvent(
                start=ev.start_date,
                end=_exclusive_end_date(ev.start_date, ev.end_date),
                summary=ev.summary,
                description=ev.description,
            )
            for ev in raw_events
        ]

    @property
    def event(self) -> CalendarEvent | None:
        """Return today's or the next upcoming waste collection event."""
        today = dt_util.now().date()
        events = self._build_events(
            today, today + timedelta(days=_WASTE_LOOKAHEAD_DAYS)
        )
        return events[0] if events else None

    async def async_get_events(
        self,
        hass: HomeAssistant,
        start_date: datetime,
        end_date: datetime,
    ) -> list[CalendarEvent]:
        """Return waste events within the requested local date range."""
        return self._build_events(
            dt_util.as_local(start_date).date(),
            dt_util.as_local(end_date).date(),
        )


class BrisbaneEventsCalendar(BrisbaneEntity[CommunityCoordinator], CalendarEntity):
    """Calendar of upcoming Brisbane City Council events in local time."""

    _attr_has_entity_name = True
    _attr_translation_key = "events_calendar"
    _attr_icon = "mdi:calendar-text"

    def __init__(self, coordinator: CommunityCoordinator, entry_id: str) -> None:
        """Initialise the Council events calendar entity."""
        super().__init__(
            coordinator=coordinator,
            entry_id=entry_id,
            group_key=DEVICE_COMMUNITY,
            device_name=_DEVICE_COMMUNITY_NAME,
            unique_suffix="events_calendar",
        )

    @property
    def event(self) -> CalendarEvent | None:
        """Return the currently running or next upcoming Council event."""
        data = self.coordinator.data
        if data is None or not data.events:
            return None
        now = dt_util.now()
        for item in data.events:
            cal_ev = _council_event_to_calendar_event(item)
            if isinstance(cal_ev.end, datetime) and cal_ev.end > now:
                return cal_ev
        return None

    async def async_get_events(
        self,
        hass: HomeAssistant,
        start_date: datetime,
        end_date: datetime,
    ) -> list[CalendarEvent]:
        """Return Council events overlapping the requested datetime window."""
        data = self.coordinator.data
        if data is None or not data.events:
            return []
        window_start = dt_util.as_local(start_date)
        window_end = dt_util.as_local(end_date)
        if window_end < window_start:
            return []
        events: list[CalendarEvent] = []
        for item in data.events:
            cal_ev = _council_event_to_calendar_event(item)
            if (
                isinstance(cal_ev.start, datetime)
                and isinstance(cal_ev.end, datetime)
                and cal_ev.end > window_start
                and cal_ev.start <= window_end
            ):
                events.append(cal_ev)
        return events


class BrisbaneHolidaysCalendar(BrisbaneEntity[CommunityCoordinator], CalendarEntity):
    """Calendar of Queensland public holidays and state school holiday periods."""

    _attr_has_entity_name = True
    _attr_translation_key = "holidays_calendar"
    _attr_icon = "mdi:calendar-star"

    def __init__(self, coordinator: CommunityCoordinator, entry_id: str) -> None:
        """Initialise the Queensland holidays calendar entity."""
        super().__init__(
            coordinator=coordinator,
            entry_id=entry_id,
            group_key=DEVICE_HOLIDAYS,
            device_name=_DEVICE_HOLIDAYS_NAME,
            unique_suffix="holidays_calendar",
        )

    def _sorted_holidays(self) -> list[HolidayEvent]:
        """Return all public and school holidays sorted by start date."""
        data = self.coordinator.data
        if data is None:
            return []
        combined = [*data.public_holidays, *data.school_holidays]
        combined.sort(key=lambda ev: (ev.start_date, ev.end_date, ev.name))
        return combined

    @property
    def event(self) -> CalendarEvent | None:
        """Return the currently active or next upcoming Queensland holiday event."""
        today = dt_util.now().date()
        for holiday in self._sorted_holidays():
            end = _exclusive_end_date(holiday.start_date, holiday.end_date)
            if end > today:
                return _holiday_to_calendar_event(holiday)
        return None

    async def async_get_events(
        self,
        hass: HomeAssistant,
        start_date: datetime,
        end_date: datetime,
    ) -> list[CalendarEvent]:
        """Return all holiday events overlapping the requested date range."""
        window_start = dt_util.as_local(start_date).date()
        window_end = dt_util.as_local(end_date).date()
        if window_end < window_start:
            return []

        events: list[CalendarEvent] = []
        for holiday in self._sorted_holidays():
            end = _exclusive_end_date(holiday.start_date, holiday.end_date)
            if end > window_start and holiday.start_date <= window_end:
                events.append(_holiday_to_calendar_event(holiday))
        return events


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BrisbaneConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Brisbane City Council calendar entities from a config entry."""
    coordinator = entry.runtime_data.community
    async_add_entities(
        [
            BrisbaneWasteCalendar(coordinator, entry.entry_id),
            BrisbaneEventsCalendar(coordinator, entry.entry_id),
            BrisbaneHolidaysCalendar(coordinator, entry.entry_id),
        ]
    )
