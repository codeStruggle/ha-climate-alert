"""Switches: main switch, quiet hours, phone message and one alarm per room."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory

from .const import KEY_ENABLED, KEY_MASTER, KEY_PHONE, KEY_QUIET
from .entity import GlobalEntity, RoomEntity

ICONS = {
    KEY_MASTER: "mdi:bell",
    KEY_QUIET: "mdi:sleep",
    KEY_PHONE: "mdi:cellphone-message",
}


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Set up the switches."""
    manager = entry.runtime_data
    async_add_entities(GlobalSwitch(manager, key) for key in ICONS)
    for room_id, room in manager.rooms.items():
        async_add_entities([RoomSwitch(manager, room)], config_subentry_id=room_id)


class GlobalSwitch(GlobalEntity, SwitchEntity):
    """Switch for the whole home."""

    def __init__(self, manager, key: str) -> None:
        """Initialize."""
        super().__init__(manager, key)
        self._attr_icon = ICONS[key]
        if key != KEY_MASTER:
            self._attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self) -> bool:
        """Return the setting."""
        return self.value

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on."""
        self.manager.async_set_global(self.key, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off."""
        self.manager.async_set_global(self.key, False)


class RoomSwitch(RoomEntity, SwitchEntity):
    """Alarm switch of a room."""

    _attr_icon = "mdi:bell-ring-outline"

    def __init__(self, manager, room) -> None:
        """Initialize."""
        super().__init__(manager, room, KEY_ENABLED, "alarm")

    @property
    def is_on(self) -> bool:
        """Return whether the room is monitored."""
        return self.room.settings[KEY_ENABLED]

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on."""
        self.manager.async_set_room(self.room.room_id, KEY_ENABLED, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off."""
        self.manager.async_set_room(self.room.room_id, KEY_ENABLED, False)
