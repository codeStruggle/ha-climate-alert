"""Whether a room has an active alarm."""

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)

from .const import KEY_HUM_HIGH, KEY_TEMP_LOW
from .entity import RoomEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Set up the binary sensors."""
    manager = entry.runtime_data
    for room_id, room in manager.rooms.items():
        async_add_entities([RoomAlarm(manager, room)], config_subentry_id=room_id)


class RoomAlarm(RoomEntity, BinarySensorEntity):
    """Active alarm of a room."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, manager, room) -> None:
        """Initialize."""
        super().__init__(manager, room, "active", "active")

    @property
    def is_on(self) -> bool:
        """Return whether an alarm is active."""
        return self.room.active

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the values and the active limits."""
        alarms = self.room.alarms
        return {
            "reasons": [kind for kind, alarm in alarms.items() if alarm.active],
            "temperature": alarms[KEY_TEMP_LOW].value if KEY_TEMP_LOW in alarms else None,
            "humidity": alarms[KEY_HUM_HIGH].value if KEY_HUM_HIGH in alarms else None,
        }
