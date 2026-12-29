"""Calendar platform for Modern Milkman with live multi-week schedule projection."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ModernMilkmanConfigEntry
from .coordinator import ModernMilkmanCoordinator
from .entity import ModernMilkmanEntity
from .schedule import parse_iso_date


def _to_calendar_event(raw: dict[str, Any]) -> CalendarEvent | None:
    start_d = parse_iso_date(raw.get("start_date"))
    if start_d is None:
        return None
    # Home Assistant all-day CalendarEvent uses exclusive end date (start + 1 day).
    return CalendarEvent(
        start=start_d,
        end=start_d + timedelta(days=1),
        summary=str(raw.get("summary") or "Milkround"),
        description=str(raw.get("description") or ""),
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ModernMilkmanConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Modern Milkman calendar entity."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities([ModernMilkmanCalendarEntity(coordinator)])


class ModernMilkmanCalendarEntity(ModernMilkmanEntity, CalendarEntity):
    """Live calendar entity showing past, next, and projected recurring milkrounds."""

    _attr_translation_key = "deliveries"

    def __init__(self, coordinator: ModernMilkmanCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_deliveries"

    def _events(self) -> list[dict[str, Any]]:
        data = self.coordinator.data
        if not data:
            return []
        events = data.get("calendar_events") or []
        return [ev for ev in events if isinstance(ev, dict)]

    @property
    def event(self) -> CalendarEvent | None:
        """Return the next active upcoming delivery event (always read live)."""
        today = date.today()
        for raw in self._events():
            ev_date = parse_iso_date(raw.get("start_date"))
            if ev_date is None or ev_date < today:
                continue
            if raw.get("status") in ("paused", "donated", "delivered"):
                continue
            return _to_calendar_event(raw)
        return None

    async def async_get_events(
        self,
        hass: HomeAssistant,
        start_date: datetime,
        end_date: datetime,
    ) -> list[CalendarEvent]:
        """Return all delivery events within [start_date, end_date]."""
        window_start = start_date.date() if isinstance(start_date, datetime) else start_date
        window_end = end_date.date() if isinstance(end_date, datetime) else end_date
        results: list[CalendarEvent] = []
        for raw in self._events():
            cal_event = _to_calendar_event(raw)
            if cal_event is None:
                continue
            # Overlap check for all-day event [start, end)
            if cal_event.end > window_start and cal_event.start <= window_end:
                results.append(cal_event)
        return results
