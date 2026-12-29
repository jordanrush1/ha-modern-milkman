"""Sensor platform for Modern Milkman."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ModernMilkmanConfigEntry
from .coordinator import ModernMilkmanCoordinator
from .entity import ModernMilkmanEntity
from .schedule import parse_iso_date


@dataclass(frozen=True, kw_only=True)
class ModernMilkmanSensorDescription(SensorEntityDescription):
    """Describe a Modern Milkman sensor."""

    value_fn: Callable[[dict[str, Any]], Any]
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


def _date_value(key: str) -> Callable[[dict[str, Any]], date | None]:
    return lambda data: parse_iso_date(data.get(key))


SENSORS: tuple[ModernMilkmanSensorDescription, ...] = (
    ModernMilkmanSensorDescription(
        key="next_delivery",
        translation_key="next_delivery",
        device_class=SensorDeviceClass.DATE,
        icon="mdi:truck-delivery",
        value_fn=_date_value("next_delivery_date"),
        attrs_fn=lambda data: {
            "days_until_delivery": data.get("days_until_delivery"),
            "item_count": data.get("next_item_count", 0),
            "estimated_cost": data.get("next_basket_cost"),
            "cutoff_time": data.get("cutoff_time"),
            "is_passed_cutoff": data.get("is_passed_cutoff"),
            "available_days": (data.get("account") or {}).get("available_days", []),
            "items": data.get("next_items", []),
        },
    ),
    ModernMilkmanSensorDescription(
        key="days_until_delivery",
        translation_key="days_until_delivery",
        native_unit_of_measurement="d",
        icon="mdi:calendar-clock",
        value_fn=lambda data: data.get("days_until_delivery"),
    ),
    ModernMilkmanSensorDescription(
        key="next_basket_cost",
        translation_key="next_basket_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="GBP",
        icon="mdi:currency-gbp",
        value_fn=lambda data: data.get("next_basket_cost"),
        attrs_fn=lambda data: {
            "currency": "GBP",
            "item_count": data.get("next_item_count", 0),
            "next_delivery_date": data.get("next_delivery_date"),
        },
    ),
    ModernMilkmanSensorDescription(
        key="next_delivery_items",
        translation_key="next_delivery_items",
        native_unit_of_measurement="items",
        icon="mdi:basket",
        value_fn=lambda data: data.get("next_item_count", 0),
        attrs_fn=lambda data: {"items": data.get("next_items", [])},
    ),
    ModernMilkmanSensorDescription(
        key="bottles_saved",
        translation_key="bottles_saved",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:recycle",
        value_fn=lambda data: data.get("bottles_saved"),
        attrs_fn=lambda data: dict(data.get("wastage") or {}),
    ),
    ModernMilkmanSensorDescription(
        key="account_balance",
        translation_key="account_balance",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="GBP",
        icon="mdi:wallet",
        value_fn=lambda data: data.get("account_balance"),
        attrs_fn=lambda data: {"recent_invoice_count": data.get("recent_invoice_count", 0)},
    ),
    ModernMilkmanSensorDescription(
        key="active_subscriptions",
        translation_key="active_subscriptions",
        native_unit_of_measurement="items",
        icon="mdi:repeat",
        value_fn=lambda data: data.get("active_subscription_count", 0),
        attrs_fn=lambda data: {"subscriptions": data.get("active_subscriptions", [])},
    ),
    ModernMilkmanSensorDescription(
        key="paused_items",
        translation_key="paused_items",
        native_unit_of_measurement="items",
        icon="mdi:pause-circle-outline",
        value_fn=lambda data: data.get("paused_item_count", 0),
        attrs_fn=lambda data: {"paused": data.get("paused_items", [])},
    ),
    ModernMilkmanSensorDescription(
        key="hub_cutoff_time",
        translation_key="hub_cutoff_time",
        icon="mdi:clock-alert-outline",
        value_fn=lambda data: data.get("cutoff_time"),
        attrs_fn=lambda data: {"is_passed_cutoff": data.get("is_passed_cutoff")},
    ),
    ModernMilkmanSensorDescription(
        key="last_delivery",
        translation_key="last_delivery",
        device_class=SensorDeviceClass.DATE,
        icon="mdi:history",
        value_fn=_date_value("last_delivery_date"),
        attrs_fn=lambda data: {
            "recent_deliveries": (data.get("previous_deliveries") or [])[:10]
        },
    ),
    ModernMilkmanSensorDescription(
        key="next_parcel_collection",
        translation_key="next_parcel_collection",
        device_class=SensorDeviceClass.DATE,
        icon="mdi:package-up",
        value_fn=_date_value("next_parcel_date"),
    ),
    ModernMilkmanSensorDescription(
        key="last_invoice_amount",
        translation_key="last_invoice_amount",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="GBP",
        icon="mdi:receipt-text",
        value_fn=lambda data: data.get("last_invoice_amount"),
        attrs_fn=lambda data: {
            "date": data.get("last_invoice_date"),
            "status": data.get("last_invoice_status"),
            "recent_invoice_count": data.get("recent_invoice_count", 0),
        },
    ),
    ModernMilkmanSensorDescription(
        key="spend_last_30_days",
        translation_key="spend_last_30_days",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="GBP",
        state_class=SensorStateClass.TOTAL,
        icon="mdi:cash-multiple",
        value_fn=lambda data: data.get("spend_last_30_days"),
        attrs_fn=lambda data: {
            "spend_last_7_days": data.get("spend_last_7_days"),
            "spend_this_month": data.get("spend_this_month"),
        },
    ),
    ModernMilkmanSensorDescription(
        key="spend_this_month",
        translation_key="spend_this_month",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="GBP",
        state_class=SensorStateClass.TOTAL,
        icon="mdi:calendar-currency-gbp",
        value_fn=lambda data: data.get("spend_this_month"),
        attrs_fn=lambda data: {
            "invoices": (data.get("invoices") or [])[:10],
        },
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ModernMilkmanConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Modern Milkman sensors from a config entry."""
    coordinator = entry.runtime_data.coordinator
    entities: list[SensorEntity] = [
        ModernMilkmanSensor(coordinator, desc) for desc in SENSORS
    ]

    registered_indices: set[int] = set()
    initial_items = (coordinator.data or {}).get("next_items") or []
    for idx in range(1, len(initial_items) + 1):
        registered_indices.add(idx)
        entities.append(ModernMilkmanProductSensor(coordinator, idx))

    async_add_entities(entities)

    @callback
    def _async_sync_product_sensors() -> None:
        items = (coordinator.data or {}).get("next_items") or []
        new_entities: list[SensorEntity] = []
        for idx in range(1, len(items) + 1):
            if idx not in registered_indices:
                registered_indices.add(idx)
                new_entities.append(ModernMilkmanProductSensor(coordinator, idx))
        if new_entities:
            async_add_entities(new_entities)

    entry.async_on_unload(coordinator.async_add_listener(_async_sync_product_sensors))


class ModernMilkmanSensor(ModernMilkmanEntity, SensorEntity):
    """Core Modern Milkman sensor reading live from coordinator snapshot."""

    entity_description: ModernMilkmanSensorDescription

    def __init__(
        self,
        coordinator: ModernMilkmanCoordinator,
        description: ModernMilkmanSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{description.key}"

    @property
    def native_value(self) -> Any:
        data = self.coordinator.data
        if not data:
            return None
        return self.entity_description.value_fn(data)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        if not data or self.entity_description.attrs_fn is None:
            return {}
        return self.entity_description.attrs_fn(data)


class ModernMilkmanProductSensor(ModernMilkmanEntity, SensorEntity):
    """Dynamic sensor representing the Nth item in the next delivery."""

    def __init__(
        self,
        coordinator: ModernMilkmanCoordinator,
        index: int,
    ) -> None:
        super().__init__(coordinator)
        self._index = index
        self._attr_unique_id = f"{coordinator.entry.entry_id}_product_{index}"
        self._attr_name = f"Product {index}"
        self._attr_icon = "mdi:bottle-soda-classic-outline"

    def _current_item(self) -> dict[str, Any] | None:
        items = (self.coordinator.data or {}).get("next_items") or []
        if len(items) >= self._index:
            item = items[self._index - 1]
            return item if isinstance(item, dict) else None
        return None

    @property
    def available(self) -> bool:
        return super().available and self._current_item() is not None

    @property
    def native_value(self) -> str | None:
        item = self._current_item()
        return str(item.get("productName")) if item and item.get("productName") else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        item = self._current_item()
        return dict(item) if item else {}
