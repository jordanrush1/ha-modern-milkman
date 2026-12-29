"""Binary sensor platform for Modern Milkman."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ModernMilkmanConfigEntry
from .coordinator import ModernMilkmanCoordinator
from .entity import ModernMilkmanEntity


@dataclass(frozen=True, kw_only=True)
class ModernMilkmanBinarySensorDescription(BinarySensorEntityDescription):
    """Describe a Modern Milkman binary sensor."""

    is_on_fn: Callable[[dict[str, Any]], bool]
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


BINARY_SENSORS: tuple[ModernMilkmanBinarySensorDescription, ...] = (
    ModernMilkmanBinarySensorDescription(
        key="delivery_today",
        translation_key="delivery_today",
        icon="mdi:truck-check",
        is_on_fn=lambda data: bool(data.get("delivery_today")),
    ),
    ModernMilkmanBinarySensorDescription(
        key="delivery_tomorrow",
        translation_key="delivery_tomorrow",
        icon="mdi:truck-fast",
        is_on_fn=lambda data: bool(data.get("delivery_tomorrow")),
        attrs_fn=lambda data: {
            "next_delivery_date": data.get("next_delivery_date"),
            "cutoff_time": data.get("cutoff_time"),
        },
    ),
    ModernMilkmanBinarySensorDescription(
        key="cutoff_passed",
        translation_key="cutoff_passed",
        icon="mdi:lock-clock",
        is_on_fn=lambda data: bool(data.get("is_passed_cutoff")),
        attrs_fn=lambda data: {"cutoff_time": data.get("cutoff_time")},
    ),
    ModernMilkmanBinarySensorDescription(
        key="next_delivery_editable",
        translation_key="next_delivery_editable",
        icon="mdi:pencil-clock",
        is_on_fn=lambda data: bool(data.get("next_delivery_editable")),
        attrs_fn=lambda data: {
            "next_delivery_date": data.get("next_delivery_date"),
            "days_until_delivery": data.get("days_until_delivery"),
            "cutoff_time": data.get("cutoff_time"),
            "is_passed_cutoff": data.get("is_passed_cutoff"),
        },
    ),
    ModernMilkmanBinarySensorDescription(
        key="on_holiday",
        translation_key="on_holiday",
        icon="mdi:beach",
        is_on_fn=lambda data: bool(data.get("on_holiday")),
        attrs_fn=lambda data: {"paused_item_count": data.get("paused_item_count", 0)},
    ),
    ModernMilkmanBinarySensorDescription(
        key="moved_delivery_upcoming",
        translation_key="moved_delivery_upcoming",
        icon="mdi:calendar-alert",
        is_on_fn=lambda data: bool(data.get("moved_delivery_upcoming")),
        attrs_fn=lambda data: {"moved": data.get("upcoming_moved", [])},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ModernMilkmanConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Modern Milkman binary sensors."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        ModernMilkmanBinarySensor(coordinator, desc) for desc in BINARY_SENSORS
    )


class ModernMilkmanBinarySensor(ModernMilkmanEntity, BinarySensorEntity):
    """Binary sensor reading live from Modern Milkman coordinator snapshot."""

    entity_description: ModernMilkmanBinarySensorDescription

    def __init__(
        self,
        coordinator: ModernMilkmanCoordinator,
        description: ModernMilkmanBinarySensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{description.key}"

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data
        if not data:
            return None
        return self.entity_description.is_on_fn(data)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        if not data or self.entity_description.attrs_fn is None:
            return {}
        return self.entity_description.attrs_fn(data)
