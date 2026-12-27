"""Export and import of the settings, and the ready-made dashboard."""

from __future__ import annotations

import json
from types import MappingProxyType
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.util.yaml import dump

from . import texts
from .const import (
    CONF_DURATION,
    CONF_HUM_SENSOR,
    CONF_LANGUAGE,
    CONF_NAME,
    CONF_NOTIFY,
    CONF_PLAYERS,
    CONF_TEMP_SENSOR,
    CONF_TTS,
    CONF_TTS_LANGUAGE,
    DEFAULT_DURATION,
    DOMAIN,
    EXPORT_VERSION,
    GLOBAL_DEFAULTS,
    KEY_ENABLED,
    KEY_HUM_HIGH,
    KEY_MASTER,
    KEY_PHONE,
    KEY_PLAYER,
    KEY_QUIET,
    KEY_QUIET_END,
    KEY_QUIET_START,
    KEY_REPEAT,
    KEY_TEMP_HIGH,
    KEY_TEMP_LOW,
    LANGUAGES,
    ROOM_DEFAULTS,
    SUBENTRY_ROOM,
    TEMP_MAX,
    TEMP_MIN,
)
from .manager import AlertManager

_TEMPERATURE = vol.All(vol.Coerce(float), vol.Range(min=TEMP_MIN, max=TEMP_MAX))
_TIME = vol.All(cv.time, lambda value: value.isoformat())


def _check_room(room: dict[str, Any]) -> dict[str, Any]:
    if not room.get(CONF_TEMP_SENSOR) and not room.get(CONF_HUM_SENSOR):
        raise vol.Invalid(f"{room[CONF_NAME]}: no sensor")
    if room[KEY_TEMP_LOW] >= room[KEY_TEMP_HIGH]:
        raise vol.Invalid(f"{room[CONF_NAME]}: temp_low must be below temp_high")
    return room


def _unique_names(rooms: list[dict[str, Any]]) -> list[dict[str, Any]]:
    names = [room[CONF_NAME] for room in rooms]
    if len(names) != len(set(names)):
        raise vol.Invalid("room names must be unique")
    return rooms


ROOM_SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Required(CONF_NAME): vol.All(cv.string, vol.Strip, vol.Length(min=1)),
            vol.Optional(CONF_TEMP_SENSOR): vol.Any(None, cv.entity_id),
            vol.Optional(CONF_HUM_SENSOR): vol.Any(None, cv.entity_id),
            vol.Optional(CONF_DURATION, default=DEFAULT_DURATION): vol.All(
                vol.Coerce(int), vol.Range(min=0, max=240)
            ),
            vol.Optional(KEY_ENABLED, default=True): cv.boolean,
            vol.Optional(
                KEY_TEMP_LOW, default=ROOM_DEFAULTS[KEY_TEMP_LOW]
            ): _TEMPERATURE,
            vol.Optional(
                KEY_TEMP_HIGH, default=ROOM_DEFAULTS[KEY_TEMP_HIGH]
            ): _TEMPERATURE,
            vol.Optional(KEY_HUM_HIGH, default=ROOM_DEFAULTS[KEY_HUM_HIGH]): vol.All(
                vol.Coerce(float), vol.Range(min=0, max=100)
            ),
        },
        extra=vol.REMOVE_EXTRA,
    ),
    _check_room,
)

IMPORT_SCHEMA = vol.Schema(
    {
        vol.Required("format"): DOMAIN,
        vol.Required("version"): EXPORT_VERSION,
        vol.Optional("options", default=dict): vol.Schema(
            {
                vol.Optional(CONF_PLAYERS): [cv.entity_id],
                vol.Optional(CONF_TTS): vol.Any(None, cv.entity_id),
                vol.Optional(CONF_TTS_LANGUAGE): vol.Any(None, cv.string),
                vol.Optional(CONF_LANGUAGE): vol.In(LANGUAGES),
                vol.Optional(CONF_NOTIFY): [cv.string],
            },
            extra=vol.REMOVE_EXTRA,
        ),
        vol.Optional("settings", default=dict): vol.Schema(
            {
                vol.Optional(KEY_MASTER): cv.boolean,
                vol.Optional(KEY_QUIET): cv.boolean,
                vol.Optional(KEY_QUIET_START): _TIME,
                vol.Optional(KEY_QUIET_END): _TIME,
                vol.Optional(KEY_REPEAT): vol.All(
                    vol.Coerce(float), vol.Range(min=0.5, max=24)
                ),
                vol.Optional(KEY_PHONE): cv.boolean,
                vol.Optional(KEY_PLAYER): vol.Any(None, cv.entity_id),
            },
            extra=vol.REMOVE_EXTRA,
        ),
        vol.Required("rooms"): vol.All([ROOM_SCHEMA], _unique_names),
    },
    extra=vol.REMOVE_EXTRA,
)


def parse(raw: str) -> dict[str, Any]:
    """Read and check an export. Raises vol.Invalid with the reason."""
    try:
        data = json.loads(raw)
    except ValueError as err:
        raise vol.Invalid(f"no valid JSON: {err}") from err
    return IMPORT_SCHEMA(data)


def export_data(manager: AlertManager) -> dict[str, Any]:
    """Return all settings and rooms."""
    options = manager.entry.options
    return {
        "format": DOMAIN,
        "version": EXPORT_VERSION,
        "options": {
            key: options[key]
            for key in (
                CONF_PLAYERS,
                CONF_TTS,
                CONF_TTS_LANGUAGE,
                CONF_LANGUAGE,
                CONF_NOTIFY,
            )
            if options.get(key) is not None
        },
        "settings": {key: manager.settings[key] for key in GLOBAL_DEFAULTS},
        "rooms": [
            {
                CONF_NAME: room.name,
                CONF_TEMP_SENSOR: room.temp_sensor,
                CONF_HUM_SENSOR: room.hum_sensor,
                CONF_DURATION: int(room.duration.total_seconds() // 60),
                **room.settings,
            }
            for room in manager.rooms.values()
        ],
    }


def export_json(manager: AlertManager) -> str:
    """Return the export as text."""
    return json.dumps(export_data(manager), ensure_ascii=False, indent=2)


async def async_import(
    hass: HomeAssistant, manager: AlertManager, data: dict[str, Any], replace: bool
) -> dict[str, Any]:
    """Apply a checked export.

    Rooms with a known name are updated, others are added. With replace, rooms
    that are not in the export are removed. Devices of another system that do
    not exist here are left out.
    """
    entry = manager.entry
    manager.importing = True
    try:
        existing = {
            subentry.data[CONF_NAME]: subentry
            for subentry in entry.subentries.values()
            if subentry.subentry_type == SUBENTRY_ROOM
        }
        room_settings = {
            room_id: dict(room.settings) for room_id, room in manager.rooms.items()
        }
        missing: list[str] = []
        for room in data["rooms"]:
            room_data = {
                key: room[key]
                for key in (
                    CONF_NAME,
                    CONF_TEMP_SENSOR,
                    CONF_HUM_SENSOR,
                    CONF_DURATION,
                    *ROOM_DEFAULTS,
                )
                if room.get(key) is not None
            }
            missing += [
                sensor
                for key in (CONF_TEMP_SENSOR, CONF_HUM_SENSOR)
                if (sensor := room.get(key)) and hass.states.get(sensor) is None
            ]
            if subentry := existing.pop(room[CONF_NAME], None):
                hass.config_entries.async_update_subentry(
                    entry, subentry, data=room_data
                )
            else:
                subentry = ConfigSubentry(
                    data=MappingProxyType(room_data),
                    subentry_type=SUBENTRY_ROOM,
                    title=room[CONF_NAME],
                    unique_id=None,
                )
                hass.config_entries.async_add_subentry(entry, subentry)
            room_settings[subentry.subentry_id] = {
                key: room[key] for key in ROOM_DEFAULTS
            }
        removed = 0
        if replace:
            for subentry in existing.values():
                hass.config_entries.async_remove_subentry(entry, subentry.subentry_id)
                room_settings.pop(subentry.subentry_id, None)
                removed += 1

        options = dict(entry.options)
        for key, value in data["options"].items():
            if key == CONF_PLAYERS:
                value = [p for p in value if hass.states.get(p) is not None]
            elif key == CONF_NOTIFY:
                value = [
                    n
                    for n in value
                    if hass.states.get(n) is not None
                    or hass.services.has_service("notify", n.removeprefix("notify."))
                ]
            elif key == CONF_TTS and (not value or hass.states.get(value) is None):
                continue
            if value:
                options[key] = value
        # A speaker needs a voice; without one here, keep only satellites
        if not options.get(CONF_TTS):
            options[CONF_PLAYERS] = [
                p
                for p in options.get(CONF_PLAYERS, [])
                if p.startswith("assist_satellite.")
            ]
        hass.config_entries.async_update_entry(entry, options=options)

        settings = dict(manager.settings)
        settings.update(data["settings"])
        await manager.async_replace(settings, room_settings)
    finally:
        manager.importing = False
    hass.config_entries.async_schedule_reload(entry.entry_id)
    return {"rooms": len(data["rooms"]), "removed": removed, "missing": missing}


def dashboard_yaml(hass: HomeAssistant, manager: AlertManager) -> str:
    """Return a dashboard view with the entity IDs of this system."""
    registry = er.async_get(hass)

    def find(platform: str, unique_id: str) -> str | None:
        return registry.async_get_entity_id(platform, DOMAIN, unique_id)

    lang = manager.language
    entry_id = manager.entry.entry_id
    rows = [
        ("switch", KEY_MASTER),
        ("select", KEY_PLAYER),
        ("switch", KEY_QUIET),
        ("time", KEY_QUIET_START),
        ("time", KEY_QUIET_END),
        ("switch", KEY_PHONE),
        ("number", KEY_REPEAT),
        ("button", "test"),
    ]
    sections = [
        {
            "type": "grid",
            "cards": [
                {
                    "type": "entities",
                    "title": texts.name(lang, "device"),
                    "show_header_toggle": False,
                    "entities": [
                        {"entity": entity_id, "name": texts.name(lang, key)}
                        for platform, key in rows
                        if (entity_id := find(platform, f"{entry_id}_{key}"))
                    ],
                }
            ],
        }
    ]
    for room_id, room in manager.rooms.items():
        entities: list[dict[str, Any]] = []
        for platform, key, label in (
            ("switch", KEY_ENABLED, "alarm"),
            ("binary_sensor", "active", "active"),
            ("number", KEY_TEMP_LOW, KEY_TEMP_LOW),
            ("number", KEY_TEMP_HIGH, KEY_TEMP_HIGH),
            ("number", KEY_HUM_HIGH, KEY_HUM_HIGH),
        ):
            if entity_id := find(platform, f"{room_id}_{key}"):
                entities.append({"entity": entity_id, "name": texts.name(lang, label)})
        entities += [{"entity": s} for s in (room.temp_sensor, room.hum_sensor) if s]
        sections.append(
            {
                "type": "grid",
                "cards": [
                    {
                        "type": "entities",
                        "title": room.name,
                        "show_header_toggle": False,
                        "entities": entities,
                    }
                ],
            }
        )
    return dump(
        {
            "title": texts.name(lang, "device"),
            "path": "climate-alert",
            "icon": "mdi:thermometer-alert",
            "type": "sections",
            "max_columns": 3,
            "sections": sections,
        }
    )
