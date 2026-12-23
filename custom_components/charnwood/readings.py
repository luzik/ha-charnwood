"""Read-only Charnwood GATT registers. Indices below are hexadecimal."""

import asyncio
import logging
import math
import re
import struct

from bleak import BleakClient
from bleak.exc import BleakCharacteristicNotFoundError

from .ble import BLE_ERRORS, async_read_connected

_LOGGER = logging.getLogger(__name__)
type Readings = dict[str, int | float | str | bool]

MODES = ("automatic", "room_temperature", "test")
CYCLES = (
    "startup",
    "lighting",
    "early_burn",
    "early_burn_inefficient",
    "steady_efficient",
    "steady_inefficient",
    "late_efficient",
    "late_inefficient",
    "char",
    "overnight",
    "test",
    "overfire",
    "standby",
    "sleep",
    "power_cut",
    "chimney_fire",
    "emc_test",
    "pid_calibration",
    "lighting_e",
    "early_burn_e",
    "steady_efficient_e",
    "steady_inefficient_e",
    "char_e",
)
FLAGS = {
    0x04: "door_open",
    0x05: "overfire",
    0x07: "overnight",
    0x08: "check_fuel",
    0x09: "burning",
    0x17: "fuel_alert",
}
# DATA 11 categories from OpenWood PROTOCOL.md. Preserve the raw code.
NO_FAULT = (0, 192, 226, 227, 228)
ERROR_CATEGORIES = {
    **dict.fromkeys(NO_FAULT, "ok"),
    1: "storage",
    **dict.fromkeys(range(2, 8), "wifi"),
    8: "server",
    **dict.fromkeys(range(9, 12), "storage"),
    **dict.fromkeys(range(12, 15), "verification"),
    **dict.fromkeys(range(15, 20), "esp_update"),
    **dict.fromkeys(range(20, 30), "controller_update"),
    30: "log",
    32: "ble_sleep",
    33: "ble_wake",
    34: "no_update",
    **dict.fromkeys(range(35, 38), "serial"),
    38: "certificate",
}
REGISTERS = {
    0x01: "intensity",
    0x02: "room_temperature",
    0x03: "setpoint",
    **FLAGS,
    0x0D: "burn_cycle",
    0x0F: "mode",
    0x11: "error_code",
    0x12: "dial_position",
    # The first two air inlets are in reverse order on the controller.
    0x14: "valve_1",
    0x13: "valve_2",
    0x15: "valve_3",
    0x18: "board_temperature",
    0x19: "special_mode",
    0x0C: "burn_minutes",  # META, not DATA
}


def decode(index: int, data: bytes | bytearray) -> int | float | str | bool:
    """Reject malformed or unknown readings instead of inventing a state."""
    if index in (0x02, 0x03, 0x18):
        (value,) = struct.unpack("<f", data)
        if not math.isfinite(value) or not -273 <= value <= 1000:
            raise ValueError("Invalid temperature")
        return round(value, 1)
    if index in FLAGS:
        if len(data) not in (1, 2, 4) or data[0] not in (0, 1):
            raise ValueError("Invalid flag")
        return bool(data[0])
    if index == 0x0C:
        return struct.unpack("<H", data)[0]
    if index == 0x12:
        # Aire 500 can return trailing bytes after a power cycle.
        if not 1 <= len(data) <= 4:
            raise ValueError("Invalid dial register length")
        return data[0]
    if index in (0x0F, 0x19) and data:
        if index == 0x19:
            return data[0]
        return MODES[data[0]]
    (raw,) = struct.unpack("<i", data)
    if index == 0x01:
        if raw < 0:
            raise ValueError("Invalid intensity")
        return min(100, raw / 4)
    if index in (0x13, 0x14, 0x15):
        if not 0 <= raw <= 1024:  # 1111 indicates a valve fault.
            raise ValueError("Invalid valve position")
        return round((1024 - raw) * 100 / 1024, 1)
    if index == 0x0D and raw >= 0:
        return CYCLES[raw]
    if index == 0x11:
        return raw
    raise ValueError("Invalid register value")


async def async_read_metadata(client: BleakClient) -> dict[str, str]:
    """Read optional META strings once per connection, without visiting the URL."""
    info: dict[str, str] = {}
    for index in (0x01, 0x02, 0x0E):
        uuid = f"7877ff{index:02x}-93d5-4f70-b4ac-ec360a6944c9"
        try:
            async with asyncio.timeout(5):
                raw = await client.read_gatt_char(uuid)
            value = raw.rstrip(b"\x00").decode("ascii").strip()
        except (*BLE_ERRORS, UnicodeDecodeError) as err:
            _LOGGER.debug("Cannot read META %02x: %s", index, type(err).__name__)
            if not client.is_connected or isinstance(err, TimeoutError):
                break
            continue
        if index == 0x01 and re.fullmatch(r"[0-9][0-9. -]{1,63}", value):
            info["sw_version"] = value
        elif index == 0x02 and re.fullmatch(r"[A-Z]{2}[0-9]{6}", value):
            info["serial_number"] = value
        elif index == 0x0E and (match := re.search(r"/AIRE_([0-9]{3})/", value, re.I)):
            info["model"] = f"Aire {match[1]}"
    return info


async def async_read_all(
    client: BleakClient, *, keys: set[str] | None = None
) -> Readings:
    """Serialize GATT requests and keep good readings if an extra register fails."""
    result: Readings = {}
    if keys is None or "stove_temperature" in keys:
        result["stove_temperature"] = await async_read_connected(client)
    for index, key in REGISTERS.items():
        if keys is not None and key not in keys:
            continue
        uuid = (
            "7877ff0c-93d5-4f70-b4ac-ec360a6944c9"
            if index == 0x0C
            else f"85c7ff{index:02x}-c814-4363-9cfa-b4469459dc22"
        )
        try:
            async with asyncio.timeout(5):
                data = await client.read_gatt_char(uuid)
            if index == 0x12:
                _LOGGER.debug("Dial position (DATA 12) raw: %s", data.hex(" "))
            result[key] = decode(index, data)
        except BleakCharacteristicNotFoundError:
            _LOGGER.debug("Missing characteristic %s", key)
        except (*BLE_ERRORS, ValueError, IndexError, struct.error) as err:
            if not client.is_connected:
                raise ConnectionError("Stove disconnected") from err
            _LOGGER.debug("Cannot read %s: %r", key, err)
            if isinstance(err, TimeoutError):
                break
    if "error_code" in result:
        result["fault"] = result["error_code"] not in NO_FAULT
    return result
