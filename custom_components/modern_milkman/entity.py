"""Shared base entity for Modern Milkman platforms."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONFIGURATION_URL, DOMAIN, MANUFACTURER, MODEL
from .coordinator import ModernMilkmanCoordinator


class ModernMilkmanEntity(CoordinatorEntity[ModernMilkmanCoordinator]):
    """Base entity attached to the Modern Milkman device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ModernMilkmanCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.entry.entry_id)},
            name=coordinator.entry.title,
            manufacturer=MANUFACTURER,
            model=MODEL,
            configuration_url=CONFIGURATION_URL,
        )
