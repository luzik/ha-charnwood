"""Load the custom component in an isolated HA instance with Bluetooth mocked."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import custom_components
from custom_components import charnwood
from custom_components.charnwood import ble, diagnostics
from custom_components.charnwood.const import DOMAIN
from homeassistant import bootstrap, config_entries, loader
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import (
    device_registry as dr,
)
from homeassistant.helpers import (
    entity_registry as er,
)
from homeassistant.helpers import (
    translation,
)


class TestSetup(unittest.IsolatedAsyncioTestCase):
    """Run the full config flow and sensor lifecycle without a real stove."""

    async def test_setup_and_unload(self):
        config_dir = self.enterContext(TemporaryDirectory())
        components = Path(config_dir, "custom_components")
        components.mkdir()
        (components / DOMAIN).symlink_to(Path(charnwood.__file__).parent)
        self.enterContext(
            patch.object(custom_components, "__path__", [str(components)])
        )
        hass = HomeAssistant(config_dir)
        hass.config.skip_pip = True
        loader.async_setup(hass)
        hass.config_entries = config_entries.ConfigEntries(hass, {})
        self.assertIn(DOMAIN, await loader.async_get_custom_components(hass))
        self.assertTrue(await bootstrap.async_load_base_functionality(hass))
        for dependency in ("bluetooth", "bluetooth_adapters", "frontend", "http"):
            hass.config.components.add(dependency)
        hass.http = AsyncMock()
        register = self.enterContext(
            patch.object(charnwood.frontend, "add_extra_js_url")
        )

        matchers = await loader.async_get_bluetooth(hass)
        self.assertEqual(len([m for m in matchers if m["domain"] == DOMAIN]), 2)
        for language in ("pl", "en"):
            texts = await translation.async_get_translations(
                hass, language, "config", [DOMAIN]
            )
            self.assertIn("component.charnwood.config.step.confirm.description", texts)

        address = "AA:BB:CC:DD:EE:FF"
        device = SimpleNamespace(address=address)
        self.enterContext(
            patch.object(
                ble.bluetooth, "async_ble_device_from_address", return_value=device
            )
        )
        client = AsyncMock()
        client.is_connected = True
        metadata = {
            "7877ff01": b"2.3.84 - 2.1.80 ",
            "7877ff02": b"ZZ000000",
            "7877ff0e": (
                b"https://www.charnwood.com/files/documents/control_updates/"
                b"Noah/release/v1.2/AIRE_500/EUROPE\x00"
            ),
        }
        client.read_gatt_char.side_effect = lambda uuid: metadata.get(
            uuid[:8], (285).to_bytes(4, "little")
        )
        connect = self.enterContext(
            patch.object(ble, "establish_connection", return_value=client)
        )
        flows = hass.config_entries.flow
        form = await flows.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_BLUETOOTH}, data=device
        )
        self.assertEqual(form["step_id"], "confirm")
        connect.assert_not_awaited()
        flow_id = form["flow_id"]
        progress = await flows.async_configure(flow_id, {})
        self.assertEqual(progress["type"], FlowResultType.SHOW_PROGRESS)
        await hass.async_block_till_done()
        result = await flows.async_configure(flow_id)
        self.assertEqual(result["type"], FlowResultType.CREATE_ENTRY)
        await hass.async_block_till_done()

        entry = result["result"]
        self.assertEqual(entry.state, config_entries.ConfigEntryState.LOADED)
        hass.http.async_register_static_paths.assert_awaited_once()
        resource = hass.http.async_register_static_paths.await_args.args[0][0]
        self.assertTrue(Path(resource.path).is_file())
        version = (await loader.async_get_integration(hass, DOMAIN)).version
        register.assert_called_once_with(hass, f"{resource.url_path}?v={version}")
        self.assertEqual(
            [c.kwargs["pair"] for c in connect.call_args_list], [True, True]
        )
        (stove,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
        entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        self.assertEqual(entry.title, "Charnwood Aire 500")
        self.assertEqual(stove.name, entry.title)
        self.assertEqual(stove.model, "Aire 500")
        self.assertEqual(stove.serial_number, "ZZ000000")
        self.assertEqual(stove.sw_version, "2.3.84 - 2.1.80")
        self.assertEqual(len(entities), 31)
        entry.runtime_data.data["ble_adapter"] = "Private proxy"
        snapshot = await diagnostics.async_get_config_entry_diagnostics(hass, entry)
        self.assertEqual(snapshot["model"], "Aire 500")
        self.assertEqual(snapshot["last_readings"]["stove_temperature"], 285)
        for private in (address, "ZZ000000", "Private proxy", entry.entry_id):
            self.assertNotIn(private, json.dumps(snapshot))
        entity = next(e for e in entities if e.unique_id.endswith("_stove_temperature"))
        self.assertEqual(entity.device_id, stove.id)
        self.assertEqual(hass.states.get(entity.entity_id).state, "285")
        client.read_gatt_char.side_effect = None
        client.read_gatt_char.return_value = (287).to_bytes(4, "little")
        await entry.runtime_data.async_refresh()
        self.assertEqual(hass.states.get(entity.entity_id).state, "287")
        for prefix in metadata:
            self.assertEqual(
                sum(
                    c.args[0].startswith(prefix)
                    for c in client.read_gatt_char.call_args_list
                ),
                1,
            )
        self.assertEqual(connect.await_count, 2)
        client.disconnect.assert_awaited_once()
        self.assertEqual({e.device_id for e in entities}, {stove.id})
        self.assertEqual(sum(e.entity_id.startswith("switch.") for e in entities), 2)
        self.assertEqual(sum(e.entity_id.startswith("number.") for e in entities), 3)
        self.assertEqual(sum(e.entity_id.startswith("select.") for e in entities), 1)
        hass.config_entries.async_update_entry(entry, title="Salon")
        replacement = AsyncMock()
        replacement.is_connected = True
        metadata["7877ff01"] = b"2.3.85 - 2.1.80"
        metadata["7877ff02"] = b"not a serial"
        replacement.read_gatt_char.side_effect = lambda uuid: metadata.get(
            uuid[:8], (288).to_bytes(4, "little")
        )
        client.is_connected = False
        connect.return_value = replacement
        await entry.runtime_data.async_refresh()
        updated = dr.async_get(hass).async_get(stove.id)
        self.assertEqual(updated.name, "Salon")
        self.assertEqual(updated.serial_number, "ZZ000000")
        self.assertEqual(updated.sw_version, "2.3.85 - 2.1.80")
        self.assertEqual(hass.states.get(entity.entity_id).state, "288")
        replacement.write_gatt_char.assert_not_called()
        client.write_gatt_char.assert_not_called()
        self.assertTrue(await hass.config_entries.async_unload(entry.entry_id))
        await hass.async_block_till_done()
        self.assertEqual(client.disconnect.await_count, 2)
