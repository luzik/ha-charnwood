"""Export a limited snapshot without identifiers or raw Bluetooth traffic."""

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN
from .coordinator import CharnwoodConfigEntry, control_status
from .readings import REGISTERS


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: CharnwoodConfigEntry
) -> dict[str, Any]:
    """Use cached readings only. Never export adapter names or exception text."""
    coordinator = entry.runtime_data
    data = coordinator.data or {}
    integration = await async_get_integration(hass, DOMAIN)
    keys = {"stove_temperature", "fault", *REGISTERS.values()}
    return {
        "version": integration.manifest.get("version"),
        "model": coordinator.metadata.get("model"),
        "sw_version": coordinator.metadata.get("sw_version"),
        "last_update_success": coordinator.last_update_success,
        "last_error_type": coordinator.last_error_type,
        "adapter_identified": "ble_adapter" in data,
        "rssi": data.get("rssi"),
        "control_status": control_status(data)
        if coordinator.last_update_success
        else "offline",
        "last_readings": {key: data[key] for key in sorted(keys & data.keys())},
        "missing_readings": sorted(keys - data.keys()),
    }
