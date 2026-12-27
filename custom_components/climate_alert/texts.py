"""Spoken messages and entity names in the language picked in the options.

Entity names follow this language, not the server language, so that they can be
used by voice in the language the household speaks.
"""

from .const import KEY_HUM_HIGH, KEY_TEMP_HIGH, KEY_TEMP_LOW

NAMES = {
    "zh": {
        "device": "温湿度警报",
        "alarm": "警报",
        "active": "正在警报",
        "temp_low": "低温阈值",
        "temp_high": "高温阈值",
        "hum_high": "湿度上限",
        "master": "总开关",
        "quiet": "免打扰",
        "quiet_start": "免打扰开始",
        "quiet_end": "免打扰结束",
        "repeat_hours": "重复提醒间隔",
        "phone_in_quiet": "免打扰时发手机通知",
        "player": "播报设备",
        "test": "测试播报",
    },
    "de": {
        "device": "Klima-Alarm",
        "alarm": "Alarm",
        "active": "Alarm aktiv",
        "temp_low": "Temperatur Minimum",
        "temp_high": "Temperatur Maximum",
        "hum_high": "Luftfeuchte Maximum",
        "master": "Hauptschalter",
        "quiet": "Ruhezeit",
        "quiet_start": "Ruhezeit Beginn",
        "quiet_end": "Ruhezeit Ende",
        "repeat_hours": "Wiederholung",
        "phone_in_quiet": "Handy-Nachricht in Ruhezeit",
        "player": "Ansagegerät",
        "test": "Testansage",
    },
    "en": {
        "device": "Climate alert",
        "alarm": "Alarm",
        "active": "Alarm active",
        "temp_low": "Temperature minimum",
        "temp_high": "Temperature maximum",
        "hum_high": "Humidity maximum",
        "master": "Main switch",
        "quiet": "Quiet hours",
        "quiet_start": "Quiet hours start",
        "quiet_end": "Quiet hours end",
        "repeat_hours": "Repeat interval",
        "phone_in_quiet": "Phone message in quiet hours",
        "player": "Announcement device",
        "test": "Test announcement",
    },
}

_TEXT = {
    "zh": {
        KEY_TEMP_LOW: "{room}温度{value}度，低于{limit}度",
        KEY_TEMP_HIGH: "{room}温度{value}度，高于{limit}度",
        KEY_HUM_HIGH: "{room}湿度{value}%，超过{limit}%",
        "intro": "注意，",
        "join": "；",
        "end": "。",
        "tip_" + KEY_TEMP_LOW: "请检查暖气和窗户。",
        "tip_" + KEY_TEMP_HIGH: "请注意降温。",
        "tip_" + KEY_HUM_HIGH: "请开窗通风。",
        "test": "这是温湿度警报的测试播报。",
        "minus": "零下",
        "decimal": ".",
    },
    "de": {
        KEY_TEMP_LOW: "{room}: {value} Grad, unter {limit} Grad",
        KEY_TEMP_HIGH: "{room}: {value} Grad, über {limit} Grad",
        KEY_HUM_HIGH: "{room}: {value} % Luftfeuchte, über {limit} %",
        "intro": "Achtung. ",
        "join": "; ",
        "end": ". ",
        "tip_" + KEY_TEMP_LOW: "Bitte Heizung und Fenster prüfen. ",
        "tip_" + KEY_TEMP_HIGH: "Bitte kühlen. ",
        "tip_" + KEY_HUM_HIGH: "Bitte lüften. ",
        "test": "Das ist eine Testansage des Klima-Alarms.",
        "minus": "minus ",
        "decimal": ",",
    },
    "en": {
        KEY_TEMP_LOW: "{room}: {value} degrees, below {limit} degrees",
        KEY_TEMP_HIGH: "{room}: {value} degrees, above {limit} degrees",
        KEY_HUM_HIGH: "{room}: {value}% humidity, above {limit}%",
        "intro": "Attention. ",
        "join": "; ",
        "end": ". ",
        "tip_" + KEY_TEMP_LOW: "Please check the heating and windows. ",
        "tip_" + KEY_TEMP_HIGH: "Please cool the room. ",
        "tip_" + KEY_HUM_HIGH: "Please open a window. ",
        "test": "This is a test of the climate alert.",
        "minus": "minus ",
        "decimal": ".",
    },
}


def name(language: str, key: str) -> str:
    """Return an entity name."""
    return NAMES.get(language, NAMES["en"])[key]


def _number(value: float, text: dict[str, str]) -> str:
    result = f"{abs(round(value, 1)):g}".replace(".", text["decimal"])
    return (text["minus"] if round(value, 1) < 0 else "") + result


def build_message(
    language: str, alarms: list[tuple[str, str, float, float]]
) -> str:
    """Build one sentence from (room, kind, value, limit) tuples."""
    text = _TEXT.get(language, _TEXT["en"])
    parts = [
        text[kind].format(
            room=room, value=_number(value, text), limit=_number(limit, text)
        )
        for room, kind, value, limit in alarms
    ]
    kinds = {kind for _, kind, _, _ in alarms}
    tips = "".join(
        text["tip_" + kind]
        for kind in (KEY_TEMP_LOW, KEY_TEMP_HIGH, KEY_HUM_HIGH)
        if kind in kinds
    )
    # Cold room and humid room at once: airing out still helps, so keep both tips
    return (text["intro"] + text["join"].join(parts) + text["end"] + tips).strip()


def test_message(language: str) -> str:
    """Return the sentence for the test button."""
    return _TEXT.get(language, _TEXT["en"])["test"]
