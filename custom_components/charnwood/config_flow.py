"""Discover and validate a Charnwood stove from the Home Assistant UI."""

import asyncio
import logging
from typing import Any

from bleak.exc import BleakCharacteristicNotFoundError, BleakDeviceNotFoundError
import voluptuous as vol

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ADDRESS
from homeassistant.helpers.device_registry import format_mac

from .ble import BLE_ERRORS, InvalidTemperatureError, async_read_temperature
from .const import CONF_PAIR, DOMAIN, SERVICE_UUIDS

_LOGGER = logging.getLogger(__name__)


class CharnwoodConfigFlow(ConfigFlow, domain=DOMAIN):
    """Validate a temperature read before creating the entry."""

    VERSION = 1
    _address: str
    _probe: asyncio.Task[str | None]
    _error: str | None = None

    async def async_step_bluetooth(
        self, discovery_info: bluetooth.BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        """Ask for confirmation without connecting during discovery."""
        self._address = discovery_info.address
        await self.async_set_unique_id(format_mac(self._address))
        self._abort_if_unique_id_configured()
        _LOGGER.info("Discovered Charnwood stove at %s", self._address)
        self.context["title_placeholders"] = {"address": self._address}
        return await self.async_step_confirm()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Offer nearby stoves, including those advertising only a name."""
        if user_input is not None:
            self._address = user_input[CONF_ADDRESS]
            # A passive discovery flow may already be waiting for confirmation.
            await self.async_set_unique_id(
                format_mac(self._address), raise_on_progress=False
            )
            self._abort_if_unique_id_configured()
            return await self.async_step_confirm()

        configured = self._async_current_ids(include_ignore=False)
        devices = {
            info.address: f"{info.name} ({info.address})"
            for info in bluetooth.async_discovered_service_info(
                self.hass, connectable=True
            )
            if format_mac(info.address) not in configured
            and (
                not SERVICE_UUIDS.isdisjoint(info.service_uuids)
                or info.name.startswith("Charnwood")
            )
        }
        if not devices:
            _LOGGER.info("No new Charnwood stoves visible to connectable adapters")
            return self.async_abort(reason="no_devices_found")
        if len(devices) == 1:
            return await self.async_step_user({CONF_ADDRESS: next(iter(devices))})
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_ADDRESS): vol.In(devices)}),
        )

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm before opening an encrypted connection."""
        if user_input is not None:
            self._abort_if_unique_id_configured()
            self._probe = self.hass.async_create_task(
                self._async_probe(), eager_start=False
            )
            return await self.async_step_connect()

        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            description_placeholders={"address": self._address},
            errors={"base": self._error} if self._error else {},
        )

    async def _async_probe(self) -> str | None:
        """Test the same GATT read used during polling."""
        _LOGGER.info("Testing Charnwood %s", self._address)
        try:
            temperature = await async_read_temperature(
                self.hass, self._address, pair=True
            )
        except BleakDeviceNotFoundError:
            return "not_in_range"
        except BleakCharacteristicNotFoundError:
            return "missing_characteristic"
        except InvalidTemperatureError as err:
            _LOGGER.warning("Invalid reading from %s: %s", self._address, err)
            return "invalid_temperature"
        except NotImplementedError:
            return "pairing_unsupported"
        except BLE_ERRORS as err:
            _LOGGER.warning("BLE probe failed for %s: %r", self._address, err)
            return "cannot_connect"
        _LOGGER.info("Charnwood %s reported %s °C", self._address, temperature)
        return None

    async def async_step_connect(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Keep the button instructions visible while the connection is pending."""
        if not self._probe.done():
            return self.async_show_progress(
                step_id="connect",
                progress_action="connecting",
                progress_task=self._probe,
            )
        self._error = self._probe.result()
        if self._error:
            _LOGGER.info("Setup failed for %s: %s", self._address, self._error)
        return self.async_show_progress_done(
            next_step_id="confirm" if self._error else "finish"
        )

    async def async_step_finish(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Save the address and connection mode without Bluetooth keys."""
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=f"Charnwood {self._address[-5:].replace(':', '')}",
            data={CONF_ADDRESS: self._address, CONF_PAIR: True},
        )
