# Charnwood for Home Assistant

[![Checks](https://github.com/luzik/ha-charnwood/actions/workflows/checks.yml/badge.svg)](https://github.com/luzik/ha-charnwood/actions/workflows/checks.yml)
[![Version](https://img.shields.io/badge/version-0.8.4-blue)](custom_components/charnwood/manifest.json)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.12.2%2B-18bcf2)](hacs.json)
[![MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[Polski](README.pl.md)

Monitor and control a Charnwood I-Blu stove over local Bluetooth Low Energy. Home Assistant connects directly through a Bluetooth adapter or an active ESPHome Bluetooth proxy. No account, MQTT broker, cloud service or additional daemon is needed.

This independent community integration is unaffiliated with Charnwood.

<img src="docs/stove-light.png" width="47%" alt="Charnwood · Automatic"> <img src="docs/stove-dark.png" width="47%" alt="Charnwood · Thermostat">

*Dashboard previews with sample data in light and dark themes.*

## Stove compatibility

Charnwood lists these four models for its [Charnwood Control](https://play.google.com/store/apps/details?id=com.charnwood.charnwoodcontrol_v2) app. This integration may work across the whole group of I-Blu stoves, but the shared app does not guarantee identical BLE protocols.

| Model | Integration testing | Firmware |
| --- | --- | --- |
| Aire 500 Intelligent | Confirmed with HA 2026.12.2 and ESPHome Bluetooth Proxy | `2.3.84 - 2.1.80` |
| Aire 300 Intelligent | Unverified | — |
| Aire 700 Intelligent | Unverified | — |
| Skye E700 | Unverified | — |

Using another model or firmware? [Share your results](https://github.com/luzik/ha-charnwood/issues/new), even if discovery fails. Please include the model, firmware, adapter or proxy, and whether discovery, pairing and temperature readings worked. Omit serial numbers and Bluetooth addresses. Start with readings only on unverified models.

## Installation

Download via HACS first. After restarting Home Assistant, use the second button.

[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=luzik&repository=ha-charnwood&category=integration)
[![Add integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=charnwood)

1. In HACS, open **Custom repositories**. Add `https://github.com/luzik/ha-charnwood` as an **Integration**, then download Charnwood. For manual installation, copy `custom_components/charnwood` to your Home Assistant `custom_components` folder.
2. Restart Home Assistant. Under **Settings → Bluetooth**, check that a connectable adapter can see the stove. A proxy needs a free active connection slot for the persistent connection.
3. Open **Settings → Devices & services** and confirm the discovered stove, or select **Add integration → Charnwood** and choose its address.
4. If the stove button flashes blue, press it to confirm pairing. An existing bond may reconnect without flashing. Home Assistant checks the firebox temperature during setup.
5. Open the device to see readings and controls. Setup does not adjust the stove.

Home Assistant chooses the Bluetooth adapter. Switching proxies may require pairing again. The stove may replace an older unused pairing. Removing the integration does not clear stored Bluetooth bonds. For updates, keep the existing entry and restart Home Assistant.

## Charnwood dashboard card

After restarting Home Assistant and setting up the stove, refresh your browser or reopen the app. Edit a dashboard and select **Add card → Charnwood**. A single stove is selected automatically. For multiple stoves, choose the device in the editor and save one card per stove. The integration registers the JavaScript resource automatically.

Tap a reading, combustion phase or active mode for details and available history. Choose a burn level (1–5) or temperature using the slider and tap **Set** to send one command. The ± buttons adjust by one step. Expand the lower section to toggle extended burn and check valve positions. Service mode is excluded from the card.

For five pairs of burn phases, HA and the card omit the E suffix on electronic phases (codes 18–22). The corresponding phases (1, 2, 4, 5, 8) carry a P for “passive”. This display convention does not establish whether the controller is inactive.

## Everyday use

The integration polls every 10 seconds. It reads firebox, room and board temperatures, the thermostat target, combustion phase and intensity, valve positions, burn timer, mode, dial, door, refuel indicators and controller status. Device details come from optional BLE metadata. The update URL is parsed locally to identify the model.

- Automatic mode exposes burn levels 1–5. Room temperature mode exposes 16–30°C in 0.5°C steps.
- Switching between these modes preserves both settings read immediately before the change.
- Extended burn and fuel alerts have separate switches.
- Regular adjustments require a suitable burn phase, closed door and valid readings without alarms. The mode selector also requires a valid burn level.

Use controls under direct supervision. Avoid simultaneous commands from the mobile app and Home Assistant. Quick numeric changes are grouped over 0.7 seconds. Mode changes use three sequential writes and can partially apply if interrupted. The card shows the requested change while waiting. Burn level and target temperature are checked one second after writing and, if still unconfirmed, again around six seconds after writing. Mode changes retain the six-second verification delay. A failed verification does not trigger a retry. Check the physical stove before another attempt. The integration does not replace alarms or stove safety systems.

### Experimental service mode

**Only for supervised servicing of a completely cold, extinguished stove. Never automate this function.** The BLE sequence has only been simulated. Read the [manufacturer's instructions, pages 6–7](https://www.charnwood.com/files/documents/instructions/aire300-500-700.pdf#page=6).

The integration limits entry to standby or sleep with a firebox reading of 1–40°C and the safety checks above. This extra software check cannot rule out embers. After confirming test mode it requests **50%** air. The 0–100% control is a single shared setting. Individual valve readings are read-only. Exiting through HA restores the stored level, defaulting to 3 when no previous level is known. According to the manual, opening the door returns the controller to automatic mode.

## Diagnostics and troubleshooting

- Check **Adjustment status** for the reason the current mode's primary control is unavailable.
- The active adapter is shown only when HA reports a unique connection allocation. RSSI is the last advertisement seen by that adapter. It can disappear during a healthy connection.
- Controller code descriptions group known values. Include the numeric code when reporting a problem.
- If discovery fails, try manual selection and check Bluetooth coverage, active slots and pairing support. Missing optional readings do not prevent other sensors from working.
- Use **Download diagnostics** on the integration entry. The component omits MAC addresses, serial numbers, adapter names and raw exceptions. Review the entire file before sharing it. Do not upload Bluetooth captures or private HA configuration.

For bug reports include the stove model, firmware, Home Assistant version, adapter type, steps to reproduce and expected behavior.

## Development

From the repository root in a Home Assistant Python environment, run
`python3 -B -m unittest discover -s tests -v`. The tests simulate BLE and do not contact a stove.

## Credits

Thanks to [OpenWood](https://github.com/trougnouf/openwood/blob/main/PROTOCOL.md) for documenting the BLE protocol. This integration runs independently of OpenWood. The [brand icon](https://www.charnwood.com/wp-content/uploads/2026/07/cropped-favicon.webp) comes from Charnwood.
