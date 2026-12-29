"""Async API client for The Modern Milkman using a dedicated aiohttp session."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
import logging
from typing import Any

import aiohttp

from .const import (
    DEFAULT_BASE_URL,
    DEFAULT_CALENDAR_WEEKS,
    DEFAULT_CUTOFF_TIME,
    DEFAULT_HISTORY_DAYS,
    DEFAULT_TIMEOUT,
    PAUSE_REASON_HOLIDAY,
    PAUSE_REASON_SKIP,
)
from .schedule import build_snapshot_projections, day_to_bitmask, parse_iso_date

_LOGGER = logging.getLogger(__name__)


class ModernMilkmanError(Exception):
    """Base exception for Modern Milkman API errors."""


class ModernMilkmanAuthError(ModernMilkmanError):
    """Raised when credentials are rejected or session cannot be refreshed."""


class ModernMilkmanRateLimitError(ModernMilkmanError):
    """Raised on HTTP 429 rate limits."""


class ModernMilkmanConnectionError(ModernMilkmanError):
    """Raised on network or unexpected server errors."""


class ModernMilkmanClient:
    """Dedicated-session async HTTP client for The Modern Milkman web API."""

    def __init__(
        self,
        username: str,
        password: str,
        base_url: str = DEFAULT_BASE_URL,
        timeout: int = DEFAULT_TIMEOUT,
        session: aiohttp.ClientSession | None = None,
    ) -> None:
        self._username = username.strip()
        self._password = password
        self._base_url = base_url.rstrip("/")
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._owns_session = session is None
        self._session = session or aiohttp.ClientSession(
            cookie_jar=aiohttp.CookieJar(),
            timeout=self._timeout,
            headers={
                "Accept": "application/json",
                "User-Agent": "ha-modern-milkman/1.0.0",
            },
        )
        self._auth_lock = asyncio.Lock()
        self._authenticated = False

    async def async_close(self) -> None:
        """Close the dedicated HTTP session if owned by this client."""
        if self._owns_session and not self._session.closed:
            await self._session.close()

    def _url(self, path: str) -> str:
        return f"{self._base_url}/{path.lstrip('/')}"

    async def _raw_request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
    ) -> tuple[int, Any]:
        """Execute a single HTTP request and decode JSON if available."""
        kwargs: dict[str, Any] = {}
        if json_body is not None:
            kwargs["json"] = json_body
            kwargs["headers"] = {"Content-Type": "application/json"}
        if params is not None:
            kwargs["params"] = params

        try:
            async with self._session.request(
                method,
                self._url(path),
                **kwargs,
            ) as resp:
                status = resp.status
                text = await resp.text()
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise ModernMilkmanConnectionError(f"Network error calling {path}: {err}") from err

        data: Any = None
        if text:
            try:
                import json

                data = json.loads(text)
            except ValueError:
                data = text
        return status, data

    async def async_login(self) -> None:
        """Authenticate with username and password to populate the session cookie jar."""
        status, data = await self._raw_request(
            "POST",
            "auth/login",
            json_body={"username": self._username, "password": self._password},
        )
        if status in (400, 401, 403):
            msg = data.get("error") if isinstance(data, dict) else "Invalid credentials"
            raise ModernMilkmanAuthError(str(msg or "Invalid credentials"))
        if status == 429:
            raise ModernMilkmanRateLimitError("Rate limited by Modern Milkman login endpoint")
        if status >= 400:
            raise ModernMilkmanConnectionError(f"Login failed with HTTP {status}")
        self._authenticated = True

    async def _async_ensure_auth(self, *, force_relogin: bool = False) -> None:
        """Single-flight session refresh or login."""
        async with self._auth_lock:
            if not force_relogin and self._authenticated:
                return
            if self._authenticated and force_relogin:
                status, _ = await self._raw_request("GET", "auth/refresh")
                if status == 200:
                    return
            await self.async_login()

    async def _async_request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        allow_statuses: tuple[int, ...] = (200, 201, 204),
    ) -> tuple[int, Any]:
        """Perform an authenticated request with single refresh/relogin retry on 401."""
        await self._async_ensure_auth(force_relogin=False)
        status, data = await self._raw_request(
            method, path, json_body=json_body, params=params
        )
        if status == 401:
            await self._async_ensure_auth(force_relogin=True)
            status, data = await self._raw_request(
                method, path, json_body=json_body, params=params
            )
        if status == 401:
            self._authenticated = False
            raise ModernMilkmanAuthError("Authentication expired and could not be refreshed")
        if status == 429:
            raise ModernMilkmanRateLimitError(f"Rate limited calling {path}")
        if status not in allow_statuses:
            if status in (204, 404):
                return status, None
            raise ModernMilkmanConnectionError(f"API {method} {path} returned HTTP {status}")
        return status, data

    async def _async_optional_get(
        self,
        path: str,
        *,
        params: dict[str, str] | None = None,
    ) -> Any:
        """Fetch an optional/enrichment endpoint, degrading to None on non-auth errors."""
        try:
            status, data = await self._async_request(
                "GET",
                path,
                params=params,
                allow_statuses=(200, 204, 404),
            )
            return data if status == 200 else None
        except ModernMilkmanAuthError:
            raise
        except ModernMilkmanError as err:
            _LOGGER.debug("Optional endpoint %s unavailable: %s", path, err)
            return None

    # ---- Read endpoints ----

    async def async_get_auth(self) -> dict[str, Any] | None:
        _, data = await self._async_request("GET", "auth", allow_statuses=(200, 204, 404))
        return data if isinstance(data, dict) else None

    async def async_get_user_state(self) -> dict[str, Any]:
        status, data = await self._async_request("GET", "user/state", allow_statuses=(200,))
        if status != 200 or not isinstance(data, dict):
            raise ModernMilkmanConnectionError("Unexpected response from user/state")
        return data

    async def async_get_next_delivery(self) -> dict[str, Any] | None:
        status, data = await self._async_request(
            "GET", "delivery/next", allow_statuses=(200, 204, 404)
        )
        return data if status == 200 and isinstance(data, dict) else None

    async def async_get_subscriptions(self) -> dict[str, Any] | None:
        data = await self._async_optional_get("subscriptions")
        return data if isinstance(data, dict) else None

    async def async_get_wastage(self) -> dict[str, Any] | None:
        data = await self._async_optional_get("user/wastage")
        return data if isinstance(data, dict) else None

    async def async_get_hub_cutoff(self, hub_id: Any) -> dict[str, Any] | None:
        if hub_id is None:
            return None
        data = await self._async_optional_get("hub/cutoff", params={"hubId": str(hub_id)})
        return data if isinstance(data, dict) else None

    async def async_get_moved_deliveries(
        self, from_date: date, to_date: date
    ) -> list[dict[str, Any]]:
        data = await self._async_optional_get(
            "delivery/moved",
            params={
                "fromDate": from_date.isoformat(),
                "toDate": to_date.isoformat(),
            },
        )
        return data if isinstance(data, list) else []

    async def async_get_previous_deliveries(
        self, customer_id: Any, start_date: date, end_date: date
    ) -> list[dict[str, Any]]:
        if customer_id is None:
            return []
        data = await self._async_optional_get(
            "delivery/previous",
            params={
                "customerId": str(customer_id),
                "startDate": start_date.isoformat(),
                "endDate": end_date.isoformat(),
            },
        )
        return data if isinstance(data, list) else []

    async def async_get_product_titles(self, product_ids: list[int]) -> Any:
        if not product_ids:
            return None
        ids = ",".join(str(pid) for pid in sorted(set(product_ids)))
        return await self._async_optional_get("products/titles", params={"productIds": ids})

    async def async_get_product_prices(self, product_ids: list[int]) -> Any:
        if not product_ids:
            return None
        ids = ",".join(str(pid) for pid in sorted(set(product_ids)))
        return await self._async_optional_get("products/price", params={"productIds": ids})

    async def async_get_account_balance(self, customer_id: Any) -> Any:
        if customer_id is None:
            return None
        return await self._async_optional_get(f"invoices/customer-balance-claims/{customer_id}")

    async def async_get_invoices(self) -> list[Any]:
        data = await self._async_optional_get("invoices")
        return data if isinstance(data, list) else []

    async def async_get_categories(self, hub_id: Any = None) -> dict[str, Any] | None:
        params = {"hubId": str(hub_id)} if hub_id is not None else None
        data = await self._async_optional_get("category", params=params)
        return data if isinstance(data, dict) else None

    async def async_get_parcels(self) -> Any:
        return await self._async_optional_get("parcels")

    async def async_fetch_snapshot(
        self,
        *,
        calendar_weeks: int = DEFAULT_CALENDAR_WEEKS,
        history_days: int = DEFAULT_HISTORY_DAYS,
        cutoff_fallback_time: str = DEFAULT_CUTOFF_TIME,
        today: date | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Fetch all Modern Milkman data and build a normalized snapshot."""
        current_dt = now or datetime.now()
        current_date = today or current_dt.date()

        user_state, auth_payload = await asyncio.gather(
            self.async_get_user_state(),
            self.async_get_auth(),
        )
        customer = user_state.get("customer") or {}
        state_user = customer.get("user") or user_state.get("user") or {}
        auth_user = (auth_payload or {}).get("user") or {}
        customer_id = (
            auth_user.get("customerId")
            or state_user.get("customerId")
            or customer.get("customerId")
        )
        hub_id = (
            auth_user.get("hubId")
            or state_user.get("hubId")
            or customer.get("hubId")
        )

        from_moved = current_date - timedelta(days=7)
        to_moved = current_date + timedelta(days=max(7, calendar_weeks * 7) + 14)

        coros = [
            self.async_get_next_delivery(),
            self.async_get_subscriptions(),
            self.async_get_wastage(),
            self.async_get_hub_cutoff(hub_id),
            self.async_get_moved_deliveries(from_moved, to_moved),
            self.async_get_account_balance(customer_id),
            self.async_get_invoices(),
            self.async_get_parcels(),
            self.async_get_categories(hub_id),
        ]
        if history_days > 0 and customer_id is not None:
            coros.append(
                self.async_get_previous_deliveries(
                    customer_id,
                    current_date - timedelta(days=history_days),
                    current_date,
                )
            )
            (
                next_delivery,
                subscriptions,
                wastage,
                cutoff,
                moved,
                balance,
                invoices,
                parcels,
                categories,
                previous,
            ) = await asyncio.gather(*coros)
        else:
            (
                next_delivery,
                subscriptions,
                wastage,
                cutoff,
                moved,
                balance,
                invoices,
                parcels,
                categories,
            ) = await asyncio.gather(*coros)
            previous = []

        # Collect all referenced productItemIds for title & price enrichment
        product_ids: set[int] = set()
        for src in (
            (next_delivery or {}).get("items") or [],
            (subscriptions or {}).get("subscriptionItems") or [],
            (subscriptions or {}).get("redeliveryItems") or [],
        ):
            for row in src:
                if not isinstance(row, dict):
                    continue
                pid = row.get("productItemId") or row.get("productId")
                if isinstance(pid, int):
                    product_ids.add(pid)
                elif isinstance(pid, str) and pid.isdigit():
                    product_ids.add(int(pid))
        for prev in previous or []:
            if not isinstance(prev, dict):
                continue
            for oi in prev.get("orderItems") or []:
                if not isinstance(oi, dict):
                    continue
                pid = oi.get("productItemId") or oi.get("productId")
                if isinstance(pid, int):
                    product_ids.add(pid)

        titles, prices = await asyncio.gather(
            self.async_get_product_titles(sorted(product_ids)),
            self.async_get_product_prices(sorted(product_ids)),
        )

        return build_snapshot_projections(
            user_state=user_state,
            next_delivery=next_delivery,
            subscriptions_payload=subscriptions,
            moved_deliveries=moved,
            previous_deliveries=previous,
            wastage=wastage,
            cutoff_payload=cutoff,
            product_titles_payload=titles,
            product_prices_payload=prices,
            balance_payload=balance,
            invoices_payload=invoices,
            parcels_payload=parcels,
            auth_payload=auth_payload,
            categories_payload=categories,
            today=current_date,
            now=current_dt,
            horizon_weeks=calendar_weeks,
            cutoff_fallback_time=cutoff_fallback_time,
        )

    # ---- Write endpoints ----

    async def async_skip_items(
        self,
        skip_date: str,
        subscription_item_ids: list[int],
        *,
        donate: bool = False,
        pause_reason_id: int = PAUSE_REASON_SKIP,
    ) -> dict[str, Any]:
        """Skip (or skip & donate) subscription items for a specific YYYY-MM-DD date."""
        if not subscription_item_ids:
            raise ModernMilkmanError("No subscription item IDs supplied to skip")
        endpoint = "subscriptions/skip/donate" if donate else "subscriptions/skip"
        payload = {
            "skipDate": skip_date,
            "pauseReasonId": pause_reason_id,
            "subscriptionItemIds": [int(i) for i in subscription_item_ids],
        }
        status, data = await self._async_request("POST", endpoint, json_body=payload)
        return {"status": status, "endpoint": endpoint, "payload": payload, "response": data}

    async def async_pause_items(
        self,
        from_date: str,
        to_date: str,
        subscription_item_ids: list[int],
        *,
        donate: bool = False,
        pause_reason_id: int = PAUSE_REASON_HOLIDAY,
    ) -> dict[str, Any]:
        """Pause (or pause & donate) subscription items over an inclusive date range."""
        if not subscription_item_ids:
            raise ModernMilkmanError("No subscription item IDs supplied to pause")
        endpoint = "subscriptions/pause/donate" if donate else "subscriptions/pause"
        payload = {
            "pauseItems": [
                {
                    "subscriptionItemId": int(item_id),
                    "fromDate": from_date,
                    "toDate": to_date,
                    "pauseReasonId": pause_reason_id,
                }
                for item_id in subscription_item_ids
            ]
        }
        status, data = await self._async_request("POST", endpoint, json_body=payload)
        return {"status": status, "endpoint": endpoint, "payload": payload, "response": data}

    async def async_resume_items(
        self,
        resume_date: str,
        subscription_item_ids: list[int],
    ) -> dict[str, Any]:
        """Resume paused subscription items starting from resume_date (YYYY-MM-DD)."""
        if not subscription_item_ids:
            raise ModernMilkmanError("No subscription item IDs supplied to resume")
        payload = {
            "resumeDate": resume_date,
            "subscriptionItemIds": [int(i) for i in subscription_item_ids],
        }
        status, data = await self._async_request(
            "POST", "subscriptions/resume", json_body=payload
        )
        return {
            "status": status,
            "endpoint": "subscriptions/resume",
            "payload": payload,
            "response": data,
        }

    async def async_resume_day(self, resume_date: str) -> dict[str, Any]:
        """Resume all paused items for a specific delivery date (YYYY-MM-DD)."""
        payload = {"resumeDate": resume_date}
        status, data = await self._async_request(
            "POST", "subscriptions/resume/day", json_body=payload
        )
        return {
            "status": status,
            "endpoint": "subscriptions/resume/day",
            "payload": payload,
            "response": data,
        }

    async def async_add_item(
        self,
        product_item_id: int,
        delivery_date: str,
        *,
        quantity: int = 1,
        one_time: bool = True,
        frequency_weeks: int = 1,
    ) -> dict[str, Any]:
        """Add a one-time or recurring product to a delivery date."""
        parsed = parse_iso_date(delivery_date)
        if parsed is None:
            raise ModernMilkmanError(f"Invalid delivery_date: {delivery_date}")
        qty = max(1, int(quantity))
        day_mask = 1 << parsed.weekday()
        payload: dict[str, Any] = {
            "productItemId": int(product_item_id),
            "quantity": qty,
            "isOneTime": bool(one_time),
            "subscriptionItemSchedules": [
                {
                    "day": day_mask,
                    "quantity": qty,
                    "frequencyWeeks": max(1, int(frequency_weeks)),
                    "startDate": parsed.isoformat(),
                }
            ],
        }
        status, data = await self._async_request("POST", "subscriptions", json_body=payload)
        return {
            "status": status,
            "endpoint": "subscriptions",
            "payload": payload,
            "response": data,
        }

    async def async_update_subscription_quantity(
        self,
        subscription_item_id: int,
        quantity: int,
        *,
        day: int | str | None = None,
    ) -> dict[str, Any]:
        """Update quantity on an existing subscription item (optionally for a specific weekday)."""
        qty = max(0, int(quantity))
        payload: dict[str, Any] = {
            "subscriptionItemId": int(subscription_item_id),
            "quantity": qty,
        }
        if day is not None:
            mask = day_to_bitmask(day)
            if mask is None:
                raise ModernMilkmanError(f"Invalid weekday: {day}")
            payload["day"] = mask
        endpoint = f"subscriptions/{int(subscription_item_id)}"
        status, data = await self._async_request("PUT", endpoint, json_body=payload)
        return {
            "status": status,
            "endpoint": endpoint,
            "payload": payload,
            "response": data,
        }
