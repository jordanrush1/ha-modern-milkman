"""Async HTTP client and credential store for The Modern Milkman MCP server."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
from typing import Any

import httpx

from .schedule import build_snapshot_projections, day_to_bitmask, parse_iso_date

DEFAULT_BASE_URL = "https://themodernmilkman.co.uk/api"
PAUSE_REASON_SKIP = 5
PAUSE_REASON_HOLIDAY = 10


class ModernMilkmanError(Exception):
    """Base API error."""


class ModernMilkmanAuthError(ModernMilkmanError):
    """Raised when credentials are missing, invalid, or expired."""


class ModernMilkmanRateLimitError(ModernMilkmanError):
    """Raised on HTTP 429 rate limiting."""


def _data_dir() -> Path:
    return Path(os.environ.get("MODERN_MILKMAN_DATA_DIR", "/data"))


def _credentials_path() -> Path:
    return _data_dir() / "credentials.json"


def load_credentials() -> tuple[str, str, str]:
    """Load (username, password, base_url) from env vars or /data/credentials.json."""
    env_user = os.environ.get("MODERN_MILKMAN_USERNAME", "").strip()
    env_pass = os.environ.get("MODERN_MILKMAN_PASSWORD", "")
    env_base = os.environ.get("MODERN_MILKMAN_BASE_URL", DEFAULT_BASE_URL).strip().rstrip("/")
    if env_user and env_pass:
        return env_user, env_pass, env_base

    cred_file = _credentials_path()
    if cred_file.is_file():
        data = json.loads(cred_file.read_text(encoding="utf-8"))
        user = str(data.get("username") or "").strip()
        pw = str(data.get("password") or "")
        base = str(data.get("base_url") or env_base).strip().rstrip("/")
        if user and pw:
            return user, pw, base
    return "", "", env_base


def save_credentials(
    username: str,
    password: str,
    base_url: str = DEFAULT_BASE_URL,
) -> Path:
    """Persist credentials to /data/credentials.json with 0600 permissions."""
    data_dir = _data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(data_dir, 0o700)
    except OSError:
        pass
    path = _credentials_path()
    payload = {
        "username": username.strip(),
        "password": password,
        "base_url": base_url.strip().rstrip("/"),
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)
    return path


class ModernMilkmanMCPClient:
    """Single-flight authenticated httpx client for The Modern Milkman API."""

    def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
        self._auth_lock = asyncio.Lock()
        self._authenticated = False
        self._http = http_client or httpx.AsyncClient(
            timeout=httpx.Timeout(30.0),
            headers={
                "Accept": "application/json",
                "User-Agent": "modern-milkman-mcp/1.0.0",
            },
            follow_redirects=True,
        )

    def _get_config(self) -> tuple[str, str, str]:
        username, password, base_url = load_credentials()
        if not username or not password:
            raise ModernMilkmanAuthError(
                "Modern Milkman credentials are not configured. Set MODERN_MILKMAN_USERNAME / "
                "MODERN_MILKMAN_PASSWORD or call mm_configure_credentials."
            )
        return username, password, base_url

    def _url(self, base_url: str, path: str) -> str:
        return f"{base_url.rstrip('/')}/{path.lstrip('/')}"

    def reset_session(self) -> None:
        """Clear cached auth flag (e.g. after updating credentials)."""
        self._authenticated = False
        try:
            self._http.cookies.clear()
        except Exception:  # noqa: BLE001
            pass

    async def async_login(self) -> None:
        username, password, base_url = self._get_config()
        resp = await self._http.request(
            "POST",
            self._url(base_url, "auth/login"),
            json={"username": username, "password": password},
            headers={"Content-Type": "application/json"},
        )
        if resp.status_code in (400, 401, 403):
            raise ModernMilkmanAuthError("Invalid Modern Milkman username or password")
        if resp.status_code == 429:
            raise ModernMilkmanRateLimitError("Rate limited by Modern Milkman login endpoint")
        if resp.status_code >= 400:
            raise ModernMilkmanError(f"Login failed with HTTP {resp.status_code}")
        self._authenticated = True

    async def _ensure_auth(self, *, force_relogin: bool = False) -> None:
        _, _, base_url = self._get_config()
        async with self._auth_lock:
            if not force_relogin and self._authenticated:
                return
            if self._authenticated and force_relogin:
                refresh_resp = await self._http.request("GET", self._url(base_url, "auth/refresh"))
                if refresh_resp.status_code == 200:
                    return
            await self.async_login()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        allow_statuses: tuple[int, ...] = (200, 201, 204),
    ) -> tuple[int, Any]:
        _, _, base_url = self._get_config()
        await self._ensure_auth(force_relogin=False)
        resp = await self._http.request(
            method,
            self._url(base_url, path),
            json=json_body,
            params=params,
        )
        if resp.status_code == 401:
            await self._ensure_auth(force_relogin=True)
            resp = await self._http.request(
                method,
                self._url(base_url, path),
                json=json_body,
                params=params,
            )
        if resp.status_code == 401:
            self._authenticated = False
            raise ModernMilkmanAuthError("Session expired and could not be refreshed")
        if resp.status_code == 429:
            raise ModernMilkmanRateLimitError(f"Rate limited calling {path}")
        if resp.status_code not in allow_statuses:
            if resp.status_code in (204, 404):
                return resp.status_code, None
            raise ModernMilkmanError(f"API {method} {path} returned HTTP {resp.status_code}")

        if not resp.text:
            return resp.status_code, None
        try:
            return resp.status_code, resp.json()
        except ValueError:
            return resp.status_code, resp.text

    async def _optional_get(self, path: str, *, params: dict[str, str] | None = None) -> Any:
        try:
            status, data = await self._request(
                "GET", path, params=params, allow_statuses=(200, 204, 404)
            )
            return data if status == 200 else None
        except ModernMilkmanAuthError:
            raise
        except ModernMilkmanError:
            return None

    async def fetch_snapshot(
        self,
        *,
        calendar_weeks: int = 8,
        history_days: int = 30,
        cutoff_fallback_time: str = "20:00",
        today: date | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        current_dt = now or datetime.now()
        current_date = today or current_dt.date()

        _, user_state = await self._request("GET", "user/state", allow_statuses=(200,))
        user_state = user_state if isinstance(user_state, dict) else {}
        auth_payload = await self._optional_get("auth")
        auth_payload = auth_payload if isinstance(auth_payload, dict) else None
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

        next_delivery, subscriptions, wastage, cutoff, moved, balance, invoices, parcels, categories = (
            await asyncio.gather(
                self._optional_get("delivery/next"),
                self._optional_get("subscriptions"),
                self._optional_get("user/wastage"),
                self._optional_get("hub/cutoff", params={"hubId": str(hub_id)}) if hub_id is not None else asyncio.sleep(0, result=None),
                self._optional_get(
                    "delivery/moved",
                    params={
                        "fromDate": from_moved.isoformat(),
                        "toDate": to_moved.isoformat(),
                    },
                ),
                self._optional_get(f"invoices/customer-balance-claims/{customer_id}") if customer_id is not None else asyncio.sleep(0, result=None),
                self._optional_get("invoices"),
                self._optional_get("parcels"),
                self._optional_get("category", params={"hubId": str(hub_id)}) if hub_id is not None else self._optional_get("category"),
            )
        )
        previous = (
            await self._optional_get(
                "delivery/previous",
                params={
                    "customerId": str(customer_id),
                    "startDate": (current_date - timedelta(days=history_days)).isoformat(),
                    "endDate": current_date.isoformat(),
                },
            )
            if history_days > 0 and customer_id is not None
            else []
        )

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

        titles, prices = (None, None)
        if product_ids:
            ids = ",".join(str(p) for p in sorted(product_ids))
            titles, prices = await asyncio.gather(
                self._optional_get("products/titles", params={"productIds": ids}),
                self._optional_get("products/price", params={"productIds": ids}),
            )

        return build_snapshot_projections(
            user_state=user_state,
            next_delivery=next_delivery if isinstance(next_delivery, dict) else None,
            subscriptions_payload=subscriptions if isinstance(subscriptions, dict) else None,
            moved_deliveries=moved if isinstance(moved, list) else [],
            previous_deliveries=previous if isinstance(previous, list) else [],
            wastage=wastage if isinstance(wastage, dict) else None,
            cutoff_payload=cutoff if isinstance(cutoff, dict) else None,
            product_titles_payload=titles,
            product_prices_payload=prices,
            balance_payload=balance,
            invoices_payload=invoices if isinstance(invoices, list) else [],
            parcels_payload=parcels,
            auth_payload=auth_payload,
            categories_payload=categories if isinstance(categories, dict) else None,
            today=current_date,
            now=current_dt,
            horizon_weeks=calendar_weeks,
            cutoff_fallback_time=cutoff_fallback_time,
        )

    async def skip_items(
        self,
        skip_date: str,
        subscription_item_ids: list[int],
        *,
        donate: bool = False,
        pause_reason_id: int = PAUSE_REASON_SKIP,
    ) -> dict[str, Any]:
        endpoint = "subscriptions/skip/donate" if donate else "subscriptions/skip"
        payload = {
            "skipDate": skip_date,
            "pauseReasonId": pause_reason_id,
            "subscriptionItemIds": [int(i) for i in subscription_item_ids],
        }
        status, data = await self._request("POST", endpoint, json_body=payload)
        return {"status": status, "endpoint": endpoint, "payload": payload, "response": data}

    async def pause_items(
        self,
        from_date: str,
        to_date: str,
        subscription_item_ids: list[int],
        *,
        donate: bool = False,
        pause_reason_id: int = PAUSE_REASON_HOLIDAY,
    ) -> dict[str, Any]:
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
        status, data = await self._request("POST", endpoint, json_body=payload)
        return {"status": status, "endpoint": endpoint, "payload": payload, "response": data}

    async def resume_day(self, resume_date: str) -> dict[str, Any]:
        payload = {"resumeDate": resume_date}
        status, data = await self._request("POST", "subscriptions/resume/day", json_body=payload)
        return {"status": status, "endpoint": "subscriptions/resume/day", "payload": payload, "response": data}

    async def resume_items(
        self,
        resume_date: str,
        subscription_item_ids: list[int],
    ) -> dict[str, Any]:
        payload = {
            "resumeDate": resume_date,
            "subscriptionItemIds": [int(i) for i in subscription_item_ids],
        }
        status, data = await self._request("POST", "subscriptions/resume", json_body=payload)
        return {"status": status, "endpoint": "subscriptions/resume", "payload": payload, "response": data}

    async def add_item(
        self,
        product_item_id: int,
        delivery_date: str,
        *,
        quantity: int = 1,
        one_time: bool = True,
        frequency_weeks: int = 1,
    ) -> dict[str, Any]:
        parsed = parse_iso_date(delivery_date)
        if parsed is None:
            raise ModernMilkmanError(f"Invalid delivery_date: {delivery_date}")
        qty = max(1, int(quantity))
        if one_time:
            payload: dict[str, Any] = {
                "otoitems": [
                    {
                        "productItemId": int(product_item_id),
                        "date": parsed.isoformat(),
                        "quantity": qty,
                    }
                ]
            }
        else:
            day_mask = 1 << parsed.weekday()
            payload = {
                "wroitems": [
                    {
                        "productItemId": int(product_item_id),
                        "dailyQuantities": [{"day": day_mask, "quantity": qty}],
                        "startDate": parsed.isoformat(),
                    }
                ]
            }
        status, data = await self._request("PUT", "subscriptions", json_body=payload)
        return {"status": status, "endpoint": "subscriptions", "payload": payload, "response": data}

    async def update_subscription_quantity(
        self,
        subscription_item_id: int,
        quantity: int,
        *,
        day: int | str | None = None,
    ) -> dict[str, Any]:
        qty = max(0, int(quantity))
        sub_item_id = int(subscription_item_id)
        _, user_state = await self._request("GET", "user/state", allow_statuses=(200,))
        user_state = user_state if isinstance(user_state, dict) else {}
        customer = user_state.get("customer") or {}
        state_user = customer.get("user") or user_state.get("user") or {}
        customer_id = state_user.get("customerId") or customer.get("customerId")

        subs_payload = await self._optional_get("subscriptions")
        subs_payload = subs_payload if isinstance(subs_payload, dict) else {}
        subscription_id = subs_payload.get("subscriptionId")
        matched_item = None
        for row in (subs_payload.get("subscriptionItems") or []) + (subs_payload.get("redeliveryItems") or []):
            if isinstance(row, dict) and int(row.get("subscriptionItemId") or 0) == sub_item_id:
                matched_item = row
                if row.get("subscriptionId") is not None:
                    subscription_id = row.get("subscriptionId")
                break

        if day is not None:
            mask = day_to_bitmask(day)
            if mask is None:
                raise ModernMilkmanError(f"Invalid weekday: {day}")
            daily_quantities = [{"day": mask, "quantity": qty}]
        else:
            existing_days = []
            if isinstance(matched_item, dict):
                for sched in matched_item.get("quantity") or matched_item.get("subscriptionItemSchedules") or []:
                    if isinstance(sched, dict) and sched.get("day") is not None:
                        existing_days.append(int(sched["day"]))
            daily_quantities = [{"day": d, "quantity": qty} for d in (existing_days or [0])]

        payload: dict[str, Any] = {
            "subscriptionItemId": sub_item_id,
            "dailyQuantities": daily_quantities,
        }
        if customer_id is not None:
            payload["customerId"] = customer_id
        if subscription_id is not None:
            payload["subscriptionId"] = subscription_id

        endpoint = "subscriptions/update"
        status, data = await self._request("POST", endpoint, json_body=payload)
        return {"status": status, "endpoint": endpoint, "payload": payload, "response": data}
