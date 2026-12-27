"""Base entities for Climate Alert."""

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from . import texts
from .const import DOMAIN
from .manager import AlertManager, Room


class AlertEntity(Entity):
    """Entity that follows the manager."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager: AlertManager, key: str, name_key: str) -> None:
        """Initialize."""
        self.manager = manager
        self.key = key
        self._attr_name = texts.name(manager.language, name_key)

    async def async_added_to_hass(self) -> None:
        """Follow changes."""
        self.async_on_remove(self.manager.async_add_listener(self._changed))

    def _changed(self) -> None:
        self.async_write_ha_state()


class GlobalEntity(AlertEntity):
    """Entity for a setting of the whole home."""

    def __init__(self, manager: AlertManager, key: str) -> None:
        """Initialize."""
        super().__init__(manager, key, key)
        entry_id = manager.entry.entry_id
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name=texts.name(manager.language, "device"),
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def value(self):
        """Return the stored setting."""
        return self.manager.settings[self.key]


class RoomEntity(AlertEntity):
    """Entity for a room."""

    def __init__(
        self, manager: AlertManager, room: Room, key: str, name_key: str
    ) -> None:
        """Initialize."""
        super().__init__(manager, key, name_key)
        self.room = room
        self._attr_unique_id = f"{room.room_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, room.room_id)},
            name=room.name,
            entry_type=DeviceEntryType.SERVICE,
        )
