"""Constants for Climate Alert."""

from datetime import time, timedelta

from homeassistant.const import Platform

DOMAIN = "climate_alert"
SUBENTRY_ROOM = "room"
STORAGE_VERSION = 1
EXPORT_VERSION = 1

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SWITCH,
    Platform.TIME,
]

# Entry options
CONF_PLAYERS = "players"
CONF_TTS = "tts_entity"
CONF_TTS_LANGUAGE = "tts_language"
CONF_LANGUAGE = "message_language"
CONF_NOTIFY = "notify_targets"

# Room (subentry) data
CONF_NAME = "name"
CONF_TEMP_SENSOR = "temperature_sensor"
CONF_HUM_SENSOR = "humidity_sensor"
CONF_DURATION = "duration"

# Values the user changes at runtime; kept in our own storage
KEY_ENABLED = "enabled"
KEY_TEMP_LOW = "temp_low"
KEY_TEMP_HIGH = "temp_high"
KEY_HUM_HIGH = "hum_high"

KEY_MASTER = "master"
KEY_QUIET = "quiet"
KEY_QUIET_START = "quiet_start"
KEY_QUIET_END = "quiet_end"
KEY_REPEAT = "repeat_hours"
KEY_PHONE = "phone_in_quiet"
KEY_PLAYER = "player"

ROOM_DEFAULTS = {
    KEY_ENABLED: True,
    KEY_TEMP_LOW: 17.0,
    KEY_TEMP_HIGH: 26.0,
    KEY_HUM_HIGH: 65.0,
}
DEFAULT_DURATION = 10

GLOBAL_DEFAULTS = {
    KEY_MASTER: True,
    KEY_QUIET: True,
    KEY_QUIET_START: time(20, 0).isoformat(),
    KEY_QUIET_END: time(9, 0).isoformat(),
    KEY_REPEAT: 2.0,
    KEY_PHONE: False,
    KEY_PLAYER: None,
}

TEMP_MIN, TEMP_MAX = -20.0, 50.0
HYSTERESIS_TEMP = 0.3
HYSTERESIS_HUM = 2.0
SCAN_INTERVAL = timedelta(minutes=1)
OFFLINE_CLEAR = timedelta(minutes=30)
RETRY_DELAY = timedelta(minutes=5)

LANGUAGES = ["zh", "de", "en"]
