"""Self-hosted Streamable HTTP MCP server for The Modern Milkman."""

from __future__ import annotations

from datetime import date
import hmac
import os
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import JSONResponse

from .client import (
    DEFAULT_BASE_URL,
    ModernMilkmanAuthError,
    ModernMilkmanMCPClient,
    load_credentials,
    save_credentials,
)
from .schedule import parse_iso_date

client = ModernMilkmanMCPClient()

allowed_hosts_env = os.environ.get(
    "MODERN_MILKMAN_MCP_ALLOWED_HOSTS",
    "127.0.0.1:*,localhost:*,mcp-modern-milkman:*",
)
allowed_hosts = [h.strip() for h in allowed_hosts_env.split(",") if h.strip()]

mcp = FastMCP(
    "modern-milkman",
    host=os.environ.get("MODERN_MILKMAN_MCP_HOST", "0.0.0.0"),
    port=int(os.environ.get("MODERN_MILKMAN_MCP_PORT", "8104")),
    streamable_http_path="/mcp",
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts,
    ),
)


@mcp.custom_route("/healthz", methods=["GET"])
async def healthz(_request: Request) -> JSONResponse:
    """Unauthenticated health probe for container orchestration."""
    username, password, _ = load_credentials()
    return JSONResponse(
        {
            "status": "ok",
            "credentials_configured": bool(username and password),
        }
    )


@mcp.tool()
async def mm_status() -> dict[str, Any]:
    """Check authentication status, account summary, cutoff, and next delivery overview."""
    username, password, base_url = load_credentials()
    if not username or not password:
        return {
            "configured": False,
            "base_url": base_url,
            "message": "Credentials not configured. Set env vars or call mm_configure_credentials.",
        }
    try:
        snap = await client.fetch_snapshot(calendar_weeks=2, history_days=0)
    except ModernMilkmanAuthError as err:
        return {"configured": True, "authenticated": False, "error": str(err)}
    return {
        "configured": True,
        "authenticated": True,
        "account": snap.get("account"),
        "next_delivery_date": snap.get("next_delivery_date"),
        "days_until_delivery": snap.get("days_until_delivery"),
        "next_item_count": snap.get("next_item_count"),
        "next_basket_cost": snap.get("next_basket_cost"),
        "cutoff_time": snap.get("cutoff_time"),
        "is_passed_cutoff": snap.get("is_passed_cutoff"),
        "bottles_saved": snap.get("bottles_saved"),
        "account_balance": snap.get("account_balance"),
        "on_holiday": snap.get("on_holiday"),
        "moved_delivery_upcoming": snap.get("moved_delivery_upcoming"),
    }


@mcp.tool()
async def mm_next_delivery() -> dict[str, Any]:
    """Return the authoritative next delivery date, items, cost, and cutoff status."""
    snap = await client.fetch_snapshot(calendar_weeks=2, history_days=0)
    return {
        "next_delivery_date": snap.get("next_delivery_date"),
        "days_until_delivery": snap.get("days_until_delivery"),
        "cutoff_time": snap.get("cutoff_time"),
        "is_passed_cutoff": snap.get("is_passed_cutoff"),
        "item_count": snap.get("next_item_count"),
        "estimated_cost_gbp": snap.get("next_basket_cost"),
        "items": snap.get("next_items"),
        "upcoming_moved": snap.get("upcoming_moved"),
    }


@mcp.tool()
async def mm_schedule(weeks: int = 8, history_days: int = 14) -> dict[str, Any]:
    """Return projected multi-week milkround schedule with pause/donate and moved-delivery details."""
    bounded_weeks = max(1, min(int(weeks), 26))
    bounded_history = max(0, min(int(history_days), 180))
    snap = await client.fetch_snapshot(
        calendar_weeks=bounded_weeks,
        history_days=bounded_history,
    )
    return {
        "available_days": (snap.get("account") or {}).get("available_days"),
        "upcoming_moved": snap.get("upcoming_moved"),
        "calendar_events": snap.get("calendar_events"),
    }


@mcp.tool()
async def mm_subscriptions() -> dict[str, Any]:
    """List active recurring subscriptions, schedules, and paused/holiday windows."""
    snap = await client.fetch_snapshot(calendar_weeks=4, history_days=0)
    return {
        "active_subscription_count": snap.get("active_subscription_count"),
        "active_subscriptions": snap.get("active_subscriptions"),
        "paused_item_count": snap.get("paused_item_count"),
        "paused_items": snap.get("paused_items"),
        "on_holiday": snap.get("on_holiday"),
    }


@mcp.tool()
async def mm_previous_deliveries(days: int = 30) -> dict[str, Any]:
    """Return past deliveries and estimated totals for the last N days."""
    bounded_days = max(1, min(int(days), 180))
    snap = await client.fetch_snapshot(calendar_weeks=1, history_days=bounded_days)
    return {
        "last_delivery_date": snap.get("last_delivery_date"),
        "deliveries": snap.get("previous_deliveries"),
    }


@mcp.tool()
async def mm_wastage() -> dict[str, Any]:
    """Return eco-impact statistics including glass bottles and wheelie bins saved."""
    snap = await client.fetch_snapshot(calendar_weeks=1, history_days=0)
    return {
        "bottles_saved": snap.get("bottles_saved"),
        "wastage": snap.get("wastage"),
    }


@mcp.tool()
async def mm_account_balance() -> dict[str, Any]:
    """Return account claims balance, recent invoice count, and upcoming parcel collections."""
    snap = await client.fetch_snapshot(calendar_weeks=1, history_days=0)
    return {
        "account_balance_gbp": snap.get("account_balance"),
        "recent_invoice_count": snap.get("recent_invoice_count"),
        "last_invoice_date": snap.get("last_invoice_date"),
        "last_invoice_amount_gbp": snap.get("last_invoice_amount"),
        "spend_last_7_days_gbp": snap.get("spend_last_7_days"),
        "spend_last_30_days_gbp": snap.get("spend_last_30_days"),
        "spend_this_month_gbp": snap.get("spend_this_month"),
        "next_parcel_date": snap.get("next_parcel_date"),
    }


@mcp.tool()
async def mm_invoices(limit: int = 12) -> dict[str, Any]:
    """Return recent invoices and rolling 7-day, 30-day, and monthly spend totals."""
    bounded = max(1, min(int(limit), 24))
    snap = await client.fetch_snapshot(calendar_weeks=1, history_days=0)
    return {
        "last_invoice_date": snap.get("last_invoice_date"),
        "last_invoice_amount_gbp": snap.get("last_invoice_amount"),
        "last_invoice_status": snap.get("last_invoice_status"),
        "spend_last_7_days_gbp": snap.get("spend_last_7_days"),
        "spend_last_30_days_gbp": snap.get("spend_last_30_days"),
        "spend_this_month_gbp": snap.get("spend_this_month"),
        "invoices": (snap.get("invoices") or [])[:bounded],
    }


@mcp.tool()
async def mm_search_products(
    query: str = "",
    category: str = "",
    limit: int = 20,
) -> dict[str, Any]:
    """Search the hub product catalog by keyword or category name."""
    bounded = max(1, min(int(limit), 50))
    snap = await client.fetch_snapshot(calendar_weeks=1, history_days=0)
    q = query.strip().lower()
    cat_filter = category.strip().lower()
    matches: list[dict[str, Any]] = []
    for prod in snap.get("product_catalog") or []:
        if not isinstance(prod, dict):
            continue
        if cat_filter and cat_filter not in str(prod.get("category") or "").lower():
            continue
        if q and q not in str(prod.get("title") or "").lower() and q not in str(prod.get("category") or "").lower():
            continue
        matches.append(prod)
        if len(matches) >= bounded:
            break
    return {
        "categories": snap.get("catalog_categories") or [],
        "match_count": len(matches),
        "products": matches,
    }


@mcp.tool()
async def mm_add_item(
    product_item_id: int,
    delivery_date: str | None = None,
    quantity: int = 1,
    one_time: bool = True,
    frequency_weeks: int = 1,
    confirm: bool = False,
) -> dict[str, Any]:
    """Add a one-time or recurring product to a delivery date. Dry-run preview unless confirm=True."""
    snap = await client.fetch_snapshot(calendar_weeks=2, history_days=0)
    target = delivery_date or snap.get("next_delivery_date")
    parsed = parse_iso_date(target)
    if parsed is None:
        raise ValueError("No valid delivery_date provided or next delivery found")
    preview = {
        "endpoint": "subscriptions",
        "productItemId": int(product_item_id),
        "deliveryDate": parsed.isoformat(),
        "quantity": max(1, int(quantity)),
        "isOneTime": bool(one_time),
        "frequencyWeeks": max(1, int(frequency_weeks)),
    }
    if not confirm:
        return {"dry_run": True, "preview": preview, "note": "Pass confirm=True to execute."}
    result = await client.add_item(
        int(product_item_id),
        parsed.isoformat(),
        quantity=int(quantity),
        one_time=bool(one_time),
        frequency_weeks=int(frequency_weeks),
    )
    return {"dry_run": False, "result": result}


@mcp.tool()
async def mm_update_quantity(
    subscription_item_id: int,
    quantity: int,
    day: int | str | None = None,
    confirm: bool = False,
) -> dict[str, Any]:
    """Update quantity on an existing repeat subscription item. Dry-run unless confirm=True."""
    preview = {
        "endpoint": f"subscriptions/{int(subscription_item_id)}",
        "subscriptionItemId": int(subscription_item_id),
        "quantity": max(0, int(quantity)),
        "day": day,
    }
    if not confirm:
        return {"dry_run": True, "preview": preview, "note": "Pass confirm=True to execute."}
    result = await client.update_subscription_quantity(
        int(subscription_item_id),
        int(quantity),
        day=day,
    )
    return {"dry_run": False, "result": result}


@mcp.tool()
async def mm_skip_delivery(
    skip_date: str | None = None,
    subscription_item_ids: list[int] | None = None,
    donate: bool = False,
    confirm: bool = False,
) -> dict[str, Any]:
    """Skip (or skip & donate) items on a delivery date. Dry-run preview unless confirm=True."""
    snap = await client.fetch_snapshot(calendar_weeks=4, history_days=0)
    target_date = skip_date or snap.get("next_delivery_date")
    parsed = parse_iso_date(target_date)
    if parsed is None:
        raise ValueError("No valid skip_date provided or next delivery found")
    if subscription_item_ids:
        ids = [int(i) for i in subscription_item_ids]
    else:
        ids = [
            int(item["subscriptionItemId"])
            for item in (snap.get("next_items") or [])
            if item.get("subscriptionItemId") is not None
        ]
    preview = {
        "endpoint": "subscriptions/skip/donate" if donate else "subscriptions/skip",
        "skipDate": parsed.isoformat(),
        "subscriptionItemIds": ids,
        "donate": donate,
    }
    if not confirm:
        return {"dry_run": True, "preview": preview, "note": "Pass confirm=True to execute."}
    result = await client.skip_items(parsed.isoformat(), ids, donate=donate)
    return {"dry_run": False, "result": result}


@mcp.tool()
async def mm_pause_holiday(
    from_date: str,
    to_date: str,
    subscription_item_ids: list[int] | None = None,
    donate: bool = False,
    confirm: bool = False,
) -> dict[str, Any]:
    """Pause (or donate) subscriptions across an inclusive date range. Dry-run unless confirm=True."""
    p_from = parse_iso_date(from_date)
    p_to = parse_iso_date(to_date)
    if p_from is None or p_to is None or p_to < p_from:
        raise ValueError("Invalid from_date / to_date range")
    snap = await client.fetch_snapshot(calendar_weeks=2, history_days=0)
    if subscription_item_ids:
        ids = [int(i) for i in subscription_item_ids]
    else:
        ids = [
            int(item["subscriptionItemId"])
            for item in (snap.get("active_subscriptions") or [])
            if item.get("subscriptionItemId") is not None
        ]
    preview = {
        "endpoint": "subscriptions/pause/donate" if donate else "subscriptions/pause",
        "fromDate": p_from.isoformat(),
        "toDate": p_to.isoformat(),
        "subscriptionItemIds": ids,
        "donate": donate,
    }
    if not confirm:
        return {"dry_run": True, "preview": preview, "note": "Pass confirm=True to execute."}
    result = await client.pause_items(
        p_from.isoformat(), p_to.isoformat(), ids, donate=donate
    )
    return {"dry_run": False, "result": result}


@mcp.tool()
async def mm_resume_day(
    resume_date: str | None = None,
    confirm: bool = False,
) -> dict[str, Any]:
    """Resume all paused items for a delivery date. Dry-run preview unless confirm=True."""
    snap = await client.fetch_snapshot(calendar_weeks=2, history_days=0)
    target = resume_date or snap.get("next_delivery_date") or date.today().isoformat()
    parsed = parse_iso_date(target)
    if parsed is None:
        raise ValueError(f"Invalid resume_date: {target}")
    preview = {"endpoint": "subscriptions/resume/day", "resumeDate": parsed.isoformat()}
    if not confirm:
        return {"dry_run": True, "preview": preview, "note": "Pass confirm=True to execute."}
    result = await client.resume_day(parsed.isoformat())
    return {"dry_run": False, "result": result}


@mcp.tool()
async def mm_resume_items(
    subscription_item_ids: list[int],
    resume_date: str | None = None,
    confirm: bool = False,
) -> dict[str, Any]:
    """Resume specific paused subscription items from resume_date. Dry-run unless confirm=True."""
    parsed = parse_iso_date(resume_date) if resume_date else date.today()
    if parsed is None:
        raise ValueError(f"Invalid resume_date: {resume_date}")
    ids = [int(i) for i in subscription_item_ids]
    preview = {
        "endpoint": "subscriptions/resume",
        "resumeDate": parsed.isoformat(),
        "subscriptionItemIds": ids,
    }
    if not confirm:
        return {"dry_run": True, "preview": preview, "note": "Pass confirm=True to execute."}
    result = await client.resume_items(parsed.isoformat(), ids)
    return {"dry_run": False, "result": result}


@mcp.tool()
async def mm_configure_credentials(
    username: str,
    password: str,
    base_url: str = DEFAULT_BASE_URL,
    confirm: bool = False,
) -> dict[str, Any]:
    """Store Modern Milkman credentials in /data/credentials.json (0600). Dry-run unless confirm=True."""
    preview = {
        "username": username.strip(),
        "base_url": base_url.strip().rstrip("/"),
        "password": "**redacted**",
    }
    if not confirm:
        return {"dry_run": True, "preview": preview, "note": "Pass confirm=True to save."}
    saved_path = save_credentials(username, password, base_url)
    client.reset_session()
    return {"dry_run": False, "saved_to": str(saved_path), "username": username.strip()}


class _BearerAuthMiddleware:
    """Require Authorization: Bearer <token> on all routes except /healthz."""

    _PUBLIC_PATHS = {"/healthz"}

    def __init__(self, app: Any, token: str) -> None:
        self.app = app
        self.token = token

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] == "http" and scope.get("path") not in self._PUBLIC_PATHS:
            headers = dict(scope.get("headers") or [])
            auth = headers.get(b"authorization", b"").decode("latin-1")
            scheme, _, provided = auth.partition(" ")
            if scheme.lower() != "bearer" or not hmac.compare_digest(
                provided.strip(), self.token
            ):
                resp = JSONResponse({"error": "unauthorized"}, status_code=401)
                await resp(scope, receive, send)
                return
        await self.app(scope, receive, send)


def main() -> None:
    api_token = os.environ.get("MODERN_MILKMAN_MCP_API_TOKEN", "").strip()
    if not api_token:
        mcp.run(transport="streamable-http")
        return

    import uvicorn

    app = _BearerAuthMiddleware(mcp.streamable_http_app(), api_token)
    uvicorn.run(
        app,
        host=mcp.settings.host,
        port=mcp.settings.port,
        log_level=mcp.settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
