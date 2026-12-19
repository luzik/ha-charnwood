"""Shared identity and per-register availability."""

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import CharnwoodConfigEntry, CharnwoodCoordinator


class CharnwoodEntity(CoordinatorEntity[CharnwoodCoordinator]):
    """One reading from the shared stove connection."""

    _attr_has_entity_name = True

    def __init__(self, entry: CharnwoodConfigEntry, key: str) -> None:
        super().__init__(entry.runtime_data)
        address = self.coordinator.address
        self.key = key
        self._attr_translation_key = key
        self._attr_unique_id = f"{address}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, address)},
            connections={(CONNECTION_BLUETOOTH, address)},
            manufacturer="Charnwood",
            name=entry.title,
            **self.coordinator.metadata,
        )

    @property
    def available(self) -> bool:
        return super().available and self.key in self.coordinator.data
