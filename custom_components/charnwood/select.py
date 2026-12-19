"""Operating modes for the stove."""

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import CharnwoodConfigEntry, can_adjust, test_ready
from .readings import MODES
from .entity import CharnwoodEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CharnwoodConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([CharnwoodMode(entry, "mode")])


class CharnwoodMode(CharnwoodEntity, SelectEntity):
    """Switch modes while retaining both stove settings."""

    @property
    def options(self) -> list[str]:
        data = self.coordinator.data or {}
        if data.get("mode") == "test":
            return list(MODES)
        if test_ready(data):
            return [data["mode"], "test"] if data.get("mode") in MODES else []
        return list(MODES[:2])

    @property
    def available(self) -> bool:
        return super().available and can_adjust(self.coordinator.data, self.key)

    @property
    def current_option(self) -> str | None:
        mode = self.coordinator.data.get(self.key)
        return mode if mode in MODES else None

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_adjust(self.key, option)
