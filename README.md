# Climate Alert

**English** | [中文](README.zh.md)

A Home Assistant integration that speaks up when a room gets too cold, too warm or too humid.

> "Attention. Bathroom: 78% humidity, above 75%. Please open a window."

## Features

- Separate limits for each room: minimum and maximum temperature, maximum humidity
- A switch for each room, and one for everything
- Speaks on a voice assistant device or any media player; switch devices from the dashboard
- Quiet hours, with an optional phone message instead
- Repeats a reminder until the room is back in range; several rooms are combined into one announcement
- Export and import of all settings as JSON
- Generates a dashboard with your own entities
- Announcements in English, German and Chinese

## Requirements

Home Assistant 2026.10 or newer. The automated tests run on 2026.10.4; the main functions were also checked by hand on 2026.12.3.

## Installation

### HACS

1. HACS → ⋮ → **Custom repositories** → add `https://github.com/codeStruggle/ha-climate-alert`, type **Integration**.
2. Install **Climate Alert** and restart Home Assistant.

### By hand

Copy `custom_components/climate_alert` into `/config/custom_components/` and restart Home Assistant.

## Setup

1. **Settings → Devices & services → Add integration → Climate Alert**. Choose the language and the announcement devices. Media players also need a text-to-speech entity.
2. On the integration page, choose **Add room** for each room.
3. Press **Test announcement** to hear whether the device works.
4. Optional: **Configure → Dashboard** gives you YAML to paste into a new dashboard view.

Limits, switches, quiet hours and the announcement device are ordinary entities, so you can use them on dashboards, in automations and by voice.

## Defaults

| Setting | Default |
| --- | --- |
| Temperature minimum / maximum | 17 °C / 26 °C |
| Humidity maximum | 65 % |
| Alarm only after | 10 minutes (30 works well for bathrooms) |
| Quiet hours | 20:00 – 09:00 |
| Repeat interval | 2 hours |
| Phone message in quiet hours | off |

## How alarms work

- A value must stay beyond its limit for the whole set time. A value equal to the limit is fine.
- An alarm ends only when the value is clearly back in range (0.3 °C or 2 % humidity), so it does not flip on and off around the limit.
- Nothing is spoken during quiet hours. Whatever is still out of range afterwards is announced within a minute.
- A sensor that goes offline never starts an alarm. After 30 minutes offline, an active alarm is dropped.
- If the chosen device is offline or fails, the next one in the list is used. If none works, it tries again after 5 minutes.

## Export and import

**Configure → Export settings** shows the settings and saves them to `/config/climate_alert_export.json`. **Import settings** takes such a file or pasted text. Rooms with the same name are updated, others are added. See [the example](examples/rooms.example.json).

The actions `climate_alert.export_config` and `climate_alert.import_config` do the same from automations and scripts.

An export contains your room names and entity IDs. Check it before you share it.

## Development

```bash
uv venv --python 3.14
uv pip install -r requirements_test.txt
.venv/bin/python -m pytest
```

If the tests fail in `habluetooth`, install the versions Home Assistant ships with, as in [the workflow](.github/workflows/tests.yml).

## License

[MIT](LICENSE)
