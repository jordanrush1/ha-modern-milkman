"""The Modern Milkman integration."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import logging
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components import frontend
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import Event, HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .api import ModernMilkmanClient
from .const import (
    CARD_FILENAME,
    CARD_URL_BASE,
    CONF_BASE_URL,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
    DEFAULT_BASE_URL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    PLATFORMS,
    SERVICE_ADD_ITEM,
    SERVICE_PAUSE_HOLIDAY,
    SERVICE_REFRESH_DATA,
    SERVICE_RESUME_DAY,
    SERVICE_RESUME_ITEMS,
    SERVICE_SKIP_DELIVERY,
    SERVICE_UPDATE_QUANTITY,
    VERSION,
)
from .coordinator import ModernMilkmanCoordinator
from .websocket_api import async_register_websocket_commands


@dataclass
class ModernMilkmanRuntimeData:
    """Runtime objects stored on each loaded config entry."""

    client: ModernMilkmanClient
    coordinator: ModernMilkmanCoordinator


ModernMilkmanConfigEntry = ConfigEntry[ModernMilkmanRuntimeData]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_LOGGER = logging.getLogger(__name__)


async def _async_sync_lovelace_resource(hass: HomeAssistant, card_url: str) -> None:
    """Register or update the Lovelace storage resource URL for cache-busting."""
    try:
        lovelace = hass.data.get("lovelace")
        resources = getattr(lovelace, "resources", None)
        if resources is None and isinstance(lovelace, dict):
            resources = lovelace.get("resources")
        if resources is None or not all(
            hasattr(resources, attr)
            for attr in ("async_items", "async_create_item", "async_update_item")
        ):
            return
        if not getattr(resources, "loaded", True) and hasattr(resources, "async_load"):
            await resources.async_load()
        base_path = f"{CARD_URL_BASE}/{CARD_FILENAME}"
        for item in resources.async_items():
            if not isinstance(item, dict):
                continue
            item_url = str(item.get("url") or "")
            if item_url.split("?", 1)[0] != base_path:
                continue
            item_type = item.get("type") or item.get("res_type")
            if item_url == card_url and item_type == "module":
                return
            await resources.async_update_item(
                item["id"], {"res_type": "module", "url": card_url}
            )
            return
        await resources.async_create_item({"res_type": "module", "url": card_url})
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Skipping Lovelace resource sync: %s", err)


def _card_cache_tag(card_path: Path) -> str:
    """Return a version+content-hash query tag so browser caches bust on card updates."""
    try:
        digest = hashlib.sha256(card_path.read_bytes()).hexdigest()[:8]
        return f"{VERSION}-{digest}"
    except OSError:
        return VERSION


def _resolve_coordinators(
    hass: HomeAssistant, entry_id: str | None = None
) -> list[ModernMilkmanCoordinator]:
    entries = hass.config_entries.async_entries(DOMAIN)
    coordinators: list[ModernMilkmanCoordinator] = []
    for entry in entries:
        if entry_id and entry.entry_id != entry_id:
            continue
        runtime: ModernMilkmanRuntimeData | None = getattr(entry, "runtime_data", None)
        if runtime is not None:
            coordinators.append(runtime.coordinator)
    if not coordinators:
        raise HomeAssistantError("No loaded Modern Milkman integration found")
    return coordinators


def _parse_item_ids(raw: Any) -> list[int] | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, list):
        return [int(x) for x in raw]
    if isinstance(raw, (int, str)):
        return [int(part.strip()) for part in str(raw).split(",") if part.strip()]
    return None


def _register_services(hass: HomeAssistant) -> None:
    """Register Modern Milkman domain actions once."""
    if hass.services.has_service(DOMAIN, SERVICE_REFRESH_DATA):
        return

    async def _handle_refresh(call: ServiceCall) -> None:
        entry_id = call.data.get("entry_id")
        for coord in _resolve_coordinators(hass, entry_id):
            await coord.async_request_refresh()

    async def _handle_skip(call: ServiceCall) -> None:
        coord = _resolve_coordinators(hass, call.data.get("entry_id"))[0]
        await coord.async_skip_delivery(
            skip_date=call.data.get("skip_date"),
            subscription_item_ids=_parse_item_ids(call.data.get("subscription_item_ids")),
            donate=bool(call.data.get("donate", False)),
        )

    async def _handle_pause(call: ServiceCall) -> None:
        coord = _resolve_coordinators(hass, call.data.get("entry_id"))[0]
        await coord.async_pause_holiday(
            from_date=str(call.data["from_date"]),
            to_date=str(call.data["to_date"]),
            subscription_item_ids=_parse_item_ids(call.data.get("subscription_item_ids")),
            donate=bool(call.data.get("donate", False)),
        )

    async def _handle_resume_day(call: ServiceCall) -> None:
        coord = _resolve_coordinators(hass, call.data.get("entry_id"))[0]
        await coord.async_resume_day(call.data.get("resume_date"))

    async def _handle_resume_items(call: ServiceCall) -> None:
        coord = _resolve_coordinators(hass, call.data.get("entry_id"))[0]
        await coord.async_resume_items(
            resume_date=call.data.get("resume_date"),
            subscription_item_ids=_parse_item_ids(call.data.get("subscription_item_ids")),
        )

    async def _handle_add_item(call: ServiceCall) -> None:
        coord = _resolve_coordinators(hass, call.data.get("entry_id"))[0]
        await coord.async_add_item(
            product_item_id=int(call.data["product_item_id"]),
            delivery_date=call.data.get("delivery_date"),
            quantity=int(call.data.get("quantity", 1)),
            one_time=bool(call.data.get("one_time", True)),
            frequency_weeks=int(call.data.get("frequency_weeks", 1)),
        )

    async def _handle_update_quantity(call: ServiceCall) -> None:
        coord = _resolve_coordinators(hass, call.data.get("entry_id"))[0]
        await coord.async_update_quantity(
            subscription_item_id=int(call.data["subscription_item_id"]),
            quantity=int(call.data["quantity"]),
            day=call.data.get("day"),
        )

    hass.services.async_register(
        DOMAIN,
        SERVICE_REFRESH_DATA,
        _handle_refresh,
        schema=vol.Schema({vol.Optional("entry_id"): str}),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SKIP_DELIVERY,
        _handle_skip,
        schema=vol.Schema(
            {
                vol.Optional("entry_id"): str,
                vol.Optional("skip_date"): str,
                vol.Optional("subscription_item_ids"): vol.Any(list, str, int),
                vol.Optional("donate", default=False): bool,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_PAUSE_HOLIDAY,
        _handle_pause,
        schema=vol.Schema(
            {
                vol.Optional("entry_id"): str,
                vol.Required("from_date"): str,
                vol.Required("to_date"): str,
                vol.Optional("subscription_item_ids"): vol.Any(list, str, int),
                vol.Optional("donate", default=False): bool,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_RESUME_DAY,
        _handle_resume_day,
        schema=vol.Schema(
            {
                vol.Optional("entry_id"): str,
                vol.Optional("resume_date"): str,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_RESUME_ITEMS,
        _handle_resume_items,
        schema=vol.Schema(
            {
                vol.Optional("entry_id"): str,
                vol.Optional("resume_date"): str,
                vol.Optional("subscription_item_ids"): vol.Any(list, str, int),
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_ADD_ITEM,
        _handle_add_item,
        schema=vol.Schema(
            {
                vol.Optional("entry_id"): str,
                vol.Required("product_item_id"): vol.Coerce(int),
                vol.Optional("delivery_date"): str,
                vol.Optional("quantity", default=1): vol.All(vol.Coerce(int), vol.Range(min=1)),
                vol.Optional("one_time", default=True): bool,
                vol.Optional("frequency_weeks", default=1): vol.All(vol.Coerce(int), vol.Range(min=1, max=8)),
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_UPDATE_QUANTITY,
        _handle_update_quantity,
        schema=vol.Schema(
            {
                vol.Optional("entry_id"): str,
                vol.Required("subscription_item_id"): vol.Coerce(int),
                vol.Required("quantity"): vol.All(vol.Coerce(int), vol.Range(min=0, max=50)),
                vol.Optional("day"): vol.Any(int, str),
            }
        ),
    )


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up WebSocket API, services, and static Lovelace card assets."""
    async_register_websocket_commands(hass)
    _register_services(hass)

    frontend_dir = Path(__file__).parent / "frontend"
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                url_path=CARD_URL_BASE,
                path=str(frontend_dir),
                cache_headers=True,
            )
        ]
    )
    cache_tag = await hass.async_add_executor_job(
        _card_cache_tag, frontend_dir / CARD_FILENAME
    )
    card_url = f"{CARD_URL_BASE}/{CARD_FILENAME}?v={cache_tag}"
    frontend.add_extra_js_url(hass, card_url)

    if getattr(hass, "is_running", False):
        await _async_sync_lovelace_resource(hass, card_url)
    else:

        async def _on_ha_started(_event: Event) -> None:
            await _async_sync_lovelace_resource(hass, card_url)

        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _on_ha_started)
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: ModernMilkmanConfigEntry
) -> bool:
    """Set up Modern Milkman from a config entry."""
    client = ModernMilkmanClient(
        username=str(entry.data[CONF_USERNAME]),
        password=str(entry.data[CONF_PASSWORD]),
        base_url=str(entry.data.get(CONF_BASE_URL, DEFAULT_BASE_URL)),
    )
    scan_interval = int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
    coordinator = ModernMilkmanCoordinator(
        hass=hass,
        entry=entry,
        client=client,
        scan_interval=scan_interval,
    )
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await client.async_close()
        raise

    entry.runtime_data = ModernMilkmanRuntimeData(
        client=client,
        coordinator=coordinator,
    )
    coordinator.async_setup_calendar_watch()
    entry.async_on_unload(client.async_close)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: ModernMilkmanConfigEntry
) -> bool:
    """Unload a Modern Milkman config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload_entry(
    hass: HomeAssistant, entry: ModernMilkmanConfigEntry
) -> None:
    """Reload entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)
