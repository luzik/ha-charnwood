"""Exercise the integration with Home Assistant and a simulated BLE transport."""

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, call, patch

from bleak.exc import BleakCharacteristicNotFoundError, BleakError

from custom_components import charnwood
from custom_components.charnwood import ble, config_flow, sensor
from custom_components.charnwood.const import (
    DOMAIN,
    SERVICE_UUIDS,
    STOVE_TEMPERATURE_UUID,
)
from homeassistant import config_entries
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import AbortFlow, FlowResultType
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.device_registry import format_mac

ADDRESS = "AA:BB:CC:DD:EE:FF"
READING = bytes.fromhex("1d 01 00 00")  # 285 °C


class TestProtocol(unittest.TestCase):
    """Verify the single supported measurement and service matchers."""

    def test_decoding(self):
        self.assertEqual(ble.decode_temperature(READING), 285)
        self.assertEqual(ble.decode_temperature(bytearray(4)), 0)
        self.assertEqual(ble.decode_temperature(b"\xfe\xff\xff\xff"), -2)
        for data in (b"", bytes(3), bytes(5), (1501).to_bytes(4, "little")):
            with (
                self.subTest(data=data),
                self.assertRaises(ble.InvalidTemperatureError),
            ):
                ble.decode_temperature(data)

    def test_manifest(self):
        manifest = json.loads(
            Path(charnwood.__file__).with_name("manifest.json").read_text()
        )
        self.assertEqual(
            {m["service_uuid"] for m in manifest["bluetooth"] if m["connectable"]},
            SERVICE_UUIDS,
        )
        self.assertIn("bluetooth_adapters", manifest["dependencies"])


class TestCharnwood(unittest.IsolatedAsyncioTestCase):
    """Use a temporary HA context without starting hardware or network services."""

    async def asyncSetUp(self):
        self.hass = HomeAssistant(self.enterContext(TemporaryDirectory()))
        self.hass.config_entries = MagicMock(spec=config_entries.ConfigEntries)
        self.hass.config_entries.flow = MagicMock()
        self.hass.config_entries.async_entry_for_domain_unique_id.return_value = None
        self.device = SimpleNamespace(address=ADDRESS)
        self.find = self.enterContext(
            patch.object(
                ble.bluetooth, "async_ble_device_from_address", return_value=self.device
            )
        )
        self.client = AsyncMock()
        self.client.is_connected = True
        self.client.read_gatt_char.return_value = READING
        self.connect = self.enterContext(
            patch.object(ble, "establish_connection", return_value=self.client)
        )
        self.flow = config_flow.CharnwoodConfigFlow()
        self.flow.hass = self.hass
        self.flow.context = {"source": config_entries.SOURCE_BLUETOOTH}
        self.flow.handler = DOMAIN

    async def test_read_only(self):
        self.assertEqual(await ble.async_read_temperature(self.hass, ADDRESS), 285)
        self.find.assert_called_once_with(self.hass, ADDRESS, connectable=True)
        self.assertIs(self.connect.call_args.args[1], self.device)
        self.assertFalse(self.connect.call_args.kwargs["pair"])
        self.assertEqual(
            self.client.method_calls,
            [call.read_gatt_char(STOVE_TEMPERATURE_UUID), call.disconnect()],
        )

    async def test_disconnect_on_error_or_cancellation(self):
        for error in (TimeoutError, BleakError, asyncio.CancelledError):
            with self.subTest(error=error):
                self.client.reset_mock()
                self.client.read_gatt_char.side_effect = error
                with self.assertRaises(error):
                    await ble.async_read_temperature(self.hass, ADDRESS)
                self.client.disconnect.assert_awaited_once()

    async def test_manual_selection(self):
        self.flow.context = {"source": config_entries.SOURCE_USER}
        stove = SimpleNamespace(
            address=ADDRESS, name="Aire", service_uuids=SERVICE_UUIDS
        )
        other = SimpleNamespace(
            address="AA:BB:CC:DD:EE:01", name="TV", service_uuids=[]
        )
        with patch.object(ble.bluetooth, "async_discovered_service_info") as scan:
            scan.return_value = [other]
            self.assertEqual(
                (await self.flow.async_step_user())["reason"], "no_devices_found"
            )
            scan.return_value = [stove, other]
            self.assertEqual((await self.flow.async_step_user())["step_id"], "confirm")
            scan.return_value.append(
                SimpleNamespace(
                    address="AA:BB:CC:DD:EE:02", name="Charnwood", service_uuids=[]
                )
            )
            result = await self.flow.async_step_user()
            scan.assert_called_with(self.hass, connectable=True)
        with self.assertRaises(config_flow.vol.Invalid):
            result["data_schema"]({CONF_ADDRESS: other.address})
        form = await self.flow.async_step_user({CONF_ADDRESS: ADDRESS})
        self.assertEqual(form["step_id"], "confirm")
        self.connect.assert_not_awaited()

    async def _probe(self):
        result = await self.flow.async_step_confirm({})
        self.assertEqual(result["type"], FlowResultType.SHOW_PROGRESS)
        await result["progress_task"]
        result = await self.flow.async_step_connect()
        return result["step_id"]

    async def test_discovery_and_pairing(self):
        result = await self.flow.async_step_bluetooth(self.device)
        self.assertEqual(result["step_id"], "confirm")
        self.assertNotIn("pair", result["data_schema"]({}))
        self.connect.assert_not_awaited()
        self.client.read_gatt_char.side_effect = [BleakError("authentication"), READING]
        self.assertEqual(await self._probe(), "confirm")
        self.assertTrue(self.connect.call_args.kwargs["pair"])
        result = await self.flow.async_step_confirm()
        self.assertEqual(result["errors"]["base"], "cannot_connect")
        self.assertEqual(await self._probe(), "finish")
        self.assertTrue(self.connect.call_args.kwargs["pair"])
        result = await self.flow.async_step_finish()
        self.assertEqual(result["data"], {CONF_ADDRESS: ADDRESS, "pair": True})
        self.assertEqual(self.flow.unique_id, format_mac(ADDRESS))
        self.assertEqual(self.client.disconnect.await_count, 2)

    async def test_failed_validation(self):
        await self.flow.async_step_bluetooth(self.device)
        for error, expected in (
            (
                BleakCharacteristicNotFoundError(STOVE_TEMPERATURE_UUID),
                "missing_characteristic",
            ),
            (NotImplementedError(), "pairing_unsupported"),
            (BleakError("pairing"), "cannot_connect"),
            (b"\x00", "invalid_temperature"),
        ):
            with self.subTest(error=error):
                self.client.read_gatt_char.side_effect = [error]
                self.assertEqual(await self._probe(), "confirm")
                result = await self.flow.async_step_confirm()
                self.assertEqual(result["errors"]["base"], expected)

    async def test_duplicate(self):
        self.hass.config_entries.async_entry_for_domain_unique_id.return_value = (
            MagicMock()
        )
        with self.assertRaises(AbortFlow) as raised:
            await self.flow.async_step_bluetooth(self.device)
        self.assertEqual(raised.exception.reason, "already_configured")
        self.connect.assert_not_awaited()

    def _entry(self):
        return config_entries.ConfigEntry(
            domain=DOMAIN,
            data={CONF_ADDRESS: ADDRESS},
            discovery_keys=MappingProxyType({}),
            minor_version=1,
            options={},
            source=config_entries.SOURCE_USER,
            state=config_entries.ConfigEntryState.SETUP_IN_PROGRESS,
            subentries_data=(),
            title="Charnwood EEFF",
            unique_id=format_mac(ADDRESS),
            version=1,
        )

    async def test_retry_when_unreachable_at_startup(self):
        self.find.return_value = None
        with self.assertRaises(ConfigEntryNotReady):
            await charnwood.async_setup_entry(self.hass, self._entry())
        self.connect.assert_not_awaited()

    async def test_sensor_availability_and_recovery(self):
        entry = self._entry()
        await charnwood.async_setup_entry(self.hass, entry)
        coordinator = entry.runtime_data
        self.addAsyncCleanup(coordinator.async_shutdown)
        entities = []
        await sensor.async_setup_entry(self.hass, entry, entities.extend)
        entity = entities[0]
        self.assertEqual(len(entities), 18)
        self.assertEqual(entity.native_value, 285)
        self.assertEqual(entity.native_unit_of_measurement, "°C")
        self.assertEqual(entity.device_class, "temperature")
        self.assertEqual(entity.state_class, "measurement")
        self.assertEqual(coordinator.update_interval.total_seconds(), 10)
        await coordinator.async_refresh()
        self.connect.assert_awaited_once()
        self.client.disconnect.assert_not_awaited()
        self.client.is_connected = False
        self.find.return_value = None
        with self.assertLogs(coordinator.logger):
            await coordinator.async_refresh()
        self.assertFalse(entity.available)
        self.client.is_connected = True
        self.find.return_value = self.device
        self.client.read_gatt_char.return_value = (286).to_bytes(4, "little")
        await coordinator.async_refresh()
        self.assertTrue(entity.available)
        self.assertEqual(entity.native_value, 286)
        self.assertTrue(all(c.kwargs["pair"] for c in self.connect.call_args_list))
        self.assertEqual(self.connect.await_count, 2)
        await charnwood.async_unload_entry(self.hass, entry)
        self.hass.config_entries.async_unload_platforms.assert_awaited_once()

    async def test_extra_registers(self):
        from custom_components.charnwood.readings import async_read_all, decode

        self.assertEqual(decode(2, bytes.fromhex("0000ac41")), 21.5)
        self.assertEqual(decode(0x14, (256).to_bytes(4, "little")), 75)
        for code, phase in (
            (10, "test"),
            (11, "overfire"),
            (12, "standby"),
            (18, "lighting_e"),
        ):
            self.assertEqual(decode(0x0D, code.to_bytes(4, "little")), phase)
        self.assertEqual(decode(0x0F, bytes([1])), "room_temperature")
        self.assertEqual(decode(0x12, bytes([5])), 5)
        self.assertEqual(decode(0x12, bytes([1, 2])), 1)
        for invalid in (b"", bytes(5)):
            with self.assertRaises(ValueError):
                decode(0x12, invalid)
        self.assertEqual(decode(0x0C, bytes([1, 2])), 513)

        def read(uuid):
            if uuid == STOVE_TEMPERATURE_UUID:
                return READING
            if uuid.startswith("85c7ff04"):
                return bytes([1])
            if uuid.startswith("85c7ff11"):
                return bytes([192, 0, 0, 0])
            raise BleakCharacteristicNotFoundError(uuid)

        self.client.read_gatt_char.side_effect = read
        self.assertEqual(
            await async_read_all(self.client),
            {
                "stove_temperature": 285,
                "door_open": True,
                "error_code": 192,
                "fault": False,
            },
        )
        self.client.write_gatt_char.assert_not_called()

    async def test_dial_after_power_cycle(self):
        from custom_components.charnwood.readings import async_read_all

        self.client.read_gatt_char.return_value = bytearray.fromhex("03 00 00 00")
        with self.assertLogs("custom_components.charnwood.readings", "DEBUG") as logs:
            data = await async_read_all(self.client, keys={"dial_position"})
        self.assertEqual(data, {"dial_position": 3})
        self.assertIn("03 00 00 00", logs.output[0])
        self.client.write_gatt_char.assert_not_called()

    @patch("custom_components.charnwood.coordinator.SETTLE_SECONDS", 0)
    async def test_control(self):
        from custom_components.charnwood import coordinator as module
        from custom_components.charnwood.number import CharnwoodNumber
        from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

        entry = self._entry()
        await charnwood.async_setup_entry(self.hass, entry)
        c = entry.runtime_data
        self.addAsyncCleanup(c.async_close)
        self.addAsyncCleanup(c.async_shutdown)
        level = CharnwoodNumber(entry, "dial_position")
        target = CharnwoodNumber(entry, "setpoint")
        write = self.client.write_gatt_char
        before = dict(
            mode="automatic",
            setpoint=22.0,
            dial_position=3,
            special_mode=0,
            fault=False,
            door_open=False,
            overfire=False,
            burn_cycle="lighting_e",
        )
        with patch.object(module, "async_read_all", return_value=before) as read:
            for entity, value in [
                (level, 6),
                (level, 2.5),
                (target, 23),
                (target, 22.1),
            ]:
                with self.assertRaises(ServiceValidationError):
                    await entity.async_set_native_value(value)
            for key in ("door_open", "overfire", "fault"):
                read.return_value = {**before, key: True}
                with self.assertRaises(ServiceValidationError):
                    await level.async_set_native_value(4)
            write.assert_not_awaited()
            read.side_effect = [before, {**before, "dial_position": 4}]
            await level.async_set_native_value(4)
            self.assertEqual(level.native_value, 4)
            write.assert_awaited_once_with(
                "85c7ff12-c814-4363-9cfa-b4469459dc22", bytes([4]), response=True
            )
            room = {**before, "mode": "room_temperature", "dial_position": 13}
            read.side_effect = [room, {**room, "setpoint": 22.5, "dial_position": 14}]
            await asyncio.gather(
                *(target.async_set_native_value(v) for v in (21.5, 22, 22.5))
            )
            self.assertEqual(write.await_count, 2)
            self.assertEqual(target.native_value, 22.5)
            write.assert_awaited_with(
                "85c7ff03-c814-4363-9cfa-b4469459dc22",
                bytes.fromhex("0000b441"),
                response=True,
            )
            read.side_effect = [before, before]
            with self.assertRaises(HomeAssistantError):
                await level.async_set_native_value(5)
            self.assertEqual(write.await_count, 3)
            write.side_effect = TimeoutError()
            read.side_effect = [before]
            with self.assertRaises(HomeAssistantError):
                await level.async_set_native_value(5)
            self.assertEqual(write.await_count, 4)

    async def test_room_mode_retains_burn_level(self):
        from custom_components.charnwood.coordinator import can_adjust

        data = dict(
            mode="room_temperature",
            setpoint=24.0,
            dial_position=5,
            special_mode=0,
            fault=False,
            door_open=False,
            overfire=False,
            burn_cycle="lighting_e",
        )
        self.assertTrue(can_adjust(data, "setpoint"))
        self.assertFalse(can_adjust(data, "dial_position"))
        for dial in (0, 6, 99, None):
            self.assertFalse(can_adjust({**data, "dial_position": dial}, "setpoint"))

    async def test_daily_controls(self):
        from custom_components.charnwood import coordinator as module
        from custom_components.charnwood.select import CharnwoodMode
        from custom_components.charnwood.switch import CharnwoodSwitch
        from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

        entry = self._entry()
        await charnwood.async_setup_entry(self.hass, entry)
        c = entry.runtime_data
        self.addAsyncCleanup(c.async_close)
        self.addAsyncCleanup(c.async_shutdown)
        mode = CharnwoodMode(entry, "mode")
        before = dict(
            mode="automatic",
            setpoint=24.0,
            dial_position=1,
            special_mode=0,
            fault=False,
            door_open=False,
            overfire=False,
            burn_cycle="lighting_e",
            overnight=False,
            fuel_alert=False,
        )
        write = self.client.write_gatt_char

        async def settle(seconds):
            self.assertEqual(seconds, 6)
            self.assertEqual(write.await_count % 3, 0)
            if write.await_count == 3:
                self.assertEqual(read.await_count, 2)  # Blocked attempt and preflight.

        with (
            patch.object(module, "async_read_all") as read,
            patch.object(module.asyncio, "sleep", side_effect=settle) as wait,
        ):
            with self.assertRaises(ServiceValidationError):
                await mode.async_select_option("invalid")
            read.return_value = {**before, "overfire": True}
            with self.assertRaises(ServiceValidationError):
                await mode.async_select_option("room_temperature")
            write.assert_not_called()
            room = {**before, "mode": "room_temperature"}
            read.side_effect = [before, room, room, before]
            await mode.async_select_option("room_temperature")
            wait.assert_awaited_once_with(6)
            self.assertEqual(mode.current_option, "room_temperature")
            uuid = "85c7ff0f-c814-4363-9cfa-b4469459dc22"
            temp_uuid = "85c7ff03-c814-4363-9cfa-b4469459dc22"
            dial_uuid = "85c7ff12-c814-4363-9cfa-b4469459dc22"
            self.assertEqual(
                write.await_args_list,
                [
                    call(uuid, bytes([1]), response=True),
                    call(dial_uuid, bytes([1]), response=True),
                    call(temp_uuid, bytes.fromhex("0000c041"), response=True),
                ],
            )
            await mode.async_select_option("automatic")
            self.assertEqual(mode.current_option, "automatic")
            self.assertEqual(
                write.await_args_list[3:],
                [
                    call(uuid, bytes([0]), response=True),
                    call(dial_uuid, bytes([1]), response=True),
                    call(temp_uuid, bytes.fromhex("0000c041"), response=True),
                ],
            )
            read.side_effect = [room]
            with self.assertLogs(module._LOGGER, level="WARNING") as logs:
                await c._async_update_data()
            self.assertIn("expected automatic, read room_temperature", logs.output[0])
            self.assertEqual(write.await_count, 6)
            read.side_effect = [room, {**before, "dial_position": 3}]
            with self.assertRaises(HomeAssistantError):
                await mode.async_select_option("automatic")
            self.assertEqual(write.await_count, 9)
            read.side_effect = [before, {**room, "setpoint": 23.0}]
            with self.assertRaises(HomeAssistantError):
                await mode.async_select_option("room_temperature")
            self.assertEqual(write.await_count, 12)
            for key, prefix, length in (
                ("overnight", "85c7ff07", 2),
                ("fuel_alert", "85c7ff17", 1),
            ):
                switch = CharnwoodSwitch(entry, key)
                on = {**before, key: True}
                read.side_effect = [before, on, on, before]
                await switch.async_turn_on()
                self.assertTrue(switch.is_on)
                self.assertTrue(write.await_args.args[0].startswith(prefix))
                self.assertEqual(
                    write.await_args.args[1], (1).to_bytes(length, "little")
                )
                await switch.async_turn_off()
                self.assertFalse(switch.is_on)
                self.assertEqual(write.await_args.args[1], bytes(length))

        with (
            patch.object(module, "async_read_all") as read,
            patch.object(module.asyncio, "sleep") as wait,
        ):
            write.reset_mock()
            changed = {**before, "dial_position": 4}
            read.side_effect = [before, changed]
            await c.async_adjust("dial_position", 4)
            self.assertEqual(wait.await_args_list, [call(0.7), call(1)])
            self.assertEqual(c.data["dial_position"], 4)
            read.side_effect = [room, room, {**room, "setpoint": 23.5}]
            await c.async_adjust("setpoint", 23.5)
            self.assertEqual(wait.await_count, 5)
            self.assertEqual(c.data["setpoint"], 23.5)
            self.assertEqual(write.await_count, 2)

    @patch("custom_components.charnwood.coordinator.SETTLE_SECONDS", 0)
    async def test_service_air(self):
        from custom_components.charnwood import coordinator as module
        from custom_components.charnwood.select import CharnwoodMode
        from custom_components.charnwood.number import CharnwoodNumber
        from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

        entry = self._entry()
        await charnwood.async_setup_entry(self.hass, entry)
        c = entry.runtime_data
        self.addAsyncCleanup(c.async_close)
        self.addAsyncCleanup(c.async_shutdown)
        mode = CharnwoodMode(entry, "mode")
        air = CharnwoodNumber(entry, "test_air")
        write = self.client.write_gatt_char
        cold = dict(
            mode="automatic",
            setpoint=24.0,
            dial_position=1,
            special_mode=0,
            fault=False,
            door_open=False,
            overfire=False,
            burn_cycle="standby",
            stove_temperature=22,
        )
        test = dict(cold, mode="test", burn_cycle="test", dial_position=50)
        adjusted = dict(test, dial_position=25)
        c.async_set_updated_data(cold)
        self.assertIn("test", mode.options)
        for data, key, target in ((cold, "mode", "test"), (test, "test_air", 25)):
            blocked = dict(data, burn_cycle="overfire")
            self.assertFalse(module.can_adjust(blocked, key, target))
        self.assertFalse(air.available)
        hot = dict(cold, burn_cycle="lighting_e", stove_temperature=255)
        self.assertFalse(module.can_adjust(hot, "mode", "test"))
        self.assertTrue(module.can_adjust(hot, "mode", "room_temperature"))
        self.assertFalse(module.can_adjust(dict(test, mode="automatic"), "test_air"))
        for temp in (None, 0, 41, 300):
            self.assertFalse(
                module.can_adjust(dict(cold, stove_temperature=temp), "mode", "test")
            )
            self.assertFalse(
                module.can_adjust(dict(test, stove_temperature=temp), "test_air")
            )
        for key in ("door_open", "overfire", "fault"):
            self.assertFalse(module.can_adjust(dict(test, **{key: True}), "test_air"))
        for n in (-1, 0.5, 101, True):
            self.assertFalse(module.valid_setting("test_air", n))
        for n in (0, 100):
            self.assertTrue(module.valid_setting("test_air", n))
        with patch.object(module, "async_read_all") as read:
            read.return_value = cold
            with self.assertRaises(ServiceValidationError):
                await air.async_set_native_value(25)
            write.assert_not_called()
            with self.assertRaises(HomeAssistantError):
                await mode.async_select_option("test")
            self.assertEqual(write.await_count, 1)
            write.reset_mock()
            read.side_effect = [cold, test, test, test, adjusted, adjusted, cold]
            await mode.async_select_option("test")
            self.assertTrue(air.available)
            self.assertEqual(air.native_value, 50)
            self.assertFalse(module.can_adjust(test, "dial_position"))
            await air.async_set_native_value(25)
            self.assertEqual(air.native_value, 25)
            await mode.async_select_option("automatic")
            self.assertFalse(air.available)
            self.assertEqual(
                [(x.args[0][6:8], x.args[1].hex()) for x in write.await_args_list],
                [
                    ("0f", "02"),
                    ("12", "32"),
                    ("03", "0000c041"),
                    ("12", "19"),
                    ("0f", "00"),
                    ("12", "01"),
                    ("03", "0000c041"),
                ],
            )

    def test_adapter_tracks_allocation_not_best_signal(self):
        slot = SimpleNamespace(source="proxy", allocated=[ADDRESS])
        proxy = SimpleNamespace(source="proxy", name="private")
        paths = [
            SimpleNamespace(
                scanner=SimpleNamespace(source="other"),
                advertisement=SimpleNamespace(rssi=-40),
            ),
            SimpleNamespace(scanner=proxy, advertisement=SimpleNamespace(rssi=-85)),
        ]
        with (
            patch.object(ble, "get_manager") as manager,
            patch.object(ble.bluetooth, "async_scanner_by_source", return_value=proxy),
            patch.object(
                ble.bluetooth, "async_scanner_devices_by_address", return_value=paths
            ),
        ):
            allocations = manager.return_value.async_current_allocations
            allocations.return_value = [slot]
            self.assertEqual(
                ble.connection_info(self.hass, ADDRESS),
                {"ble_adapter": "private", "rssi": -85},
            )
            paths.pop()
            self.assertEqual(
                ble.connection_info(self.hass, ADDRESS), {"ble_adapter": "private"}
            )
            allocations.return_value = [
                slot,
                SimpleNamespace(source="other", allocated=[ADDRESS]),
            ]
            self.assertEqual(ble.connection_info(self.hass, ADDRESS), {})

    def test_control_reasons(self):
        from custom_components.charnwood.coordinator import control_status, can_adjust

        data = dict(
            mode="automatic",
            door_open=False,
            overfire=False,
            fault=False,
            special_mode=0,
            burn_cycle="lighting_e",
            dial_position=3,
            setpoint=23,
        )
        self.assertEqual(control_status(data), "available")
        for reason, changes in (
            ("door", dict(door_open=True)),
            ("fault", dict(fault=True)),
            ("overfire", dict(overfire=True)),
            ("inactive", dict(burn_cycle="startup")),
            ("missing", dict(fault=None)),
            ("special", dict(special_mode=1)),
            ("dial", dict(dial_position=99)),
        ):
            sample = data | changes
            self.assertEqual(control_status(sample), reason)
            self.assertFalse(can_adjust(sample, "dial_position"))
