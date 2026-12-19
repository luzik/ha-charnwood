"""Read the Charnwood firebox temperature over Home Assistant's BLE adapters."""

import asyncio
import logging

import bleak
from habluetooth import get_manager
from bleak.exc import BleakDeviceNotFoundError, BleakError
from bleak_retry_connector import establish_connection

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant

from .const import STOVE_TEMPERATURE_UUID

_LOGGER = logging.getLogger(__name__)
BLE_ERRORS = (BleakError, OSError, EOFError)


class InvalidTemperatureError(ValueError):
    """The stove returned an invalid temperature measurement."""


def decode_temperature(data: bytes | bytearray) -> int:
    """Decode DATA 00, a signed little-endian temperature in whole °C."""
    if len(data) != 4:
        raise InvalidTemperatureError(f"Expected 4 bytes, got {len(data)}")
    temperature = int.from_bytes(data, "little", signed=True)
    # The vendor app substitutes a display value above 1500 °C. Do not record it.
    if not -273 <= temperature <= 1500:
        raise InvalidTemperatureError(f"Invalid firebox temperature: {temperature}")
    return temperature


async def async_connect(
    hass: HomeAssistant, address: str, *, pair: bool = False
) -> bleak.BleakClient:
    """Resolve the current HA route and establish a new BLE session."""
    device = bluetooth.async_ble_device_from_address(hass, address, connectable=True)
    if device is None:
        raise BleakDeviceNotFoundError(address, "No connectable adapter sees the stove")

    # Resolve BleakClient at connection time so HA can route it through a proxy.
    _LOGGER.debug("Connecting to %s (pair=%s)", address, pair)
    async with asyncio.timeout(45):
        return await establish_connection(
            bleak.BleakClient,
            device,
            f"Charnwood {address}",
            max_attempts=1 if pair else 2,
            pair=pair,
        )


async def async_read_connected(client: bleak.BleakClient) -> int:
    """Read DATA 00 without starting another connection."""
    async with asyncio.timeout(10):
        data = await client.read_gatt_char(STOVE_TEMPERATURE_UUID)
    _LOGGER.debug("Firebox temperature (DATA 00): %s", data.hex())
    return decode_temperature(data)


async def async_disconnect(client: bleak.BleakClient) -> None:
    """Release the active connection slot even after a failed read."""
    try:
        async with asyncio.timeout(10):
            await client.disconnect()
    except BLE_ERRORS:
        _LOGGER.debug("Error disconnecting from stove", exc_info=True)


async def async_read_temperature(
    hass: HomeAssistant, address: str, *, pair: bool = False
) -> int:
    """Probe the stove while the configuration flow owns the connection."""
    client = await async_connect(hass, address, pair=pair)
    try:
        return await async_read_connected(client)
    finally:
        await async_disconnect(client)


def connection_info(hass: HomeAssistant, address: str) -> dict[str, str | int]:
    """Match a unique allocated slot to its scanner, without active BLE requests."""
    try:
        sources = {
            slot.source
            for slot in get_manager().async_current_allocations() or ()
            if address in slot.allocated
        }
        if len(sources) != 1:
            return {}
        source = sources.pop()
        scanner = bluetooth.async_scanner_by_source(hass, source)
        if scanner is None:
            return {}
        info: dict[str, str | int] = {"ble_adapter": scanner.name}
        for path in bluetooth.async_scanner_devices_by_address(hass, address):
            if path.scanner.source == source:
                rssi = path.advertisement.rssi
                if isinstance(rssi, int) and -127 <= rssi <= 20:
                    info["rssi"] = rssi
                break
        return info
    except (AttributeError, RuntimeError, KeyError):
        _LOGGER.debug("Bluetooth slot information unavailable", exc_info=True)
        return {}
