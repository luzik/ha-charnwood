"""Controls for the currently active stove mode."""

from homeassistant.components.number import NumberEntity, NumberMode, NumberDeviceClass
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import CharnwoodConfigEntry, can_adjust
from .entity import CharnwoodEntity

# Let overlapping changes reach the coordinator before it serializes BLE writes.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CharnwoodConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        [
            CharnwoodNumber(entry, key)
            for key in ("dial_position", "setpoint", "test_air")
        ]
    )


class CharnwoodNumber(CharnwoodEntity, NumberEntity):
    """Change one setting without switching modes."""

    _attr_mode = NumberMode.BOX

    def __init__(self, entry: CharnwoodConfigEntry, key: str) -> None:
        super().__init__(entry, key)
        self._attr_unique_id = f"{self.coordinator.address}_control_{key}"
        if key == "setpoint":
            self._attr_device_class = NumberDeviceClass.TEMPERATURE
            self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
            self._attr_native_min_value = 16
            self._attr_native_max_value = 30
            self._attr_native_step = 0.5
        elif key == "test_air":
            self._attr_native_unit_of_measurement = PERCENTAGE
            self._attr_native_min_value = 0
            self._attr_native_max_value = 100
            self._attr_native_step = 1
        else:
            self._attr_native_min_value = 1
            self._attr_native_max_value = 5
            self._attr_native_step = 1

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success and can_adjust(
            self.coordinator.data, self.key
        )

    @property
    def native_value(self) -> float | None:
        field = "dial_position" if self.key == "test_air" else self.key
        return float(self.coordinator.data[field]) if self.available else None

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_adjust(self.key, value)
