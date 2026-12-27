"""Tests for Climate Alert, run on the real Home Assistant core."""

from datetime import datetime, timedelta
import json
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import SupportsResponse
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.climate_alert import transfer
from custom_components.climate_alert.const import DOMAIN
from custom_components.climate_alert.texts import build_message

BERLIN = ZoneInfo("Europe/Berlin")
SATELLITE = "assist_satellite.kitchen"
TV = "media_player.tv"
OPTIONS = {
    "players": [SATELLITE, TV],
    "tts_entity": "tts.google",
    "tts_language": "zh-CN",
    "message_language": "zh",
    "notify_targets": ["notify.my_phone"],
}


def room(name="儿童房", key="kid", **extra):
    data = {
        "name": name,
        "temperature_sensor": f"sensor.{key}_t",
        "humidity_sensor": f"sensor.{key}_h",
        "duration": 10,
        **extra,
    }
    return {
        "data": data,
        "subentry_type": "room",
        "title": name,
        "unique_id": None,
    }


@pytest.fixture(autouse=True)
async def base(hass, enable_custom_integrations, freezer):
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(datetime(2026, 12, 28, 12, 0, tzinfo=BERLIN))


@pytest.fixture
def calls(hass):
    log = []

    def recorder(kind):
        async def handler(call):
            log.append((kind, dict(call.data)))

        return handler

    hass.services.async_register("assist_satellite", "announce", recorder("satellite"))
    hass.services.async_register("tts", "speak", recorder("tts"))
    hass.services.async_register("notify", "my_phone", recorder("phone"))
    hass.states.async_set(SATELLITE, "idle", {"friendly_name": "Kitchen"})
    hass.states.async_set(TV, "idle", {"friendly_name": "TV"})
    hass.states.async_set("tts.google", "unknown")
    return log


def sensors(hass, key="kid", t="21", h="50"):
    hass.states.async_set(f"sensor.{key}_t", t, {"unit_of_measurement": "°C"})
    hass.states.async_set(f"sensor.{key}_h", h, {"unit_of_measurement": "%"})


async def setup(hass, *rooms, options=None):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="温湿度警报",
        options=options or OPTIONS,
        subentries_data=list(rooms) or [room()],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def go(hass, freezer, minutes):
    """Let time pass minute by minute."""
    for _ in range(minutes):
        freezer.tick(timedelta(minutes=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()


def eid(hass, platform, entry, key, name=None):
    base_id = entry.entry_id
    if name:
        base_id = next(
            i for i, s in entry.subentries.items() if s.data["name"] == name
        )
    found = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{base_id}_{key}")
    assert found, (platform, key, name)
    return found


async def act(hass, domain, service, entity_id, **data):
    await hass.services.async_call(
        domain, service, {"entity_id": entity_id, **data}, blocking=True
    )
    await hass.async_block_till_done()


async def test_alarm_after_duration_then_repeat_then_end(hass, calls, freezer):
    sensors(hass, h="68")
    entry = await setup(hass)
    sensor = eid(hass, "binary_sensor", entry, "active", "儿童房")
    await go(hass, freezer, 9)
    assert not calls and hass.states.get(sensor).state == "off"
    await go(hass, freezer, 2)
    assert calls == [
        ("satellite", {"entity_id": [SATELLITE] if isinstance(calls[0][1]["entity_id"], list) else SATELLITE,
                       "message": "注意，儿童房湿度68%，超过65%。请开窗通风。"})
    ]
    assert hass.states.get(sensor).state == "on"
    assert hass.states.get(sensor).attributes["reasons"] == ["hum_high"]
    await go(hass, freezer, 118)
    assert len(calls) == 1
    await go(hass, freezer, 3)
    assert len(calls) == 2
    # Slightly back under the limit: still active, but nothing wrong is said
    sensors(hass, h="64")
    await go(hass, freezer, 125)
    assert hass.states.get(sensor).state == "on" and len(calls) == 2
    sensors(hass, h="60")
    await go(hass, freezer, 125)
    assert hass.states.get(sensor).state == "off" and len(calls) == 2


async def test_short_peak_is_ignored(hass, calls, freezer):
    sensors(hass, h="80")
    await setup(hass, room(duration=30))
    await go(hass, freezer, 25)
    sensors(hass, h="55")
    await go(hass, freezer, 1)
    sensors(hass, h="80")
    await go(hass, freezer, 25)
    assert not calls


async def test_temperature_limits_and_equal_is_fine(hass, calls, freezer):
    sensors(hass, t="17", h="65")
    await setup(hass)
    await go(hass, freezer, 20)
    assert not calls
    sensors(hass, t="16.5", h="65")
    await go(hass, freezer, 12)
    assert calls[0][1]["message"] == "注意，儿童房温度16.5度，低于17度。请检查暖气和窗户。"


async def test_rooms_are_merged(hass, calls, freezer):
    sensors(hass, "kid", h="68")
    sensors(hass, "study", h="70.4")
    await setup(hass, room(), room("书房", "study"))
    await go(hass, freezer, 12)
    assert len(calls) == 1
    assert (
        calls[0][1]["message"]
        == "注意，儿童房湿度68%，超过65%；书房湿度70.4%，超过65%。请开窗通风。"
    )


async def test_later_alarm_joins_the_next_reminder(hass, calls, freezer):
    sensors(hass, "kid", h="68")
    sensors(hass, "study", h="50")
    await setup(hass, room(), room("书房", "study"))
    await go(hass, freezer, 40)
    sensors(hass, "study", h="70")
    await go(hass, freezer, 12)
    assert len(calls) == 2 and "儿童房" not in calls[1][1]["message"]
    await go(hass, freezer, 85)
    assert len(calls) == 3
    assert "儿童房" in calls[2][1]["message"] and "书房" in calls[2][1]["message"]


async def test_quiet_hours_silent_then_summary(hass, calls, freezer):
    freezer.move_to(datetime(2026, 12, 28, 19, 30, tzinfo=BERLIN))
    sensors(hass, h="68")
    await setup(hass)
    await go(hass, freezer, 12)
    assert len(calls) == 1  # 19:42
    await go(hass, freezer, 60 * 13 + 15)  # until 08:57
    assert len(calls) == 1
    await go(hass, freezer, 5)
    assert len(calls) == 2


async def test_quiet_hours_phone_only_when_enabled(hass, calls, freezer):
    freezer.move_to(datetime(2026, 12, 28, 21, 0, tzinfo=BERLIN))
    sensors(hass, h="68")
    entry = await setup(hass)
    await go(hass, freezer, 15)
    assert not calls
    await act(hass, "switch", "turn_on", eid(hass, "switch", entry, "phone_in_quiet"))
    await go(hass, freezer, 2)
    assert calls == [
        ("phone", {"title": "温湿度警报", "message": "注意，儿童房湿度68%，超过65%。请开窗通风。"})
    ]
    await go(hass, freezer, 60)
    assert len(calls) == 1


async def test_quiet_hours_can_be_changed(hass, calls, freezer):
    freezer.move_to(datetime(2026, 12, 28, 21, 0, tzinfo=BERLIN))
    sensors(hass, h="68")
    entry = await setup(hass)
    await act(hass, "time", "set_value", eid(hass, "time", entry, "quiet_start"), time="22:00:00")
    await go(hass, freezer, 12)
    assert len(calls) == 1
    await act(hass, "switch", "turn_off", eid(hass, "switch", entry, "quiet"))
    await go(hass, freezer, 121)
    assert len(calls) == 2


async def test_room_switch_and_main_switch(hass, calls, freezer):
    sensors(hass, "kid", h="68")
    sensors(hass, "study", h="70")
    entry = await setup(hass, room(), room("书房", "study"))
    await act(hass, "switch", "turn_off", eid(hass, "switch", entry, "enabled", "儿童房"))
    await go(hass, freezer, 12)
    assert len(calls) == 1 and "儿童房" not in calls[0][1]["message"]
    await act(hass, "switch", "turn_off", eid(hass, "switch", entry, "master"))
    await go(hass, freezer, 200)
    assert len(calls) == 1


async def test_new_limit_counts_at_once(hass, calls, freezer):
    sensors(hass, h="68")
    entry = await setup(hass)
    await go(hass, freezer, 12)
    active = eid(hass, "binary_sensor", entry, "active", "儿童房")
    assert hass.states.get(active).state == "on"
    await act(hass, "number", "set_value", eid(hass, "number", entry, "hum_high", "儿童房"), value=69)
    assert hass.states.get(active).state == "off"


@pytest.mark.parametrize("bad", ["unavailable", "unknown", "nan", "abc"])
async def test_offline_sensor_is_no_alarm(hass, calls, freezer, bad):
    sensors(hass, t=bad, h=bad)
    await setup(hass)
    await go(hass, freezer, 20)
    assert not calls


async def test_sensor_goes_offline_during_alarm(hass, calls, freezer):
    sensors(hass, h="68")
    entry = await setup(hass)
    await go(hass, freezer, 12)
    sensors(hass, h="unavailable")
    await go(hass, freezer, 130)
    assert len(calls) == 1
    assert hass.states.get(eid(hass, "binary_sensor", entry, "active", "儿童房")).state == "off"


async def test_fahrenheit_sensor(hass, calls, freezer):
    sensors(hass)
    hass.states.async_set("sensor.kid_t", "59", {"unit_of_measurement": "°F"})
    await setup(hass)
    await go(hass, freezer, 12)
    assert "温度15度" in calls[0][1]["message"]


async def test_player_choice_and_fallback(hass, calls, freezer):
    sensors(hass, h="68")
    entry = await setup(hass)
    select = eid(hass, "select", entry, "player")
    assert hass.states.get(select).state == "Kitchen"
    await act(hass, "select", "select_option", select, option="TV")
    await go(hass, freezer, 12)
    assert calls[-1][0] == "tts"
    assert calls[-1][1]["language"] == "zh-CN"
    assert calls[-1][1]["media_player_entity_id"] in (TV, [TV])
    hass.states.async_set(TV, "unavailable")
    await go(hass, freezer, 121)
    assert calls[-1][0] == "satellite"


async def test_failed_announcement_is_retried(hass, calls, freezer):
    sensors(hass, h="68")
    hass.states.async_set(TV, "unavailable")
    tries = []

    async def fail(call):
        tries.append(1)
        raise HomeAssistantError("busy")

    hass.services.async_register("assist_satellite", "announce", fail)
    await setup(hass)
    await go(hass, freezer, 13)
    assert len(tries) == 1
    await go(hass, freezer, 5)
    assert len(tries) == 2


async def test_test_button_speaks_in_quiet_hours(hass, calls, freezer):
    freezer.move_to(datetime(2026, 12, 28, 23, 0, tzinfo=BERLIN))
    sensors(hass)
    entry = await setup(hass)
    button = eid(hass, "button", entry, "test")
    await act(hass, "button", "press", button)
    assert calls[0][1]["message"] == "这是温湿度警报的测试播报。"
    hass.states.async_set(SATELLITE, "unavailable")
    hass.states.async_set(TV, "unavailable")
    with pytest.raises(HomeAssistantError):
        await act(hass, "button", "press", button)


async def test_settings_survive_reload(hass, calls, freezer):
    sensors(hass, h="68")
    entry = await setup(hass)
    number = eid(hass, "number", entry, "hum_high", "儿童房")
    await go(hass, freezer, 12)
    await act(hass, "number", "set_value", number, value=60)
    await act(hass, "switch", "turn_off", eid(hass, "switch", entry, "quiet"))
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert float(hass.states.get(number).state) == 60
    assert hass.states.get(eid(hass, "switch", entry, "quiet")).state == "off"
    await go(hass, freezer, 30)
    assert len(calls) == 1  # no second announcement only because of the reload


async def test_names_and_devices(hass, calls):
    sensors(hass)
    entry = await setup(hass)
    state = hass.states.get(eid(hass, "switch", entry, "enabled", "儿童房"))
    assert state.name == "儿童房 警报"
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert {d.name for d in devices} == {"儿童房", "温湿度警报"}


async def test_room_with_one_sensor(hass, calls, freezer):
    sensors(hass, h="68")
    data = room()
    del data["data"]["temperature_sensor"]
    entry = await setup(hass, data)
    await go(hass, freezer, 12)
    assert len(calls) == 1
    registry = er.async_get(hass)
    sub = next(iter(entry.subentries))
    assert registry.async_get_entity_id("number", DOMAIN, f"{sub}_temp_low") is None


async def test_export_import_round_trip(hass, calls, freezer):
    sensors(hass, "kid", h="50")
    sensors(hass, "study", h="50")
    entry = await setup(hass, room(), room("书房", "study", duration=30))
    await act(hass, "number", "set_value", eid(hass, "number", entry, "hum_high", "书房"), value=71)
    await act(hass, "time", "set_value", eid(hass, "time", entry, "quiet_end"), time="08:15:00")
    exported = json.loads(transfer.export_json(entry.runtime_data))

    # Change things, then import: values return, the extra room goes
    await act(hass, "number", "set_value", eid(hass, "number", entry, "hum_high", "书房"), value=40)
    await act(hass, "time", "set_value", eid(hass, "time", entry, "quiet_end"), time="06:00:00")
    hass.config_entries.async_add_subentry(
        entry,
        config_entries.ConfigSubentry(
            data=room("多余", "x")["data"], subentry_type="room", title="多余", unique_id=None
        ),
    )
    await hass.async_block_till_done()
    assert len(entry.runtime_data.rooms) == 3
    result = await hass.services.async_call(
        DOMAIN, "import_config", {"data": exported, "replace": True},
        blocking=True, return_response=True,
    )
    await hass.async_block_till_done()
    assert result == {"rooms": 2, "removed": 1, "missing": []}
    assert json.loads(transfer.export_json(entry.runtime_data)) == exported
    names = {d.name for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)}
    assert "多余" not in names
    await go(hass, freezer, 2)
    assert json.loads(transfer.export_json(entry.runtime_data)) == exported
    assert hass.services.supports_response(DOMAIN, "export_config") is SupportsResponse.ONLY


async def test_import_on_other_system(hass, calls):
    """Unknown devices are left out, unknown sensors are reported."""
    entry = await setup(hass, room())
    data = transfer.parse(json.dumps({
        "format": DOMAIN, "version": 1,
        "options": {"players": ["media_player.gone"], "tts_entity": "tts.gone"},
        "rooms": [{"name": "Bad", "humidity_sensor": "sensor.gone"}],
    }))
    result = await transfer.async_import(hass, entry.runtime_data, data, False)
    await hass.async_block_till_done()
    assert result["missing"] == ["sensor.gone"]
    assert entry.options["players"] == OPTIONS["players"]
    assert {r.name for r in entry.runtime_data.rooms.values()} == {"儿童房", "Bad"}


@pytest.mark.parametrize("raw", [
    "nope", "[]", '{"format":"x","version":1,"rooms":[]}',
    '{"format":"climate_alert","version":1,"rooms":[{"name":"A"}]}',
    '{"format":"climate_alert","version":1,"rooms":[{"name":"A","humidity_sensor":"sensor.a","temp_low":30}]}',
    '{"format":"climate_alert","version":1,"rooms":[{"name":"A","humidity_sensor":"sensor.a"},{"name":"A","humidity_sensor":"sensor.a"}]}',
])
def test_bad_import(raw):
    with pytest.raises(vol.Invalid):
        transfer.parse(raw)


async def test_config_flow_and_room_flow(hass, calls):
    sensors(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"message_language": "zh", "players": [TV]}
    )
    assert result["errors"] == {"tts_entity": "tts_required"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], OPTIONS)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entry = result["result"]

    flow = hass.config_entries.subentries
    result = await flow.async_init((entry.entry_id, "room"), context={"source": "user"})
    base_input = {"name": "卧室", "duration": 10, "temp_low": 17, "temp_high": 26, "hum_high": 65}
    result = await flow.async_configure(result["flow_id"], base_input)
    assert result["errors"] == {"base": "sensor_required"}
    result = await flow.async_configure(
        result["flow_id"], {**base_input, "humidity_sensor": "sensor.kid_h", "temp_low": 30}
    )
    assert result["errors"] == {"temp_low": "limits"}
    result = await flow.async_configure(
        result["flow_id"],
        {**base_input, "humidity_sensor": "sensor.kid_h", "temperature_sensor": "sensor.kid_t"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert len(entry.runtime_data.rooms) == 1

    # Edit: new name, temperature sensor removed; the limit set by hand stays
    await act(hass, "number", "set_value", eid(hass, "number", entry, "hum_high", "卧室"), value=72)
    sub = next(iter(entry.subentries))
    result = await flow.async_init(
        (entry.entry_id, "room"), context={"source": "reconfigure", "subentry_id": sub}
    )
    result = await flow.async_configure(
        result["flow_id"], {"name": "主卧", "duration": 15, "humidity_sensor": "sensor.kid_h"}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    new = entry.runtime_data.rooms[sub]
    assert new.name == "主卧" and new.temp_sensor is None and new.settings["hum_high"] == 72


async def test_options_menu(hass, calls, tmp_path):
    sensors(hass)
    entry = await setup(hass)
    flow = hass.config_entries.options
    with patch.object(hass.config, "path", lambda *p: str(tmp_path.joinpath(*p))):
        result = await flow.async_init(entry.entry_id)
        assert result["type"] is FlowResultType.MENU
        result = await flow.async_configure(result["flow_id"], {"next_step_id": "export"})
        text = (tmp_path / "climate_alert_export.json").read_text(encoding="utf-8")
        assert json.loads(text)["rooms"][0]["name"] == "儿童房"
        result = await flow.async_configure(result["flow_id"], {})
        assert result["reason"] == "done"

        result = await flow.async_init(entry.entry_id)
        result = await flow.async_configure(result["flow_id"], {"next_step_id": "import"})
        result = await flow.async_configure(result["flow_id"], {"text": "{}", "replace": False})
        assert result["errors"] == {"base": "invalid_import"}
        result = await flow.async_configure(result["flow_id"], {"text": text, "replace": False})
        assert result["reason"] == "imported"
        await hass.async_block_till_done()

        result = await flow.async_init(entry.entry_id)
        result = await flow.async_configure(result["flow_id"], {"next_step_id": "import"})
        upload = tmp_path / "upload.json"
        upload.write_text(text, encoding="utf-8")
        with patch(
            "custom_components.climate_alert.config_flow.process_uploaded_file"
        ) as uploaded:
            uploaded.return_value.__enter__.return_value = upload
            result = await flow.async_configure(
                result["flow_id"],
                {"file": "a" * 8 + "-" + "1111-1111-1111-" + "a" * 12, "replace": True},
            )
        assert result["reason"] == "imported"
        await hass.async_block_till_done()
    assert len(entry.runtime_data.rooms) == 1


async def test_dashboard_uses_real_entities(hass, calls):
    from homeassistant.util.yaml import parse_yaml

    sensors(hass)
    entry = await setup(hass)
    view = parse_yaml(transfer.dashboard_yaml(hass, entry.runtime_data))
    used = [
        row["entity"]
        for section in view["sections"]
        for card in section["cards"]
        for row in card["entities"]
    ]
    assert len(used) == 8 + 7
    assert all(hass.states.get(entity) is not None for entity in used)


async def test_remove_entry(hass, calls, hass_storage):
    sensors(hass)
    entry = await setup(hass)
    await act(hass, "switch", "turn_off", eid(hass, "switch", entry, "quiet"))
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert DOMAIN not in hass_storage


def test_messages_other_languages():
    alarms = [("Bad", "hum_high", 76.4, 75.0), ("Flur", "temp_low", -0.5, 17.0)]
    assert build_message("de", alarms) == (
        "Achtung. Bad: 76,4 % Luftfeuchte, über 75 %; Flur: minus 0,5 Grad, unter 17 Grad. "
        "Bitte Heizung und Fenster prüfen. Bitte lüften."
    )
    assert build_message("en", alarms[:1]).endswith("Please open a window.")
