"""Charnwood measurements and controller status."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfTemperature,
    UnitOfTime,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import CharnwoodConfigEntry, control_status
from .entity import CharnwoodEntity
from .readings import CYCLES, MODES, REGISTERS, FLAGS, ERROR_CATEGORIES

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CharnwoodConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Keep the original firebox sensor ID and add the other readings."""
    keys = ["stove_temperature", *(k for i, k in REGISTERS.items() if i not in FLAGS)]
    keys.extend(("ble_adapter", "rssi", "control_status", "error_description"))
    async_add_entities([CharnwoodSensor(entry, key) for key in keys])


class CharnwoodSensor(CharnwoodEntity, SensorEntity):
    """A measurement or operating state."""

    def __init__(self, entry: CharnwoodConfigEntry, key: str) -> None:
        super().__init__(entry, key)
        if key in ("ble_adapter", "rssi", "control_status", "error_description"):
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        if key == "rssi":
            self._attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
            self._attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
        elif key == "control_status":
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = [
                "available",
                "overfire",
                "fault",
                "door",
                "special",
                "missing",
                "inactive",
                "dial",
                "service_locked",
            ]
        elif key == "error_description":
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = sorted(
                set(ERROR_CATEGORIES.values()) | {"unrecognized"}
            )
        elif key.endswith("_temperature") or key == "setpoint":
            self._attr_device_class = SensorDeviceClass.TEMPERATURE
            self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
            if key != "setpoint":
                self._attr_state_class = SensorStateClass.MEASUREMENT
        elif key.startswith("valve_") or key == "intensity":
            self._attr_native_unit_of_measurement = PERCENTAGE
            self._attr_state_class = SensorStateClass.MEASUREMENT
        elif key in ("burn_cycle", "mode"):
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = list(CYCLES if key == "burn_cycle" else MODES)
        elif key == "burn_minutes":
            self._attr_device_class = SensorDeviceClass.DURATION
            self._attr_native_unit_of_measurement = UnitOfTime.MINUTES
        if key in ("board_temperature", "error_code", "dial_position", "special_mode"):
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def available(self) -> bool:
        if self.key == "control_status":
            return self.coordinator.last_update_success
        if self.key == "error_description":
            return (
                self.coordinator.last_update_success
                and "error_code" in self.coordinator.data
            )
        return super().available

    @property
    def native_value(self) -> int | float | str | None:
        data = self.coordinator.data
        if self.key == "control_status":
            return control_status(data)
        if self.key == "error_description" and "error_code" in data:
            return ERROR_CATEGORIES.get(data["error_code"], "unrecognized")
        return data.get(self.key)
