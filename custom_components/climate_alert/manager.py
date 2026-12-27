"""Alarm logic: watches the sensors and decides when to speak."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfTemperature,
)
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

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
    GLOBAL_DEFAULTS,
    HYSTERESIS_HUM,
    HYSTERESIS_TEMP,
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
    OFFLINE_CLEAR,
    RETRY_DELAY,
    ROOM_DEFAULTS,
    SCAN_INTERVAL,
    STORAGE_VERSION,
    SUBENTRY_ROOM,
)

_LOGGER = logging.getLogger(__name__)

type ClimateAlertEntry = ConfigEntry[AlertManager]


def get_store(hass: HomeAssistant) -> Store[dict[str, Any]]:
    """Return the storage for the values changed at runtime."""
    return Store(hass, STORAGE_VERSION, DOMAIN)


@dataclass
class Alarm:
    """State of one limit in one room."""

    value: float | None = None
    over: bool = False
    since: datetime | None = None
    active: bool = False
    offline_since: datetime | None = None


@dataclass
class Room:
    """One monitored room."""

    room_id: str
    name: str
    temp_sensor: str | None
    hum_sensor: str | None
    duration: timedelta
    settings: dict[str, Any]
    alarms: dict[str, Alarm] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Create one alarm for each limit the room has a sensor for."""
        if self.temp_sensor:
            self.alarms[KEY_TEMP_LOW] = Alarm()
            self.alarms[KEY_TEMP_HIGH] = Alarm()
        if self.hum_sensor:
            self.alarms[KEY_HUM_HIGH] = Alarm()

    def sensor(self, kind: str) -> str | None:
        """Return the sensor a limit is compared with."""
        return self.hum_sensor if kind == KEY_HUM_HIGH else self.temp_sensor

    @property
    def active(self) -> bool:
        """Return whether any alarm of the room is active."""
        return any(alarm.active for alarm in self.alarms.values())


class AlertManager:
    """Hold all rooms and settings and send the announcements."""

    def __init__(self, hass: HomeAssistant, entry: ClimateAlertEntry) -> None:
        """Initialize."""
        self.hass = hass
        self.entry = entry
        self.store = get_store(hass)
        self.settings: dict[str, Any] = dict(GLOBAL_DEFAULTS)
        self.rooms: dict[str, Room] = {}
        self.last_spoken: dict[str, datetime] = {}
        self.last_phone: dict[str, datetime] = {}
        self._listeners: set[Callable[[], None]] = set()
        self._retry_at: dict[str, datetime] = {}
        self._lock = asyncio.Lock()
        # Set while an import changes many things, so that we reload only once
        self.importing = False
        self._replaced = False

    # ---------------------------------------------------------------- set-up

    @property
    def language(self) -> str:
        """Return the language for messages and names."""
        return self.entry.options.get(CONF_LANGUAGE, "en")

    @property
    def players(self) -> list[str]:
        """Return the announcement devices to choose from."""
        return list(self.entry.options.get(CONF_PLAYERS, []))

    async def async_load(self) -> None:
        """Load the settings and create the rooms."""
        data = await self.store.async_load() or {}
        self.settings.update(
            {k: v for k, v in data.get("global", {}).items() if k in GLOBAL_DEFAULTS}
        )
        if self.settings[KEY_PLAYER] not in self.players:
            self.settings[KEY_PLAYER] = self.players[0] if self.players else None

        stored_rooms = data.get("rooms", {})
        for subentry_id, subentry in self.entry.subentries.items():
            if subentry.subentry_type != SUBENTRY_ROOM:
                continue
            settings = {
                key: stored_rooms.get(subentry_id, {}).get(
                    key, subentry.data.get(key, default)
                )
                for key, default in ROOM_DEFAULTS.items()
            }
            self.rooms[subentry_id] = Room(
                room_id=subentry_id,
                name=subentry.data[CONF_NAME],
                temp_sensor=subentry.data.get(CONF_TEMP_SENSOR),
                hum_sensor=subentry.data.get(CONF_HUM_SENSOR),
                duration=timedelta(
                    minutes=subentry.data.get(CONF_DURATION, DEFAULT_DURATION)
                ),
                settings=settings,
            )
        for key, target in (("spoken", self.last_spoken), ("phone", self.last_phone)):
            for alarm_id, stamp in data.get(key, {}).items():
                parsed = dt_util.parse_datetime(stamp)
                if parsed and alarm_id.split("/")[0] in self.rooms:
                    target[alarm_id] = parsed

    @callback
    def async_start(self) -> None:
        """Start watching the sensors."""
        sensors = {
            sensor
            for room in self.rooms.values()
            for sensor in (room.temp_sensor, room.hum_sensor)
            if sensor
        }
        if sensors:
            self.entry.async_on_unload(
                async_track_state_change_event(self.hass, sensors, self._sensor_changed)
            )
        self.entry.async_on_unload(
            async_track_time_interval(self.hass, self._async_tick, SCAN_INTERVAL)
        )
        self.async_evaluate()

    # -------------------------------------------------------------- settings

    @callback
    def _data(self) -> dict[str, Any]:
        return {
            "global": self.settings,
            "rooms": {room_id: room.settings for room_id, room in self.rooms.items()},
            "spoken": {k: v.isoformat() for k, v in self.last_spoken.items()},
            "phone": {k: v.isoformat() for k, v in self.last_phone.items()},
        }

    async def async_save(self) -> None:
        """Write the settings now."""
        await self.store.async_save(self._data())

    async def async_replace(
        self, settings: dict[str, Any], rooms: dict[str, dict[str, Any]]
    ) -> None:
        """Write imported settings; the reload that follows reads them."""
        data = self._data()
        data["global"] = settings
        data["rooms"] = rooms
        await self.store.async_save(data)
        self._replaced = True

    async def async_unload(self) -> None:
        """Write pending changes, unless an import has already written newer ones."""
        if not self._replaced:
            await self.async_save()

    @callback
    def async_set_global(self, key: str, value: Any) -> None:
        """Change a global setting."""
        self.settings[key] = value
        self._changed()

    @callback
    def async_set_room(self, room_id: str, key: str, value: Any) -> None:
        """Change a setting of a room; new limits count at once."""
        self.rooms[room_id].settings[key] = value
        self._update_room(self.rooms[room_id], strict=True)
        self._changed()

    @callback
    def _changed(self) -> None:
        if not self._replaced:
            self.store.async_delay_save(self._data, 1)
        self._notify_listeners()

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call the listener whenever something changed."""
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    @callback
    def _notify_listeners(self) -> None:
        for listener in list(self._listeners):
            listener()

    # ------------------------------------------------------------ evaluation

    def _read(self, entity_id: str | None, is_temperature: bool) -> float | None:
        """Return a sensor value; temperatures in °C."""
        if not entity_id or (state := self.hass.states.get(entity_id)) is None:
            return None
        if state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        try:
            value = float(state.state)
        except ValueError:
            return None
        if value != value or value in (float("inf"), float("-inf")):
            return None
        unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        if is_temperature and unit in (
            UnitOfTemperature.FAHRENHEIT,
            UnitOfTemperature.KELVIN,
        ):
            value = TemperatureConverter.convert(value, unit, UnitOfTemperature.CELSIUS)
        return value

    @callback
    def _update_room(self, room: Room, strict: bool = False) -> None:
        """Compare a room with its limits.

        An active alarm ends only when the value is clearly back in range, so a
        value that hovers around the limit does not start new alarms. With
        strict (the limit itself was changed) it ends as soon as it is in range.
        """
        now = dt_util.utcnow()
        for kind, alarm in room.alarms.items():
            alarm_id = f"{room.room_id}/{kind}"
            if not room.settings[KEY_ENABLED]:
                room.alarms[kind] = Alarm()
                self._forget(alarm_id)
                continue

            alarm.value = self._read(room.sensor(kind), kind != KEY_HUM_HIGH)
            if alarm.value is None:
                # Offline: never start an alarm, and drop an old one after a while
                alarm.over = False
                alarm.since = None
                alarm.offline_since = alarm.offline_since or now
                if now - alarm.offline_since >= OFFLINE_CLEAR:
                    alarm.active = False
                continue
            alarm.offline_since = None

            limit = room.settings[kind]
            excess = (
                limit - alarm.value if kind == KEY_TEMP_LOW else alarm.value - limit
            )
            alarm.over = excess > 0
            if alarm.over:
                alarm.since = alarm.since or now
                if now - alarm.since >= room.duration:
                    alarm.active = True
                continue
            alarm.since = None
            hysteresis = HYSTERESIS_HUM if kind == KEY_HUM_HIGH else HYSTERESIS_TEMP
            if strict or excess <= -hysteresis:
                alarm.active = False
                self._forget(alarm_id)

    @callback
    def _forget(self, alarm_id: str) -> None:
        for stamps in (self.last_spoken, self.last_phone, self._retry_at):
            stamps.pop(alarm_id, None)

    @callback
    def async_evaluate(self) -> None:
        """Compare all rooms with their limits."""
        for room in self.rooms.values():
            self._update_room(room)
        self._notify_listeners()

    @callback
    def _sensor_changed(self, event: Event) -> None:
        entity_id = event.data["entity_id"]
        for room in self.rooms.values():
            if entity_id in (room.temp_sensor, room.hum_sensor):
                self._update_room(room)
        self._notify_listeners()

    # --------------------------------------------------------- announcements

    def is_quiet(self) -> bool:
        """Return whether quiet hours are on right now."""
        if not self.settings[KEY_QUIET]:
            return False
        start = time.fromisoformat(self.settings[KEY_QUIET_START])
        end = time.fromisoformat(self.settings[KEY_QUIET_END])
        now = dt_util.now().time()
        if start <= end:
            return start <= now < end
        return now >= start or now < end

    def _due(self, stamps: dict[str, datetime]) -> list[tuple[str, Room, str]]:
        """Return the alarms to report.

        As soon as one is due, others that were last reported more than half an
        interval ago come along, so that the reminders run together.
        """
        now = dt_util.utcnow()
        repeat = timedelta(hours=self.settings[KEY_REPEAT])
        found = []
        any_due = False
        for room in self.rooms.values():
            for kind, alarm in room.alarms.items():
                if not (alarm.active and alarm.over):
                    continue
                alarm_id = f"{room.room_id}/{kind}"
                last = stamps.get(alarm_id)
                if last is None or now - last >= repeat:
                    any_due = True
                elif now - last < repeat / 2:
                    continue
                found.append((alarm_id, room, kind))
        return found if any_due else []

    async def _async_tick(self, _now: datetime) -> None:
        """Evaluate once a minute and report what is due."""
        self.async_evaluate()
        if not self.settings[KEY_MASTER] or self._lock.locked():
            return
        async with self._lock:
            quiet = self.is_quiet()
            if quiet and not self.settings[KEY_PHONE]:
                return
            stamps = self.last_phone if quiet else self.last_spoken
            now = dt_util.utcnow()
            due = [
                item
                for item in self._due(stamps)
                if (retry := self._retry_at.get(item[0])) is None or now >= retry
            ]
            if not due:
                return
            message = texts.build_message(
                self.language,
                [
                    (room.name, kind, room.alarms[kind].value, room.settings[kind])
                    for _, room, kind in due
                ],
            )
            if quiet:
                success = await self.async_notify(message)
            else:
                success = await self.async_speak(message)
            for alarm_id, _, _ in due:
                if success:
                    stamps[alarm_id] = now
                    self._retry_at.pop(alarm_id, None)
                else:
                    self._retry_at[alarm_id] = now + RETRY_DELAY
            if not self._replaced:
                self.store.async_delay_save(self._data, 1)

    async def async_speak(self, message: str) -> bool:
        """Speak on the chosen device, or on the next one that works."""
        chosen = self.settings[KEY_PLAYER]
        candidates = [chosen] if chosen else []
        candidates += [player for player in self.players if player != chosen]
        for player in candidates:
            state = self.hass.states.get(player)
            if state is None or state.state == STATE_UNAVAILABLE:
                continue
            try:
                if player.startswith("assist_satellite."):
                    await self.hass.services.async_call(
                        "assist_satellite",
                        "announce",
                        {"entity_id": player, "message": message},
                        blocking=True,
                    )
                else:
                    data: dict[str, Any] = {
                        "entity_id": self.entry.options.get(CONF_TTS),
                        "media_player_entity_id": player,
                        "message": message,
                    }
                    if language := self.entry.options.get(CONF_TTS_LANGUAGE):
                        data["language"] = language
                    await self.hass.services.async_call(
                        "tts", "speak", data, blocking=True
                    )
            except (HomeAssistantError, ValueError, TimeoutError) as err:
                _LOGGER.warning("Announcement on %s failed: %s", player, err)
                continue
            return True
        _LOGGER.warning("No announcement device is available")
        return False

    async def async_notify(self, message: str) -> bool:
        """Send the message to the phones."""
        success = False
        for target in self.entry.options.get(CONF_NOTIFY, []):
            title = texts.name(self.language, "device")
            try:
                if self.hass.states.get(target) is not None:
                    await self.hass.services.async_call(
                        "notify",
                        "send_message",
                        {"entity_id": target, "title": title, "message": message},
                        blocking=True,
                    )
                else:
                    await self.hass.services.async_call(
                        "notify",
                        target.removeprefix("notify."),
                        {"title": title, "message": message},
                        blocking=True,
                    )
            except (HomeAssistantError, ValueError) as err:
                _LOGGER.warning("Phone message to %s failed: %s", target, err)
                continue
            success = True
        return success
