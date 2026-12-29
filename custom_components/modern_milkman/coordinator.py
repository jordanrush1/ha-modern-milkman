"""DataUpdateCoordinator and deduplicated calendar sync for Modern Milkman."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError, ServiceValidationError
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    ModernMilkmanAuthError,
    ModernMilkmanClient,
    ModernMilkmanError,
    ModernMilkmanRateLimitError,
)
from .const import (
    CONF_CALENDAR_WEEKS,
    CONF_CUTOFF_FALLBACK_TIME,
    CONF_EXTERNAL_CALENDAR,
    CONF_HISTORY_DAYS,
    DEFAULT_CALENDAR_WEEKS,
    DEFAULT_CUTOFF_TIME,
    DEFAULT_HISTORY_DAYS,
    DOMAIN,
)
from .schedule import parse_iso_date

_LOGGER = logging.getLogger(__name__)


class ModernMilkmanCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator managing polling, mutations, and optional external calendar sync."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: ModernMilkmanClient,
        scan_interval: int,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=scan_interval),
        )
        self.entry = entry
        self.client = client
        self._calendar_lock = asyncio.Lock()
        self._unsub_calendar_watch: callback | None = None

    @property
    def calendar_weeks(self) -> int:
        return int(self.entry.options.get(CONF_CALENDAR_WEEKS, DEFAULT_CALENDAR_WEEKS))

    @property
    def history_days(self) -> int:
        return int(self.entry.options.get(CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS))

    @property
    def cutoff_fallback_time(self) -> str:
        return str(self.entry.options.get(CONF_CUTOFF_FALLBACK_TIME, DEFAULT_CUTOFF_TIME))

    @property
    def external_calendar(self) -> str:
        return str(
            self.entry.options.get(
                CONF_EXTERNAL_CALENDAR,
                self.entry.data.get(CONF_EXTERNAL_CALENDAR, ""),
            )
            or ""
        ).strip()

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch the latest normalized snapshot from The Modern Milkman API."""
        try:
            snapshot = await self.client.async_fetch_snapshot(
                calendar_weeks=self.calendar_weeks,
                history_days=self.history_days,
                cutoff_fallback_time=self.cutoff_fallback_time,
            )
        except ModernMilkmanAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except ModernMilkmanRateLimitError as err:
            raise UpdateFailed(f"Rate limited: {err}") from err
        except ModernMilkmanError as err:
            raise UpdateFailed(str(err)) from err

        if self.external_calendar:
            self.hass.async_create_task(self._async_sync_external_calendar(snapshot))
        return snapshot

    def async_setup_calendar_watch(self) -> None:
        """Watch external calendar entity availability so startup ordering never logs warnings."""
        cal_id = self.external_calendar
        if not cal_id or self._unsub_calendar_watch is not None:
            return

        @callback
        def _on_cal_state(event: Event) -> None:
            old_state = event.data.get("old_state")
            new_state = event.data.get("new_state")
            if new_state is None or new_state.state == STATE_UNAVAILABLE:
                return
            if old_state is not None and old_state.state != STATE_UNAVAILABLE:
                return
            if self.data:
                self.hass.async_create_task(self._async_sync_external_calendar(self.data))

        self._unsub_calendar_watch = async_track_state_change_event(
            self.hass, [cal_id], _on_cal_state
        )
        self.entry.async_on_unload(self._unsub_calendar_watch)

    async def _async_sync_external_calendar(self, snapshot: dict[str, Any]) -> None:
        """Push upcoming events to a writable local_calendar with strict deduplication."""
        cal_id = self.external_calendar
        if not cal_id:
            return
        state = self.hass.states.get(cal_id)
        if state is None or state.state == STATE_UNAVAILABLE:
            _LOGGER.debug("External calendar %s unavailable; deferring sync", cal_id)
            return

        events = [
            ev
            for ev in (snapshot.get("calendar_events") or [])
            if ev.get("status") != "delivered"
        ]
        if not events:
            return

        async with self._calendar_lock:
            for ev in events:
                start_str = ev.get("start_date")
                ev_date = parse_iso_date(start_str)
                if ev_date is None or ev_date < date.today():
                    continue
                summary = ev.get("summary") or "Milkround"
                description = ev.get("description") or ""
                if await self._event_exists(cal_id, ev_date, summary):
                    continue
                try:
                    await self.hass.services.async_call(
                        "calendar",
                        "create_event",
                        {
                            "entity_id": cal_id,
                            "start_date": ev_date.isoformat(),
                            "end_date": (ev_date + timedelta(days=1)).isoformat(),
                            "summary": summary,
                            "description": description,
                        },
                        blocking=True,
                    )
                except (ServiceValidationError, HomeAssistantError) as err:
                    _LOGGER.warning("Failed to create calendar event in %s: %s", cal_id, err)

    async def _event_exists(self, cal_id: str, target: date, summary: str) -> bool:
        """Return True if an event with the matching summary already exists on target date."""
        try:
            resp = await self.hass.services.async_call(
                "calendar",
                "get_events",
                {
                    "entity_id": cal_id,
                    "start_date_time": f"{target.isoformat()}T00:00:00+00:00",
                    "end_date_time": f"{(target + timedelta(days=1)).isoformat()}T00:00:00+00:00",
                },
                blocking=True,
                return_response=True,
            )
        except (ServiceValidationError, HomeAssistantError):
            return False

        if not isinstance(resp, dict) or cal_id not in resp:
            return False
        existing = resp[cal_id].get("events") or []
        return any(
            isinstance(item, dict) and str(item.get("summary") or "").startswith("Milkround")
            for item in existing
            if summary.startswith("Milkround")
        )

    # ---- Mutations ----

    def _default_item_ids_for_next(self) -> list[int]:
        ids: list[int] = []
        for item in (self.data or {}).get("next_items") or []:
            sub_id = item.get("subscriptionItemId")
            if sub_id is not None:
                ids.append(int(sub_id))
        return ids

    def _default_all_subscription_ids(self) -> list[int]:
        ids: list[int] = []
        for item in (self.data or {}).get("active_subscriptions") or []:
            sub_id = item.get("subscriptionItemId")
            if sub_id is not None:
                ids.append(int(sub_id))
        return ids

    async def async_skip_delivery(
        self,
        *,
        skip_date: str | None = None,
        subscription_item_ids: list[int] | None = None,
        donate: bool = False,
    ) -> dict[str, Any]:
        """Skip one or more items (or the whole next round) and refresh coordinator."""
        target_date = skip_date or (self.data or {}).get("next_delivery_date")
        if not target_date:
            raise HomeAssistantError("No upcoming delivery date available to skip")
        parsed = parse_iso_date(target_date)
        if parsed is None:
            raise HomeAssistantError(f"Invalid skip_date: {target_date}")

        ids = (
            [int(i) for i in subscription_item_ids]
            if subscription_item_ids
            else self._default_item_ids_for_next()
        )
        if not ids:
            raise HomeAssistantError("No subscription items found to skip")
        result = await self.client.async_skip_items(
            parsed.isoformat(), ids, donate=donate
        )
        await self.async_request_refresh()
        return result

    async def async_pause_holiday(
        self,
        *,
        from_date: str,
        to_date: str,
        subscription_item_ids: list[int] | None = None,
        donate: bool = False,
    ) -> dict[str, Any]:
        """Pause active items (or specified IDs) over a date range and refresh."""
        p_from = parse_iso_date(from_date)
        p_to = parse_iso_date(to_date)
        if p_from is None or p_to is None or p_to < p_from:
            raise HomeAssistantError("Invalid pause date range")
        ids = (
            [int(i) for i in subscription_item_ids]
            if subscription_item_ids
            else self._default_all_subscription_ids()
        )
        if not ids:
            raise HomeAssistantError("No active subscription items found to pause")
        result = await self.client.async_pause_items(
            p_from.isoformat(), p_to.isoformat(), ids, donate=donate
        )
        await self.async_request_refresh()
        return result

    async def async_resume_day(self, resume_date: str | None = None) -> dict[str, Any]:
        """Resume all items on a delivery date and refresh."""
        target = resume_date or (self.data or {}).get("next_delivery_date") or date.today().isoformat()
        parsed = parse_iso_date(target)
        if parsed is None:
            raise HomeAssistantError(f"Invalid resume_date: {target}")
        result = await self.client.async_resume_day(parsed.isoformat())
        await self.async_request_refresh()
        return result

    async def async_resume_items(
        self,
        *,
        resume_date: str | None = None,
        subscription_item_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        """Resume specific paused items starting on resume_date and refresh."""
        parsed = parse_iso_date(resume_date) if resume_date else date.today()
        if parsed is None:
            raise HomeAssistantError(f"Invalid resume_date: {resume_date}")
        ids = (
            [int(i) for i in subscription_item_ids]
            if subscription_item_ids
            else self._default_all_subscription_ids()
        )
        if not ids:
            raise HomeAssistantError("No subscription items found to resume")
        result = await self.client.async_resume_items(parsed.isoformat(), ids)
        await self.async_request_refresh()
        return result

    async def async_add_item(
        self,
        *,
        product_item_id: int,
        delivery_date: str | None = None,
        quantity: int = 1,
        one_time: bool = True,
        frequency_weeks: int = 1,
    ) -> dict[str, Any]:
        """Add a one-time or recurring product to a delivery date and refresh."""
        target = delivery_date or (self.data or {}).get("next_delivery_date")
        if not target:
            raise HomeAssistantError("No delivery_date provided or next delivery available")
        parsed = parse_iso_date(target)
        if parsed is None:
            raise HomeAssistantError(f"Invalid delivery_date: {target}")
        result = await self.client.async_add_item(
            int(product_item_id),
            parsed.isoformat(),
            quantity=int(quantity),
            one_time=bool(one_time),
            frequency_weeks=int(frequency_weeks),
        )
        await self.async_request_refresh()
        return result

    async def async_update_quantity(
        self,
        *,
        subscription_item_id: int,
        quantity: int,
        day: int | str | None = None,
    ) -> dict[str, Any]:
        """Update a subscription item's quantity and refresh."""
        result = await self.client.async_update_subscription_quantity(
            int(subscription_item_id),
            int(quantity),
            day=day,
        )
        await self.async_request_refresh()
        return result
