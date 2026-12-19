"""Poll a Charnwood stove on behalf of its entities."""

import asyncio
import logging
import struct
from time import monotonic

from bleak import BleakClient

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .ble import (
    BLE_ERRORS,
    InvalidTemperatureError,
    async_connect,
    async_disconnect,
    connection_info,
)
from .const import CONF_PAIR, DOMAIN, UPDATE_INTERVAL
from .readings import CYCLES, MODES, Readings, async_read_all, async_read_metadata

_LOGGER = logging.getLogger(__name__)


SETTINGS = {"mode", "dial_position", "setpoint"}
CHECKS = SETTINGS | {
    "door_open",
    "overfire",
    "special_mode",
    "error_code",
    "fault",
    "burn_cycle",
}
SETTLE_SECONDS = 6  # Final notifications arrived about 5.2 s after a write.
TEST_START = 50
TOGGLES = {"overnight": 0x07, "fuel_alert": 0x17}


def valid_setting(key: str, value: object) -> bool:
    if key in TOGGLES:
        return isinstance(value, bool)
    if key == "mode":
        return value in MODES
    if type(value) not in (int, float):
        return False
    if key == "test_air":
        return 0 <= value <= 100 and value % 1 == 0
    if key == "dial_position":
        return 1 <= value <= 5 and value % 1 == 0
    return key == "setpoint" and 16 <= value <= 30 and value % 0.5 == 0


def test_ready(data: Readings) -> bool:
    """Conservative service guard. Zero can be a startup placeholder."""
    temp = data.get("stove_temperature")
    return (
        type(temp) in (int, float)
        and 1 <= temp <= 40
        and data.get("burn_cycle") in ("standby", "sleep", "test")
    )


def _interlock(data: Readings) -> str | None:
    """Shared safety checks for all controls."""
    if data.get("overfire") is True:
        return "overfire"
    if data.get("fault") is True:
        return "fault"
    if data.get("door_open") is True:
        return "door"
    if data.get("special_mode") not in (0, None):
        return "special"
    if (
        data.get("mode") not in MODES
        or data.get("special_mode") != 0
        or any(data.get(k) is not False for k in ("door_open", "overfire", "fault"))
        or data.get("burn_cycle") not in CYCLES
    ):
        return "missing"
    return None


def control_status(data: Readings) -> str:
    """Explain availability of the current mode's primary control."""
    if reason := _interlock(data):
        return reason
    if data["mode"] == "test":
        if not test_ready(data):
            return "service_locked"
        field = "test_air"
    elif data["burn_cycle"] not in (*CYCLES[1:10], *CYCLES[18:]):
        return "inactive"
    else:
        field = "dial_position" if data["mode"] == "automatic" else "setpoint"
    if data.get("dial_position") is None or (
        field != "test_air" and not valid_setting("setpoint", data.get("setpoint"))
    ):
        return "missing"
    return "available" if can_adjust(data, field) else "dial"


def can_adjust(data: Readings, key: str, target: object = None) -> bool:
    """Fail closed on missing status or alarms."""
    if _interlock(data):
        return False
    mode = data.get("mode")
    level = data.get("dial_position")
    if mode == "test":
        if key == "mode":
            return valid_setting("setpoint", data.get("setpoint")) and data.get(
                "burn_cycle"
            ) in ("test", "standby", "sleep", *CYCLES[1:10], *CYCLES[18:])
        return key == "test_air" and test_ready(data) and valid_setting(key, level)
    if target == "test" or (key == "mode" and target is None and test_ready(data)):
        return (
            key == "mode"
            and test_ready(data)
            and valid_setting("dial_position", level)
            and valid_setting("setpoint", data.get("setpoint"))
        )
    if data.get("burn_cycle") not in (*CYCLES[1:10], *CYCLES[18:]):
        return False
    if key in TOGGLES:
        return isinstance(data.get(key), bool)
    if not valid_setting("setpoint", data.get("setpoint")):
        return False
    has_level = valid_setting("dial_position", level)
    if key == "mode":
        # Never use a thermostat tick as a combustion level.
        return has_level
    if key == "dial_position":
        return mode == "automatic" and has_level
    return (
        key == "setpoint"
        and mode == "room_temperature"
        and (has_level or level == (float(data["setpoint"]) - 16) * 2 + 1)
    )


def command(
    key: str, value: float | bool | str, before: Readings
) -> list[tuple[int, bytes]]:
    """Encode only the supported user settings after validation."""
    if key in TOGGLES:
        return [
            (
                TOGGLES[key],
                bytes([int(value), 0]) if key == "overnight" else bytes([int(value)]),
            )
        ]
    if key in ("dial_position", "test_air"):
        return [(0x12, bytes([int(value)]))]
    if key == "setpoint":
        return [(0x03, struct.pack("<f", float(value)))]
    # Charnwood Control writes mode first, then both settings in this order.
    return [
        (0x0F, bytes([MODES.index(value)])),
        (0x12, bytes([int(before["dial_position"])])),
        (0x03, struct.pack("<f", float(before["setpoint"]))),
    ]


class CharnwoodCoordinator(DataUpdateCoordinator[Readings]):
    """Coordinate periodic temperature reads for one stove."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Set up polling for this config entry."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=UPDATE_INTERVAL,
            always_update=False,
        )
        self.metadata: dict[str, str] = {}
        self.address: str = entry.data[CONF_ADDRESS]
        # The original MVP did not store the pairing selection.
        self._pair: bool = entry.data.get(CONF_PAIR, True)
        self._client: BleakClient | None = None
        self._lock = asyncio.Lock()
        self.last_error_type: str | None = None
        self._closed = False
        self._pretest_level = 3  # Default automatic level if test started outside HA.
        self._latest: dict[str, object] = {}
        self._pending_mode: tuple[str, float] | None = None

    def _update_metadata(self, info: dict[str, str]) -> None:
        """Keep custom names and refresh the device registry on reconnection."""
        if not info:
            return
        entry = self.config_entry
        assert entry is not None
        if model := info.get("model"):
            old_title = f"Charnwood {self.address[-5:].replace(':', '')}"
            if entry.title == old_title:
                self.hass.config_entries.async_update_entry(
                    entry, title=f"Charnwood {model}"
                )
        if self.data is not None:
            registry = dr.async_get(self.hass)
            for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
                if (DOMAIN, self.address) in device.identifiers:
                    registry.async_update_device(device.id, name=entry.title, **info)
        self.metadata.update(info)

    async def _disconnect(self) -> None:
        """Forget the old client before releasing its slot."""
        self._pending_mode = None
        self._latest.clear()
        if client := self._client:
            self._client = None
            await async_disconnect(client)

    async def async_close(self) -> None:
        """Wait for any pending read and prevent reconnecting after unload."""
        self._closed = True
        async with self._lock:
            await self._disconnect()

    async def async_adjust(self, key: str, value: float | bool | str) -> None:
        """One user request, one serialized transaction, no replay on reconnect."""
        token = object()
        field = "dial_position" if key == "test_air" else key
        numeric = field in ("dial_position", "setpoint") and valid_setting(key, value)
        if numeric:
            self._latest[key] = token
            await asyncio.sleep(0.7)
        async with self._lock:
            if numeric and self._latest.get(key) is not token:
                return
            client = self._client
            if (
                self._closed
                or not self.last_update_success
                or client is None
                or not client.is_connected
                or not valid_setting(key, value)
            ):
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key="blocked"
                )
            try:
                keys = CHECKS | {field}
                if key == "test_air" or (key == "mode" and value == "test"):
                    keys.add("stove_temperature")
                before = await async_read_all(client, keys=keys)
                if self._closed or (numeric and self._latest.get(key) is not token):
                    return
                # Drop missing safety readings even if the previous poll had them.
                cached = {k: v for k, v in self.data.items() if k not in keys}
                before = cached | before
                if not can_adjust(before, key, value):
                    self.async_set_updated_data(before)
                    raise ServiceValidationError(
                        translation_domain=DOMAIN, translation_key="blocked"
                    )
                if before[field] == value:
                    self.async_set_updated_data(before)
                    return
                settings = before
                if key == "mode":
                    if value == "test":
                        self._pretest_level = int(before["dial_position"])
                        settings = {**before, "dial_position": TEST_START}
                    elif before["mode"] == "test":
                        settings = {**before, "dial_position": self._pretest_level}
                writes = command(key, value, settings)
                if key == "mode":
                    self._pending_mode = None
                _LOGGER.debug(
                    "Setting %s=%s, previous mode=%s", key, value, before["mode"]
                )
                async with asyncio.timeout(10):
                    for index, payload in writes:
                        if index == 0x12 and key == "mode" and value == "test":
                            status = await async_read_all(client, keys=keys)
                            if self._closed or not can_adjust(status, "test_air"):
                                self.async_set_updated_data(cached | status)
                                raise HomeAssistantError(
                                    translation_domain=DOMAIN,
                                    translation_key="unconfirmed",
                                )
                        await client.write_gatt_char(
                            f"85c7ff{index:02x}-c814-4363-9cfa-b4469459dc22",
                            payload,
                            response=True,
                        )
                        _LOGGER.debug(
                            "GATT 0x%02x acknowledged %s", index, payload.hex()
                        )
                if field in SETTINGS:
                    # A single setting may settle earlier than a mode sequence.
                    deadline = monotonic() + SETTLE_SECONDS
                    if key in ("dial_position", "setpoint") and SETTLE_SECONDS > 1:
                        await asyncio.sleep(1)
                        if not self._closed:
                            early = await async_read_all(client, keys=SETTINGS)
                            if (
                                early.get(field) == value
                                and early.get("mode") == before["mode"]
                                and early.keys() >= SETTINGS
                            ):
                                self.async_set_updated_data(before | early)
                                return
                        await asyncio.sleep(max(0, deadline - monotonic()))
                    else:
                        await asyncio.sleep(SETTLE_SECONDS)
                    if self._closed:
                        raise HomeAssistantError(
                            translation_domain=DOMAIN, translation_key="unconfirmed"
                        )
                verify = SETTINGS | {field}
                if key == "test_air" or (
                    key == "mode" and "test" in (before["mode"], value)
                ):
                    verify = CHECKS | {"stove_temperature"}
                after = {k: v for k, v in before.items() if k not in verify}
                after.update(await async_read_all(client, keys=verify))
                _LOGGER.debug("Readback %s", {k: after.get(k) for k in verify})
                self.async_set_updated_data(after)
                expected_mode = value if key == "mode" else before["mode"]
                if key == "mode" and after.get("mode") != expected_mode:
                    _LOGGER.warning(
                        "Mode check after %s s: expected %s, read %s",
                        SETTLE_SECONDS,
                        expected_mode,
                        after.get("mode"),
                    )
                if (
                    after.get(field) != value
                    or after.get("mode") != expected_mode
                    or (
                        key == "mode"
                        and (
                            after.get("dial_position") != settings["dial_position"]
                            or after.get("setpoint") != before["setpoint"]
                        )
                    )
                ):
                    raise HomeAssistantError(
                        translation_domain=DOMAIN, translation_key="unconfirmed"
                    )
                if key == "mode":
                    self._pending_mode = (str(value), monotonic())
            except (*BLE_ERRORS, InvalidTemperatureError) as err:
                self.last_error_type = type(err).__name__
                self.async_set_update_error(err)
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="unconfirmed"
                ) from err

    async def _async_update_data(self) -> Readings:
        """Request encryption once per connection, then reuse the link."""
        async with self._lock:
            if self._closed:
                raise UpdateFailed("Stove connection closed")
            try:
                new_connection = self._client is None or not self._client.is_connected
                if new_connection:
                    await self._disconnect()
                    self._client = await async_connect(
                        self.hass, self.address, pair=self._pair
                    )
                assert self._client is not None
                if new_connection:
                    self._update_metadata(await async_read_metadata(self._client))
                readings = await async_read_all(self._client)
                readings.update(connection_info(self.hass, self.address))
                if self._pending_mode and "mode" in readings:
                    expected, started = self._pending_mode
                    self._pending_mode = None
                    log = (
                        _LOGGER.debug
                        if readings["mode"] == expected
                        else _LOGGER.warning
                    )
                    log(
                        "Mode check after %.1f s: expected %s, read %s, "
                        "dial=%s, setpoint=%s",
                        monotonic() - started,
                        expected,
                        readings["mode"],
                        readings.get("dial_position"),
                        readings.get("setpoint"),
                    )
                if new_connection:
                    _LOGGER.info(
                        "Connected to %s, firebox %s °C",
                        self.address,
                        readings["stove_temperature"],
                    )
                return readings
            except asyncio.CancelledError:
                await self._disconnect()
                raise
            except (*BLE_ERRORS, NotImplementedError) as err:
                self.last_error_type = type(err).__name__
                await self._disconnect()
                raise UpdateFailed(f"Cannot read {self.address}: {err}") from err
            except InvalidTemperatureError as err:
                self.last_error_type = type(err).__name__
                raise UpdateFailed(str(err)) from err


type CharnwoodConfigEntry = ConfigEntry[CharnwoodCoordinator]
