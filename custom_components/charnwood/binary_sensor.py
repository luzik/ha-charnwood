"""Read-only Charnwood indicators."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import CharnwoodConfigEntry
from .entity import CharnwoodEntity
from .readings import FLAGS

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CharnwoodConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the stove indicators and the derived error flag."""
    async_add_entities(
        [CharnwoodIndicator(entry, key) for key in (*FLAGS.values(), "fault")]
    )


class CharnwoodIndicator(CharnwoodEntity, BinarySensorEntity):
    """One binary status reported by the controller."""

    def __init__(self, entry: CharnwoodConfigEntry, key: str) -> None:
        super().__init__(entry, key)
        if key == "door_open":
            self._attr_device_class = BinarySensorDeviceClass.DOOR
        elif key in ("overfire", "fault"):
            self._attr_device_class = BinarySensorDeviceClass.PROBLEM
        elif key == "burning":
            self._attr_device_class = BinarySensorDeviceClass.HEAT

    @property
    def is_on(self) -> bool | None:
        value = self.coordinator.data.get(self.key)
        return bool(value) if value is not None else None
