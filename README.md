# Zigbee Firmware Monitor for Home Assistant

<img src="custom_components/zigbee_firmware_monitor/brand/icon.png" alt="Zigbee Firmware Monitor icon" width="96" align="right">

See the firmware of all your **ZHA** devices in one place, and **why** a device shows "unknown". Block the devices you
never want to update, install new firmware with a progress bar and the time that is left, and get a message on your
phone when there is new firmware or when an update is done.

Nothing is ever installed by itself.

> **Unofficial.** This project is not made or endorsed by Home Assistant, the Connectivity Standards Alliance or any
> maker of Zigbee devices. Zigbee is a trademark of the Connectivity Standards Alliance. The name is used here only to
> say what the integration works with.

It works with Zigbee Home Automation (ZHA), not with Zigbee2MQTT.

## Every device gets a reason

| Status | What it means |
| --- | --- |
| Update available | ZHA has new firmware ready. |
| Up to date | The device runs the newest firmware ZHA knows. |
| Newer firmware exists | The community list has newer firmware, but ZHA does not use that list for this brand. |
| Nothing newer known | The community list knows the device, but has nothing newer. |
| Not in any list | No public list has firmware for the device. |
| Blocked | Never updated: you chose so, it is a safety device, or its new firmware is known to break it. |
| Skipped | You skipped this version in Home Assistant. |
| Not reported yet | The device has not told which firmware it needs. A device on a battery does so when it wakes up. |
| Offline | The device cannot be reached. |

### Always blocked

Some older IKEA lamps (manufacturer 0x117C, image types 0x2200 and 0x2206) can break when they get their newest
firmware. ZHA leaves that firmware out of IKEA's list on purpose
([zigpy issue 1428](https://github.com/zigpy/zigpy/issues/1428)), but other lists still offer it. This integration
always blocks those two types.

Smoke, gas and CO detectors are blocked too, unless you turn that off in the options.

## The card

The card comes with the integration and is loaded on every dashboard; you do not add a resource. Add it with
**Add card → Zigbee Firmware Monitor**, or in YAML:

```yaml
type: custom:zigbee-firmware-monitor-card
```

Tap a device for the reason, its versions and a button to block it. While an update runs, the card shows how far it is
and about how long it still takes. Only administrators see the buttons.

| Option | Default | |
| --- | --- | --- |
| `title` | Zigbee firmware | Empty hides the title. |
| `filter` | attention | `attention` (updates, if there are any) or `all`: what the card starts with. |
| `max_items` | 10 | Devices before "Show more". |
| `show_history` | true | The last updates and how they ended. |

## Installing firmware

- One device at a time. An update takes from ten minutes to a few hours.
- **Device on a battery:** press a button on it first, then install right away. Otherwise it sleeps and does not
  respond. The battery must be at 40% or more. Leave it in.
- Do not restart Home Assistant meanwhile.
- After the last part is sent, the device restarts. It can take some minutes before it reports its new version.
- In rare cases an update breaks a device or changes how it works, and you cannot always go back. If a device works
  well, you do not have to update it.

The update itself is done by ZHA (`update.install`), with ZHA's own firmware lists and checks.

## Entities

| Entity | |
| --- | --- |
| Updates available | How many devices have new firmware; the attributes name them. |
| Blocked | How many devices are never updated. |
| Without firmware information | How many devices ZHA and the lists say nothing about, or that are offline. |
| Install progress / Expected ready | The update that runs now. |
| Check for new firmware (button) | Asks every device now. |

## Options

| Option | Default | |
| --- | --- | --- |
| Never update these devices | | No message and no install button. |
| Never update smoke, gas and CO detectors | on | |
| Skip blocked updates in Home Assistant too | on | When ZHA offers a blocked device new firmware, that version is skipped in Home Assistant, so "Update all" leaves it alone. Unblocking takes the skip away. |
| Use the community firmware list for explanations | on | Reads the [list of the Zigbee2MQTT project](https://github.com/Koenkk/zigbee-OTA) once a day. |
| Phones, New firmware, How an update ended, Page to open | | The messages on your phone (Home Assistant Companion app). |

Events for automations: `zigbee_firmware_monitor_update_available`, `zigbee_firmware_monitor_installed` and
`zigbee_firmware_monitor_failed`.

## Actions

| Action | |
| --- | --- |
| `zigbee_firmware_monitor.get_overview` | Everything the card shows, as a response. |
| `zigbee_firmware_monitor.install` | Install the new firmware on one device, after the checks above. |
| `zigbee_firmware_monitor.set_blocked` | Block a device, or allow updates again with `blocked: false`. |
| `zigbee_firmware_monitor.check` | Ask every device for its firmware now. |

## Installation

1. In HACS, add this repository as a custom repository (type Integration), install **Zigbee Firmware Monitor** and
   restart Home Assistant. Or copy `custom_components/zigbee_firmware_monitor` to your configuration folder.
2. **Settings → Devices & services → Add integration → Zigbee Firmware Monitor**. There is nothing to fill in.

## Good to know

- **Privacy:** the integration only downloads the public list. Nothing about your devices is sent. Diagnostics hold
  makers, models, versions and statuses, never names, addresses or rooms.
- **ZHA's internals:** which firmware a device asks for is only known inside ZHA. The integration reads it, but never
  changes anything there. If a Home Assistant update changes those internals, the card says that some reasons are
  missing; your devices and ZHA are not affected.
- **More lists in ZHA:** ZHA leaves some firmware lists off by default. You can add them in `configuration.yaml`; see
  the [ZHA documentation](https://www.home-assistant.io/integrations/zha/). Be careful with the
  complete community list: without a filter on the maker it also offers firmware that is known to break devices.

## Development

```sh
python tests/test_models.py          # the plain logic, no Home Assistant needed
pip install -r requirements_test.txt
python -m pytest tests -q            # in a real Home Assistant, with a made-up ZHA
```

`tests/card-preview.html` shows the card with made-up data: serve the repository folder with any static web server
and open that page.

## License

MIT. See [LICENSE](LICENSE).
