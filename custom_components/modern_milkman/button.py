"""Button platform for Modern Milkman."""

from __future__ import annotations

from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ModernMilkmanConfigEntry
from .coordinator import ModernMilkmanCoordinator
from .entity import ModernMilkmanEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ModernMilkmanConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Modern Milkman button entities."""
    coordinator = entry.runtime_data.coordinator
    entities: list[ButtonEntity] = [
        ModernMilkmanRefreshButton(coordinator),
        ModernMilkmanSkipNextDeliveryButton(coordinator),
        ModernMilkmanResumeNextDeliveryButton(coordinator),
    ]

    registered_indices: set[int] = set()
    initial_items = (coordinator.data or {}).get("next_items") or []
    for idx in range(1, len(initial_items) + 1):
        registered_indices.add(idx)
        entities.append(ModernMilkmanSkipProductButton(coordinator, idx))

    async_add_entities(entities)

    @callback
    def _async_sync_skip_buttons() -> None:
        items = (coordinator.data or {}).get("next_items") or []
        new_buttons: list[ButtonEntity] = []
        for idx in range(1, len(items) + 1):
            if idx not in registered_indices:
                registered_indices.add(idx)
                new_buttons.append(ModernMilkmanSkipProductButton(coordinator, idx))
        if new_buttons:
            async_add_entities(new_buttons)

    entry.async_on_unload(coordinator.async_add_listener(_async_sync_skip_buttons))


class ModernMilkmanRefreshButton(ModernMilkmanEntity, ButtonEntity):
    """Trigger an immediate API refresh."""

    _attr_translation_key = "refresh"
    _attr_icon = "mdi:refresh"

    def __init__(self, coordinator: ModernMilkmanCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_refresh"

    async def async_press(self) -> None:
        await self.coordinator.async_request_refresh()


class ModernMilkmanSkipNextDeliveryButton(ModernMilkmanEntity, ButtonEntity):
    """Skip all subscription items in the next scheduled delivery."""

    _attr_translation_key = "skip_next_delivery"
    _attr_icon = "mdi:calendar-remove"

    def __init__(self, coordinator: ModernMilkmanCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_skip_next_delivery"

    @property
    def available(self) -> bool:
        data = self.coordinator.data or {}
        return super().available and bool(data.get("next_delivery_date"))

    async def async_press(self) -> None:
        await self.coordinator.async_skip_delivery(donate=False)


class ModernMilkmanResumeNextDeliveryButton(ModernMilkmanEntity, ButtonEntity):
    """Resume paused items for the next scheduled delivery date."""

    _attr_translation_key = "resume_next_delivery"
    _attr_icon = "mdi:calendar-check"

    def __init__(self, coordinator: ModernMilkmanCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_resume_next_delivery"

    @property
    def available(self) -> bool:
        data = self.coordinator.data or {}
        return super().available and bool(data.get("next_delivery_date"))

    async def async_press(self) -> None:
        await self.coordinator.async_resume_day()


class ModernMilkmanSkipProductButton(ModernMilkmanEntity, ButtonEntity):
    """Skip the Nth item on the next delivery date."""

    def __init__(self, coordinator: ModernMilkmanCoordinator, index: int) -> None:
        super().__init__(coordinator)
        self._index = index
        self._attr_unique_id = f"{coordinator.entry.entry_id}_skip_product_{index}"
        self._attr_name = f"Skip Product {index}"
        self._attr_icon = "mdi:skip-next-circle-outline"

    def _current_item(self) -> dict[str, Any] | None:
        items = (self.coordinator.data or {}).get("next_items") or []
        if len(items) >= self._index:
            item = items[self._index - 1]
            return item if isinstance(item, dict) else None
        return None

    @property
    def available(self) -> bool:
        item = self._current_item()
        return (
            super().available
            and item is not None
            and item.get("subscriptionItemId") is not None
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        item = self._current_item()
        if not item:
            return {}
        return {
            "productName": item.get("productName"),
            "subscriptionItemId": item.get("subscriptionItemId"),
            "quantity": item.get("quantity"),
        }

    async def async_press(self) -> None:
        item = self._current_item()
        if not item or item.get("subscriptionItemId") is None:
            raise HomeAssistantError("No subscription item available to skip")
        await self.coordinator.async_skip_delivery(
            subscription_item_ids=[int(item["subscriptionItemId"])],
            donate=False,
        )
