"""WebSocket API powering the Modern Milkman Lovelace card."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .coordinator import ModernMilkmanCoordinator


def _get_coordinator(
    hass: HomeAssistant, entry_id: str | None = None
) -> tuple[str, ModernMilkmanCoordinator]:
    entries = hass.config_entries.async_entries(DOMAIN)
    for entry in entries:
        if entry_id and entry.entry_id != entry_id:
            continue
        runtime = getattr(entry, "runtime_data", None)
        if runtime is not None:
            return entry.entry_id, runtime.coordinator
    raise HomeAssistantError("Modern Milkman integration is not configured or loaded")


@callback
def async_register_websocket_commands(hass: HomeAssistant) -> None:
    """Register WebSocket commands once."""
    if hass.data.get(f"{DOMAIN}_ws_registered"):
        return
    websocket_api.async_register_command(hass, ws_snapshot)
    websocket_api.async_register_command(hass, ws_refresh)
    websocket_api.async_register_command(hass, ws_skip)
    websocket_api.async_register_command(hass, ws_pause)
    websocket_api.async_register_command(hass, ws_resume_day)
    websocket_api.async_register_command(hass, ws_resume_items)
    websocket_api.async_register_command(hass, ws_add_item)
    websocket_api.async_register_command(hass, ws_update_quantity)
    hass.data[f"{DOMAIN}_ws_registered"] = True


@websocket_api.websocket_command(
    {
        vol.Required("type"): "modern_milkman/snapshot",
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_snapshot(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return the normalized coordinator snapshot for the card."""
    try:
        resolved_id, coord = _get_coordinator(hass, msg.get("entry_id"))
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "not_found", str(err))
        return
    connection.send_result(
        msg["id"],
        {
            "entry_id": resolved_id,
            "title": coord.entry.title,
            "last_update_success": coord.last_update_success,
            "snapshot": coord.data or {},
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "modern_milkman/refresh",
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_refresh(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Force an immediate refresh and return the updated snapshot."""
    try:
        resolved_id, coord = _get_coordinator(hass, msg.get("entry_id"))
        await coord.async_request_refresh()
    except Exception as err:  # noqa: BLE001
        connection.send_error(msg["id"], "refresh_failed", str(err))
        return
    connection.send_result(
        msg["id"],
        {
            "entry_id": resolved_id,
            "snapshot": coord.data or {},
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "modern_milkman/skip",
        vol.Optional("entry_id"): str,
        vol.Optional("skip_date"): str,
        vol.Optional("subscription_item_ids"): [int],
        vol.Optional("donate", default=False): bool,
    }
)
@websocket_api.async_response
async def ws_skip(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Skip (or skip & donate) items for a delivery date."""
    try:
        resolved_id, coord = _get_coordinator(hass, msg.get("entry_id"))
        result = await coord.async_skip_delivery(
            skip_date=msg.get("skip_date"),
            subscription_item_ids=msg.get("subscription_item_ids"),
            donate=bool(msg.get("donate", False)),
        )
    except Exception as err:  # noqa: BLE001
        connection.send_error(msg["id"], "skip_failed", str(err))
        return
    connection.send_result(
        msg["id"],
        {
            "entry_id": resolved_id,
            "result": result,
            "snapshot": coord.data or {},
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "modern_milkman/pause",
        vol.Optional("entry_id"): str,
        vol.Required("from_date"): str,
        vol.Required("to_date"): str,
        vol.Optional("subscription_item_ids"): [int],
        vol.Optional("donate", default=False): bool,
    }
)
@websocket_api.async_response
async def ws_pause(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Pause (or donate) items over a holiday date range."""
    try:
        resolved_id, coord = _get_coordinator(hass, msg.get("entry_id"))
        result = await coord.async_pause_holiday(
            from_date=msg["from_date"],
            to_date=msg["to_date"],
            subscription_item_ids=msg.get("subscription_item_ids"),
            donate=bool(msg.get("donate", False)),
        )
    except Exception as err:  # noqa: BLE001
        connection.send_error(msg["id"], "pause_failed", str(err))
        return
    connection.send_result(
        msg["id"],
        {
            "entry_id": resolved_id,
            "result": result,
            "snapshot": coord.data or {},
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "modern_milkman/resume_day",
        vol.Optional("entry_id"): str,
        vol.Optional("resume_date"): str,
    }
)
@websocket_api.async_response
async def ws_resume_day(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Resume all paused items for a delivery date."""
    try:
        resolved_id, coord = _get_coordinator(hass, msg.get("entry_id"))
        result = await coord.async_resume_day(msg.get("resume_date"))
    except Exception as err:  # noqa: BLE001
        connection.send_error(msg["id"], "resume_failed", str(err))
        return
    connection.send_result(
        msg["id"],
        {
            "entry_id": resolved_id,
            "result": result,
            "snapshot": coord.data or {},
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "modern_milkman/resume_items",
        vol.Optional("entry_id"): str,
        vol.Optional("resume_date"): str,
        vol.Optional("subscription_item_ids"): [int],
    }
)
@websocket_api.async_response
async def ws_resume_items(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Resume specific paused items starting on resume_date."""
    try:
        resolved_id, coord = _get_coordinator(hass, msg.get("entry_id"))
        result = await coord.async_resume_items(
            resume_date=msg.get("resume_date"),
            subscription_item_ids=msg.get("subscription_item_ids"),
        )
    except Exception as err:  # noqa: BLE001
        connection.send_error(msg["id"], "resume_failed", str(err))
        return
    connection.send_result(
        msg["id"],
        {
            "entry_id": resolved_id,
            "result": result,
            "snapshot": coord.data or {},
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "modern_milkman/add_item",
        vol.Optional("entry_id"): str,
        vol.Required("product_item_id"): int,
        vol.Optional("delivery_date"): str,
        vol.Optional("quantity", default=1): int,
        vol.Optional("one_time", default=True): bool,
        vol.Optional("frequency_weeks", default=1): int,
    }
)
@websocket_api.async_response
async def ws_add_item(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Add a one-time or recurring product to a delivery date."""
    try:
        resolved_id, coord = _get_coordinator(hass, msg.get("entry_id"))
        result = await coord.async_add_item(
            product_item_id=msg["product_item_id"],
            delivery_date=msg.get("delivery_date"),
            quantity=int(msg.get("quantity", 1)),
            one_time=bool(msg.get("one_time", True)),
            frequency_weeks=int(msg.get("frequency_weeks", 1)),
        )
    except Exception as err:  # noqa: BLE001
        connection.send_error(msg["id"], "add_item_failed", str(err))
        return
    connection.send_result(
        msg["id"],
        {
            "entry_id": resolved_id,
            "result": result,
            "snapshot": coord.data or {},
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "modern_milkman/update_quantity",
        vol.Optional("entry_id"): str,
        vol.Required("subscription_item_id"): int,
        vol.Required("quantity"): int,
        vol.Optional("day"): vol.Any(int, str),
    }
)
@websocket_api.async_response
async def ws_update_quantity(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Update quantity on an existing subscription item."""
    try:
        resolved_id, coord = _get_coordinator(hass, msg.get("entry_id"))
        result = await coord.async_update_quantity(
            subscription_item_id=msg["subscription_item_id"],
            quantity=int(msg["quantity"]),
            day=msg.get("day"),
        )
    except Exception as err:  # noqa: BLE001
        connection.send_error(msg["id"], "update_quantity_failed", str(err))
        return
    connection.send_result(
        msg["id"],
        {
            "entry_id": resolved_id,
            "result": result,
            "snapshot": coord.data or {},
        },
    )
