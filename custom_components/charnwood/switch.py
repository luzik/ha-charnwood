"""Extended burn and fuel alerts."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import TOGGLES, CharnwoodConfigEntry, can_adjust
from .entity import CharnwoodEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CharnwoodConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([CharnwoodSwitch(entry, key) for key in TOGGLES])


class CharnwoodSwitch(CharnwoodEntity, SwitchEntity):
    """Reflect the last confirmed state of a stove setting."""

    @property
    def available(self) -> bool:
        return super().available and can_adjust(self.coordinator.data, self.key)

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.data.get(self.key)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_adjust(self.key, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_adjust(self.key, False)
