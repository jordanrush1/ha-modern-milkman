"""Pure-Python schedule projection and enrichment helpers for The Modern Milkman.

Has zero Home Assistant imports so it can be shared and tested directly with stdlib unittest.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

DAY_BITMASK: dict[str, int] = {
    "monday": 1,
    "tuesday": 2,
    "wednesday": 4,
    "thursday": 8,
    "friday": 16,
    "saturday": 32,
    "sunday": 64,
}
BITMASK_TO_DAY: dict[int, str] = {
    1: "Monday",
    2: "Tuesday",
    4: "Wednesday",
    8: "Thursday",
    16: "Friday",
    32: "Saturday",
    64: "Sunday",
}
_ORDERED_MASKS = (1, 2, 4, 8, 16, 32, 64)
_SHORT_DAY_MAP: dict[str, int] = {
    "mon": 1,
    "tue": 2,
    "wed": 4,
    "thu": 8,
    "fri": 16,
    "sat": 32,
    "sun": 64,
}


def parse_iso_date(raw: Any) -> date | None:
    """Parse an ISO date or datetime string into a date, returning None on failure."""
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    if not raw or not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    if len(text) >= 10:
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def monday_of(d: date) -> date:
    """Return the Monday of the ISO week containing date d."""
    return d - timedelta(days=d.weekday())


def matches_cadence(
    target_date: date,
    frequency_weeks: int | None,
    cadence_anchor: Any,
) -> bool:
    """Return True if target_date aligns with the recurring weekly cadence.

    Mirrors The Modern Milkman's frontend cadence helper:
    - If frequencyWeeks <= 1 or cadenceAnchor is absent, every matching weekday runs.
    - Otherwise compare Monday-of-week delta against cadenceAnchor.
    """
    try:
        freq = int(frequency_weeks or 1)
    except (TypeError, ValueError):
        freq = 1
    if freq <= 1:
        return True
    anchor = parse_iso_date(cadence_anchor)
    if anchor is None:
        return True
    delta_days = (monday_of(target_date) - monday_of(anchor)).days
    weeks = round(delta_days / 7)
    return weeks >= 0 and (weeks % freq) == 0


def day_to_bitmask(raw_day: Any) -> int | None:
    """Convert an API day value (bitmask int or weekday string) to its bitmask int."""
    if isinstance(raw_day, bool):
        return None
    if isinstance(raw_day, int):
        return raw_day if raw_day in BITMASK_TO_DAY else None
    if isinstance(raw_day, str):
        stripped = raw_day.strip()
        if stripped.isdigit():
            val = int(stripped)
            return val if val in BITMASK_TO_DAY else None
        lower = stripped.lower()
        if lower in DAY_BITMASK:
            return DAY_BITMASK[lower]
        if len(lower) >= 3 and lower[:3] in _SHORT_DAY_MAP:
            return _SHORT_DAY_MAP[lower[:3]]
    return None


def decode_available_days(bitmask: Any) -> list[str]:
    """Decode an availableDays bitmask into ordered weekday names."""
    try:
        mask = int(bitmask or 0)
    except (TypeError, ValueError):
        return []
    return [BITMASK_TO_DAY[m] for m in _ORDERED_MASKS if (mask & m) == m]


def pause_info_for_date(
    sub_item: dict[str, Any], target_date: date
) -> tuple[bool, bool]:
    """Return (is_paused, is_donated) for a subscription item on target_date."""
    pause_details = sub_item.get("pauseDetails") or []
    for pd in pause_details:
        if not isinstance(pd, dict):
            continue
        start = parse_iso_date(pd.get("fromDate"))
        end = parse_iso_date(pd.get("toDate"))
        if start and end and start <= target_date <= end:
            return True, bool(pd.get("isDonated", False))
        if start and not end and target_date == start:
            return True, bool(pd.get("isDonated", False))

    if sub_item.get("paused"):
        p_start = parse_iso_date(sub_item.get("pauseStartDate"))
        p_end = parse_iso_date(sub_item.get("pauseEndDate"))
        if p_start and p_end and p_start <= target_date <= p_end:
            return True, False
    return False, False


def _is_item_cancelled(sub_item: dict[str, Any]) -> bool:
    """Return True if a subscription item is cancelled."""
    if sub_item.get("isCancelled") is True:
        return True
    state = sub_item.get("state")
    if isinstance(state, str) and "cancel" in state.lower():
        return True
    return False


def _safe_float(value: Any) -> float | None:
    """Parse a numeric price value to float, or None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, dict):
        for key in ("price", "amount", "unitPrice", "currentPrice", "gbp"):
            if key in value:
                return _safe_float(value[key])
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_int(value: Any, default: int = 1) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _build_title_map(titles_payload: Any, categories_payload: Any = None) -> dict[int, str]:
    result: dict[int, str] = {}
    rows: list[Any] = []
    if isinstance(titles_payload, dict):
        rows = titles_payload.get("products") or []
    elif isinstance(titles_payload, list):
        rows = titles_payload
    for row in rows:
        if not isinstance(row, dict):
            continue
        pid = row.get("productItemId")
        if pid is None:
            pid = row.get("productId")
        name = row.get("title") or row.get("name") or row.get("productName")
        if pid is not None and name:
            try:
                result[int(pid)] = str(name)
            except (TypeError, ValueError):
                continue

    if isinstance(categories_payload, dict):
        for cat in categories_payload.get("categories") or []:
            if not isinstance(cat, dict):
                continue
            for prod in cat.get("products") or []:
                if not isinstance(prod, dict):
                    continue
                name = prod.get("title") or prod.get("name") or prod.get("productName")
                if not name:
                    continue
                for key in ("productItemId", "productId", "id"):
                    pid = prod.get(key)
                    if pid is None:
                        continue
                    try:
                        result.setdefault(int(pid), str(name))
                    except (TypeError, ValueError):
                        continue
    return result


def _build_price_map(prices_payload: Any, categories_payload: Any = None) -> dict[int, float]:
    result: dict[int, float] = {}
    rows: list[Any] = []
    if isinstance(prices_payload, list):
        rows = prices_payload
    elif isinstance(prices_payload, dict):
        rows = prices_payload.get("prices") or prices_payload.get("products") or []
    for row in rows:
        if not isinstance(row, dict):
            continue
        pid = row.get("productItemId")
        if pid is None:
            pid = row.get("productId")
        price = None
        for key in ("price", "unitPrice", "currentPrice", "retailPrice", "amount"):
            if key in row and row[key] is not None:
                price = _safe_float(row[key])
                if price is not None:
                    break
        if pid is not None and price is not None:
            try:
                result[int(pid)] = round(price, 2)
            except (TypeError, ValueError):
                continue

    if isinstance(categories_payload, dict):
        for cat in categories_payload.get("categories") or []:
            if not isinstance(cat, dict):
                continue
            for prod in cat.get("products") or []:
                if not isinstance(prod, dict):
                    continue
                price = None
                for key in ("price", "unitPrice", "currentPrice", "retailPrice", "amount"):
                    if key in prod and prod[key] is not None:
                        price = _safe_float(prod[key])
                        if price is not None:
                            break
                if price is None:
                    continue
                for key in ("productItemId", "productId", "id"):
                    pid = prod.get(key)
                    if pid is None:
                        continue
                    try:
                        result.setdefault(int(pid), round(price, 2))
                    except (TypeError, ValueError):
                        continue
    return result


def parse_cutoff_details(
    cutoff_payload: Any,
    fallback_time: str = "20:00",
    now: datetime | None = None,
) -> tuple[str, bool]:
    """Extract (cutoff_time_hhmm, is_passed_cutoff) from hub/cutoff payload."""
    cut_time: str | None = None
    passed: bool | None = None

    if isinstance(cutoff_payload, dict):
        details = cutoff_payload.get("cutOffDetails") or cutoff_payload
        if isinstance(details, dict):
            raw_time = details.get("cutOffTime")
            if isinstance(raw_time, str) and raw_time.strip():
                cut_time = raw_time.strip()[:5]
            raw_passed = details.get("isPassedCutOff")
            if isinstance(raw_passed, bool):
                passed = raw_passed

    if not cut_time:
        cut_time = fallback_time

    if passed is None:
        current = now or datetime.now()
        try:
            parts = cut_time.split(":")
            cutoff_t = time(int(parts[0]), int(parts[1]))
        except (ValueError, IndexError):
            cutoff_t = time(20, 0)
        passed = current.time() >= cutoff_t

    return cut_time, passed


def _build_image_map(categories_payload: Any = None) -> dict[int, str]:
    result: dict[int, str] = {}
    if not isinstance(categories_payload, dict):
        return result
    for cat in categories_payload.get("categories") or []:
        if not isinstance(cat, dict):
            continue
        for prod in cat.get("products") or []:
            if not isinstance(prod, dict):
                continue
            img = _extract_image_url(prod)
            if not img:
                continue
            for key in ("productItemId", "productId", "id"):
                pid = prod.get(key)
                if pid is None:
                    continue
                try:
                    result.setdefault(int(pid), img)
                except (TypeError, ValueError):
                    continue
    return result


def _extract_image_url(prod: dict[str, Any]) -> str | None:
    """Extract a safe HTTPS image URL from a product dict if present."""
    for key in ("imageUrl", "imageURL", "image", "thumbnailUrl", "thumbnail", "imgUrl"):
        val = prod.get(key)
        if isinstance(val, str) and val.strip().startswith("https://"):
            return val.strip()
        if isinstance(val, dict):
            nested = val.get("url") or val.get("src")
            if isinstance(nested, str) and nested.strip().startswith("https://"):
                return nested.strip()
    images = prod.get("images")
    if isinstance(images, list) and images:
        first = images[0]
        if isinstance(first, str) and first.strip().startswith("https://"):
            return first.strip()
        if isinstance(first, dict):
            nested = first.get("url") or first.get("src")
            if isinstance(nested, str) and nested.strip().startswith("https://"):
                return nested.strip()
    return None


def extract_catalog(categories_payload: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """Return (normalized_products, category_names) from GET /api/category payload."""
    if not isinstance(categories_payload, dict):
        return [], []
    products: list[dict[str, Any]] = []
    categories: list[str] = []
    seen_ids: set[int] = set()
    for cat in categories_payload.get("categories") or []:
        if not isinstance(cat, dict):
            continue
        cat_name = str(cat.get("name") or cat.get("title") or cat.get("categoryName") or "General").strip()
        if cat_name and cat_name not in categories:
            categories.append(cat_name)
        for prod in cat.get("products") or []:
            if not isinstance(prod, dict):
                continue
            raw_pid = prod.get("productItemId")
            if raw_pid is None:
                raw_pid = prod.get("productId")
            if raw_pid is None:
                raw_pid = prod.get("id")
            try:
                pid_int = int(raw_pid) if raw_pid is not None else None
            except (TypeError, ValueError):
                pid_int = None
            if pid_int is None or pid_int in seen_ids:
                continue
            name = prod.get("title") or prod.get("name") or prod.get("productName")
            if not name:
                continue
            price = None
            for key in ("price", "unitPrice", "currentPrice", "retailPrice", "amount"):
                if key in prod and prod[key] is not None:
                    price = _safe_float(prod[key])
                    if price is not None:
                        break
            seen_ids.add(pid_int)
            products.append(
                {
                    "productItemId": pid_int,
                    "productId": prod.get("productId") or pid_int,
                    "title": str(name).strip(),
                    "category": cat_name,
                    "price": round(price, 2) if price is not None else None,
                    "imageUrl": _extract_image_url(prod),
                    "unit": str(prod.get("size") or prod.get("unit") or prod.get("volume") or "").strip() or None,
                    "inStock": bool(prod.get("inStock", True)) if "inStock" in prod else not bool(prod.get("outOfStock", False)),
                }
            )
    products.sort(key=lambda p: (p["category"].lower(), p["title"].lower()))
    return products, categories


def summarize_invoices(invoices_payload: Any, today: date) -> dict[str, Any]:
    """Normalize invoice rows and compute rolling spend totals."""
    rows: list[Any] = []
    if isinstance(invoices_payload, list):
        rows = invoices_payload
    elif isinstance(invoices_payload, dict):
        rows = invoices_payload.get("data") or invoices_payload.get("invoices") or []

    normalized: list[dict[str, Any]] = []
    for inv in rows:
        if not isinstance(inv, dict):
            continue
        inv_date = parse_iso_date(
            inv.get("date")
            or inv.get("invoiceDate")
            or inv.get("createdAt")
            or inv.get("periodStart")
            or inv.get("billingDate")
        )
        amount = None
        for key in ("amount", "total", "totalAmount", "amountDue", "invoiceTotal", "grossTotal", "balance"):
            if key in inv and inv[key] is not None:
                amount = _safe_float(inv[key])
                if amount is not None:
                    break
        status = str(inv.get("status") or inv.get("paymentStatus") or "").strip() or None
        if status is None and isinstance(inv.get("paid"), bool):
            status = "paid" if inv["paid"] else "unpaid"
        normalized.append(
            {
                "invoiceId": inv.get("invoiceId") or inv.get("id"),
                "date": inv_date.isoformat() if inv_date else None,
                "amount": round(amount, 2) if amount is not None else None,
                "status": status,
                "description": str(inv.get("description") or inv.get("reference") or "").strip() or None,
            }
        )

    normalized.sort(key=lambda r: r["date"] or "", reverse=True)
    last_inv = normalized[0] if normalized else None

    cutoff_7 = today - timedelta(days=7)
    cutoff_30 = today - timedelta(days=30)
    month_start = today.replace(day=1)

    spend_7 = 0.0
    spend_30 = 0.0
    spend_month = 0.0
    has_7 = False
    has_30 = False
    has_month = False

    for row in normalized:
        amt = row.get("amount")
        d = parse_iso_date(row.get("date"))
        if not isinstance(amt, (int, float)) or d is None:
            continue
        if d > today:
            continue
        if d >= cutoff_7:
            spend_7 += float(amt)
            has_7 = True
        if d >= cutoff_30:
            spend_30 += float(amt)
            has_30 = True
        if d >= month_start:
            spend_month += float(amt)
            has_month = True

    return {
        "invoices": normalized[:24],
        "recent_invoice_count": len(normalized),
        "last_invoice_date": last_inv.get("date") if last_inv else None,
        "last_invoice_amount": last_inv.get("amount") if last_inv else None,
        "last_invoice_status": last_inv.get("status") if last_inv else None,
        "spend_last_7_days": round(spend_7, 2) if has_7 else None,
        "spend_last_30_days": round(spend_30, 2) if has_30 else None,
        "spend_this_month": round(spend_month, 2) if has_month else None,
    }


def extract_account_balance(balance_payload: Any) -> float | None:
    """Extract accountBalance float from invoices/customer-balance-claims response."""
    if not isinstance(balance_payload, dict):
        return None
    data = balance_payload.get("data")
    if isinstance(data, dict) and "accountBalance" in data:
        val = _safe_float(data.get("accountBalance"))
        return round(val, 2) if val is not None else None
    if "accountBalance" in balance_payload:
        val = _safe_float(balance_payload.get("accountBalance"))
        return round(val, 2) if val is not None else None
    return None


def extract_next_parcel_date(parcels_payload: Any, today: date) -> str | None:
    """Return earliest upcoming parcel collection date (ISO YYYY-MM-DD) or None."""
    rows: list[Any] = []
    if isinstance(parcels_payload, dict):
        rows = parcels_payload.get("data") or []
    elif isinstance(parcels_payload, list):
        rows = parcels_payload
    upcoming: list[date] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        d = parse_iso_date(row.get("collection_date") or row.get("collectionDate"))
        if d is not None and d >= today:
            upcoming.append(d)
    if not upcoming:
        return None
    return min(upcoming).isoformat()


def _format_event_description(
    items: list[dict[str, Any]],
    status: str,
    total_cost: float | None,
    moved_from: str | None,
) -> str:
    lines: list[str] = []
    if status == "paused":
        lines.append("Status: Paused / Skipped")
    elif status == "donated":
        lines.append("Status: Skipped (Donated)")
    elif status == "delivered":
        lines.append("Status: Delivered")
    if moved_from:
        lines.append(f"Moved from {moved_from}")

    for item in items:
        qty = _safe_int(item.get("quantity"), 1)
        name = item.get("productName") or f"Item {item.get('productItemId') or '?'}"
        tag = " (paused)" if item.get("paused") and status not in ("paused", "donated") else ""
        if item.get("donated"):
            tag = " (donated)"
        line_cost = item.get("lineTotal")
        price_str = f" — £{line_cost:.2f}" if isinstance(line_cost, (int, float)) else ""
        lines.append(f"{qty}× {name}{price_str}{tag}")

    if isinstance(total_cost, (int, float)) and total_cost > 0:
        lines.append(f"Estimated total: £{total_cost:.2f}")
    return "\n".join(lines) if lines else "Milkround delivery"


def _compute_total_cost(items: list[dict[str, Any]], include_paused: bool = False) -> float | None:
    total = 0.0
    found_any = False
    for item in items:
        if not include_paused and item.get("paused"):
            continue
        line_total = item.get("lineTotal")
        if isinstance(line_total, (int, float)):
            total += float(line_total)
            found_any = True
    return round(total, 2) if found_any else None


def build_snapshot_projections(
    *,
    user_state: dict[str, Any] | None,
    next_delivery: dict[str, Any] | None,
    subscriptions_payload: dict[str, Any] | None,
    moved_deliveries: list[dict[str, Any]] | None,
    previous_deliveries: list[dict[str, Any]] | None,
    wastage: dict[str, Any] | None,
    cutoff_payload: dict[str, Any] | None,
    product_titles_payload: Any = None,
    product_prices_payload: Any = None,
    balance_payload: Any = None,
    invoices_payload: Any = None,
    parcels_payload: Any = None,
    auth_payload: dict[str, Any] | None = None,
    categories_payload: Any = None,
    today: date | None = None,
    now: datetime | None = None,
    horizon_weeks: int = 8,
    cutoff_fallback_time: str = "20:00",
) -> dict[str, Any]:
    """Build a normalized, calendar-ready snapshot from raw API payloads."""
    current_dt = now or datetime.now()
    current_date = today or current_dt.date()

    customer = (user_state or {}).get("customer") or {}
    state_user = customer.get("user") or (user_state or {}).get("user") or {}
    auth_user = (auth_payload or {}).get("user") or (auth_payload if isinstance(auth_payload, dict) and "customerId" in auth_payload else {})
    # Merge auth_user (authoritative for customerId/hubId/areaId/availableDays) with user_state
    user: dict[str, Any] = {}
    if isinstance(customer, dict):
        for key in ("customerId", "hubId", "areaId", "availableDays", "forename", "surname"):
            if customer.get(key) is not None:
                user[key] = customer.get(key)
    if isinstance(state_user, dict):
        for k, v in state_user.items():
            if v is not None:
                user[k] = v
    if isinstance(auth_user, dict):
        for k, v in auth_user.items():
            if v is not None:
                user[k] = v

    forename = str(user.get("forename") or "").strip()
    surname = str(user.get("surname") or "").strip()
    account_name = f"{forename} {surname}".strip() or "Modern Milkman"
    available_days_mask = user.get("availableDays") or 0
    available_days = decode_available_days(available_days_mask)

    title_map = _build_title_map(product_titles_payload, categories_payload)
    price_map = _build_price_map(product_prices_payload, categories_payload)
    image_map = _build_image_map(categories_payload)
    product_catalog, catalog_categories = extract_catalog(categories_payload)

    # Seed title map from next_delivery items as well (authoritative names)
    next_items_raw = (next_delivery or {}).get("items") or []
    for raw in next_items_raw:
        if not isinstance(raw, dict):
            continue
        pid = raw.get("productItemId") or raw.get("productId")
        pname = raw.get("productName") or raw.get("name") or raw.get("title")
        if pid is not None and pname:
            try:
                title_map.setdefault(int(pid), str(pname))
            except (TypeError, ValueError):
                pass
        pprice = _safe_float(raw.get("price") or raw.get("unitPrice"))
        if pid is not None and pprice is not None:
            try:
                price_map.setdefault(int(pid), round(pprice, 2))
            except (TypeError, ValueError):
                pass

    # Normalize moved deliveries: usualDate -> deliveryDate
    moved_map: dict[str, str] = {}
    upcoming_moved: list[dict[str, str]] = []
    for mv in moved_deliveries or []:
        if not isinstance(mv, dict):
            continue
        u_date = parse_iso_date(mv.get("usualDate"))
        d_date = parse_iso_date(mv.get("deliveryDate"))
        if u_date and d_date:
            u_iso = u_date.isoformat()
            d_iso = d_date.isoformat()
            moved_map[u_iso] = d_iso
            if d_date >= current_date or u_date >= current_date:
                upcoming_moved.append({"usualDate": u_iso, "deliveryDate": d_iso})
    upcoming_moved.sort(key=lambda x: x["deliveryDate"])

    # Normalize subscriptions
    raw_sub_items = (subscriptions_payload or {}).get("subscriptionItems") or []
    redelivery_items = (subscriptions_payload or {}).get("redeliveryItems") or []
    active_subscriptions: list[dict[str, Any]] = []
    paused_items_summary: list[dict[str, Any]] = []
    sub_by_id: dict[int, dict[str, Any]] = {}

    for sub in raw_sub_items:
        if not isinstance(sub, dict):
            continue
        if _is_item_cancelled(sub):
            continue
        sub_id = sub.get("subscriptionItemId")
        pid = sub.get("productItemId")
        pid_int = int(pid) if isinstance(pid, int) or (isinstance(pid, str) and pid.isdigit()) else None
        name = (
            sub.get("productName")
            or (title_map.get(pid_int) if pid_int is not None else None)
            or f"Product {pid if pid is not None else sub_id}"
        )
        unit_price = price_map.get(pid_int) if pid_int is not None else None
        schedules_norm: list[dict[str, Any]] = []
        for sch in sub.get("subscriptionItemSchedules") or []:
            if not isinstance(sch, dict):
                continue
            qty = _safe_int(sch.get("quantity"), 0)
            if qty <= 0:
                continue
            day_mask = day_to_bitmask(sch.get("day"))
            schedules_norm.append(
                {
                    "dayMask": day_mask,
                    "dayName": BITMASK_TO_DAY.get(day_mask) if day_mask else str(sch.get("day")),
                    "quantity": qty,
                    "frequencyWeeks": _safe_int(sch.get("frequencyWeeks"), 1),
                    "cadenceAnchor": sch.get("cadenceAnchor"),
                    "startDate": (parse_iso_date(sch.get("startDate")).isoformat() if parse_iso_date(sch.get("startDate")) else None),
                    "endDate": (parse_iso_date(sch.get("endDate")).isoformat() if parse_iso_date(sch.get("endDate")) else None),
                }
            )

        pause_details_norm: list[dict[str, Any]] = []
        has_active_or_future_pause = False
        for pd in sub.get("pauseDetails") or []:
            if not isinstance(pd, dict):
                continue
            p_from = parse_iso_date(pd.get("fromDate"))
            p_to = parse_iso_date(pd.get("toDate"))
            if p_from and p_to:
                pause_details_norm.append(
                    {
                        "fromDate": p_from.isoformat(),
                        "toDate": p_to.isoformat(),
                        "isDonated": bool(pd.get("isDonated", False)),
                    }
                )
                if p_to >= current_date:
                    has_active_or_future_pause = True

        item_summary = {
            "subscriptionItemId": sub_id,
            "productItemId": pid_int,
            "productName": name,
            "orderType": "OneTime" if sub.get("isOneTime") else "Repeat",
            "unitPrice": unit_price,
            "imageUrl": image_map.get(pid_int) if pid_int is not None else None,
            "paused": bool(sub.get("paused", False)),
            "hasUpcomingPause": has_active_or_future_pause,
            "pauseDetails": pause_details_norm,
            "schedules": schedules_norm,
            "state": sub.get("state"),
        }
        active_subscriptions.append(item_summary)
        if sub_id is not None:
            try:
                sub_by_id[int(sub_id)] = item_summary
            except (TypeError, ValueError):
                pass
        if bool(sub.get("paused", False)) or has_active_or_future_pause:
            paused_items_summary.append(item_summary)

    # Authoritative next delivery enrichment
    next_date_obj = parse_iso_date((next_delivery or {}).get("deliveryDate"))
    next_date_iso = next_date_obj.isoformat() if next_date_obj else None
    next_items: list[dict[str, Any]] = []
    for raw in next_items_raw:
        if not isinstance(raw, dict):
            continue
        pid = raw.get("productItemId") or raw.get("productId")
        pid_int = int(pid) if isinstance(pid, int) or (isinstance(pid, str) and pid.isdigit()) else None
        sub_id = raw.get("subscriptionItemId")
        qty = _safe_int(raw.get("quantity"), 1)
        unit_price = _safe_float(raw.get("price") or raw.get("unitPrice"))
        if unit_price is None and pid_int is not None:
            unit_price = price_map.get(pid_int)
        line_total = round(unit_price * qty, 2) if unit_price is not None else None
        sub_meta = sub_by_id.get(int(sub_id)) if isinstance(sub_id, int) else None
        pname = (
            raw.get("productName")
            or (title_map.get(pid_int) if pid_int is not None else None)
            or (sub_meta.get("productName") if sub_meta else None)
            or f"Item {pid_int or sub_id or '?'}"
        )
        next_items.append(
            {
                "productName": pname,
                "productItemId": pid_int,
                "subscriptionItemId": sub_id,
                "quantity": qty,
                "unitPrice": round(unit_price, 2) if unit_price is not None else None,
                "lineTotal": line_total,
                "orderType": (
                    raw.get("orderType")
                    or ("OneTime" if raw.get("isOneTime") else (sub_meta.get("orderType") if sub_meta else "Repeat"))
                ),
                "imageUrl": (
                    _extract_image_url(raw)
                    or (image_map.get(pid_int) if pid_int is not None else None)
                    or (sub_meta.get("imageUrl") if sub_meta else None)
                ),
                "paused": False,
                "donated": False,
            }
        )

    # Project calendar events: past + future (using moved_map)
    events_by_date: dict[str, dict[str, Any]] = {}

    def _ensure_event(d_iso: str, default_status: str) -> dict[str, Any]:
        if d_iso not in events_by_date:
            events_by_date[d_iso] = {
                "start_date": d_iso,
                "status": default_status,
                "items": [],
                "moved_from": None,
            }
        return events_by_date[d_iso]

    # 1. Past deliveries
    last_delivery_date: str | None = None
    past_deliveries_norm: list[dict[str, Any]] = []
    for prev in previous_deliveries or []:
        if not isinstance(prev, dict):
            continue
        p_date = parse_iso_date(prev.get("date"))
        if p_date is None:
            continue
        p_iso = p_date.isoformat()
        order_items: list[dict[str, Any]] = []
        for oi in prev.get("orderItems") or []:
            if not isinstance(oi, dict):
                continue
            qty = _safe_int(oi.get("quantity"), 0)
            if qty <= 0:
                continue
            pid = oi.get("productItemId") or oi.get("productId")
            pid_int = int(pid) if isinstance(pid, int) or (isinstance(pid, str) and pid.isdigit()) else None
            unit_price = _safe_float(oi.get("price") or oi.get("unitPrice"))
            if unit_price is None and pid_int is not None:
                unit_price = price_map.get(pid_int)
            line_total = round(unit_price * qty, 2) if unit_price is not None else None
            order_items.append(
                {
                    "productName": (
                        oi.get("productName")
                        or (title_map.get(pid_int) if pid_int is not None else None)
                        or f"Product {pid_int}"
                    ),
                    "productItemId": pid_int,
                    "quantity": qty,
                    "unitPrice": round(unit_price, 2) if unit_price is not None else None,
                    "lineTotal": line_total,
                    "isRedelivered": bool(oi.get("isRedelivered", False)),
                    "paused": False,
                    "donated": False,
                }
            )
        if not order_items:
            continue
        total_cost = _compute_total_cost(order_items, include_paused=True)
        past_deliveries_norm.append(
            {
                "date": p_iso,
                "items": order_items,
                "total_cost": total_cost,
            }
        )
        ev = _ensure_event(p_iso, "delivered")
        ev["status"] = "delivered"
        ev["items"] = order_items
        if p_date <= current_date and (last_delivery_date is None or p_iso > last_delivery_date):
            last_delivery_date = p_iso
    past_deliveries_norm.sort(key=lambda x: x["date"], reverse=True)

    # 2. Projected upcoming rounds from subscriptions
    horizon_days = max(7, int(horizon_weeks) * 7)
    for offset in range(horizon_days + 1):
        target = current_date + timedelta(days=offset)
        day_mask = 1 << target.weekday()
        usual_iso = target.isoformat()
        dest_iso = moved_map.get(usual_iso, usual_iso)
        moved_from = usual_iso if dest_iso != usual_iso else None

        day_items: list[dict[str, Any]] = []
        for sub in raw_sub_items:
            if not isinstance(sub, dict) or _is_item_cancelled(sub):
                continue
            sub_id = sub.get("subscriptionItemId")
            pid = sub.get("productItemId")
            pid_int = int(pid) if isinstance(pid, int) or (isinstance(pid, str) and pid.isdigit()) else None
            sub_meta = sub_by_id.get(int(sub_id)) if isinstance(sub_id, int) else None
            name = (
                sub.get("productName")
                or (title_map.get(pid_int) if pid_int is not None else None)
                or (sub_meta.get("productName") if sub_meta else None)
                or f"Product {pid_int or sub_id}"
            )
            unit_price = price_map.get(pid_int) if pid_int is not None else None

            for sch in sub.get("subscriptionItemSchedules") or []:
                if not isinstance(sch, dict):
                    continue
                if day_to_bitmask(sch.get("day")) != day_mask:
                    continue
                qty = _safe_int(sch.get("quantity"), 0)
                if qty <= 0:
                    continue
                s_start = parse_iso_date(sch.get("startDate"))
                s_end = parse_iso_date(sch.get("endDate"))
                if s_start and target < s_start:
                    continue
                if s_end and target > s_end:
                    continue
                if not matches_cadence(target, sch.get("frequencyWeeks"), sch.get("cadenceAnchor")):
                    continue
                paused, donated = pause_info_for_date(sub, target)
                line_total = round(unit_price * qty, 2) if unit_price is not None else None
                day_items.append(
                    {
                        "productName": name,
                        "productItemId": pid_int,
                        "subscriptionItemId": sub_id,
                        "quantity": qty,
                        "unitPrice": round(unit_price, 2) if unit_price is not None else None,
                        "lineTotal": line_total,
                        "orderType": "OneTime" if sub.get("isOneTime") else "Repeat",
                        "imageUrl": (
                            (image_map.get(pid_int) if pid_int is not None else None)
                            or (sub_meta.get("imageUrl") if sub_meta else None)
                        ),
                        "paused": paused,
                        "donated": donated,
                    }
                )

        # Include redelivery items scheduled for target date
        for red in redelivery_items:
            if not isinstance(red, dict):
                continue
            r_date = parse_iso_date(red.get("orderDate"))
            if r_date != target:
                continue
            pid = red.get("productItemId")
            pid_int = int(pid) if isinstance(pid, int) or (isinstance(pid, str) and pid.isdigit()) else None
            qty = _safe_int(red.get("quantity"), 1)
            day_items.append(
                {
                    "productName": (
                        title_map.get(pid_int) if pid_int is not None else f"Redelivery {pid_int}"
                    ),
                    "productItemId": pid_int,
                    "quantity": qty,
                    "unitPrice": 0.0,
                    "lineTotal": 0.0,
                    "orderType": "Redelivery",
                    "paused": False,
                    "donated": False,
                }
            )

        if not day_items:
            continue

        ev = _ensure_event(dest_iso, "scheduled")
        if ev["status"] == "delivered" and dest_iso < current_date.isoformat():
            continue
        ev["items"].extend(day_items)
        if moved_from:
            ev["moved_from"] = moved_from

    # 3. Override authoritative next_delivery date so HA always matches TMM backend
    if next_date_iso and next_items:
        ev = _ensure_event(next_date_iso, "scheduled")
        ev["status"] = "scheduled"
        ev["items"] = next_items

    # Finalize calendar events with summaries, descriptions, statuses, and totals
    calendar_events: list[dict[str, Any]] = []
    for d_iso in sorted(events_by_date):
        ev = events_by_date[d_iso]
        items = ev["items"]
        if ev["status"] != "delivered":
            all_paused = bool(items) and all(i.get("paused") for i in items)
            all_donated = all_paused and all(i.get("donated") for i in items)
            if all_donated:
                ev["status"] = "donated"
            elif all_paused:
                ev["status"] = "paused"
            else:
                ev["status"] = "scheduled"

        total_cost = _compute_total_cost(items, include_paused=(ev["status"] == "delivered"))
        if ev["status"] == "paused":
            summary = "Milkround (Paused)"
        elif ev["status"] == "donated":
            summary = "Milkround (Donated)"
        elif ev["status"] == "delivered":
            summary = "Milkround (Delivered)"
        elif ev["moved_from"]:
            summary = "Milkround (Moved)"
        else:
            summary = "Milkround"

        description = _format_event_description(items, ev["status"], total_cost, ev["moved_from"])
        calendar_events.append(
            {
                "start_date": d_iso,
                "status": ev["status"],
                "summary": summary,
                "description": description,
                "items": items,
                "item_count": sum(_safe_int(i.get("quantity"), 1) for i in items if not i.get("paused") or ev["status"] == "delivered"),
                "total_cost": total_cost,
                "moved_from": ev["moved_from"],
            }
        )

    # Derived summary fields
    days_until: int | None = None
    if next_date_obj is not None:
        days_until = (next_date_obj - current_date).days

    cutoff_time, is_passed_cutoff = parse_cutoff_details(
        cutoff_payload,
        fallback_time=cutoff_fallback_time,
        now=current_dt,
    )
    wastage_dict = wastage if isinstance(wastage, dict) else {}
    bottles_saved = wastage_dict.get("bottlesSaved")
    next_basket_cost = _compute_total_cost(next_items, include_paused=False)
    next_item_count = sum(_safe_int(i.get("quantity"), 1) for i in next_items)
    account_balance = extract_account_balance(balance_payload)
    next_parcel_date = extract_next_parcel_date(parcels_payload, current_date)
    on_holiday = any(
        pause_info_for_date(sub, current_date)[0]
        for sub in raw_sub_items
        if isinstance(sub, dict) and not _is_item_cancelled(sub)
    )
    invoice_summary = summarize_invoices(invoices_payload, current_date)
    if next_date_obj is None or days_until is None or days_until <= 0:
        next_delivery_editable = False
    elif days_until == 1:
        next_delivery_editable = not is_passed_cutoff
    else:
        next_delivery_editable = True

    return {
        "account": {
            "name": account_name,
            "customer_id": user.get("customerId"),
            "hub_id": user.get("hubId"),
            "area_id": user.get("areaId"),
            "available_days_mask": available_days_mask,
            "available_days": available_days,
        },
        "next_delivery_date": next_date_iso,
        "days_until_delivery": days_until,
        "delivery_today": days_until == 0,
        "delivery_tomorrow": days_until == 1,
        "next_delivery_editable": next_delivery_editable,
        "next_delivery_raw": next_delivery or {},
        "next_items": next_items,
        "next_item_count": next_item_count,
        "next_basket_cost": next_basket_cost,
        "cutoff_time": cutoff_time,
        "is_passed_cutoff": is_passed_cutoff,
        "bottles_saved": int(bottles_saved) if isinstance(bottles_saved, (int, float)) else bottles_saved,
        "wastage": wastage_dict,
        "account_balance": account_balance,
        "active_subscriptions": active_subscriptions,
        "active_subscription_count": len(active_subscriptions),
        "paused_items": paused_items_summary,
        "paused_item_count": len(paused_items_summary),
        "on_holiday": on_holiday,
        "upcoming_moved": upcoming_moved,
        "moved_delivery_upcoming": len(upcoming_moved) > 0,
        "last_delivery_date": last_delivery_date,
        "previous_deliveries": past_deliveries_norm,
        "next_parcel_date": next_parcel_date,
        "recent_invoice_count": invoice_summary["recent_invoice_count"],
        "invoices": invoice_summary["invoices"],
        "last_invoice_date": invoice_summary["last_invoice_date"],
        "last_invoice_amount": invoice_summary["last_invoice_amount"],
        "last_invoice_status": invoice_summary["last_invoice_status"],
        "spend_last_7_days": invoice_summary["spend_last_7_days"],
        "spend_last_30_days": invoice_summary["spend_last_30_days"],
        "spend_this_month": invoice_summary["spend_this_month"],
        "product_catalog": product_catalog,
        "catalog_categories": catalog_categories,
        "calendar_events": calendar_events,
    }
