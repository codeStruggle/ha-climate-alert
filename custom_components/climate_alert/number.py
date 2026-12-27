"""Numbers: the limits of each room and the repeat interval."""

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfTemperature,
    UnitOfTime,
)

from .const import KEY_HUM_HIGH, KEY_REPEAT, TEMP_MAX, TEMP_MIN
from .entity import GlobalEntity, RoomEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Set up the numbers."""
    manager = entry.runtime_data
    async_add_entities([RepeatNumber(manager, KEY_REPEAT)])
    for room_id, room in manager.rooms.items():
        async_add_entities(
            [LimitNumber(manager, room, kind) for kind in room.alarms],
            config_subentry_id=room_id,
        )


class RepeatNumber(GlobalEntity, NumberEntity):
    """Hours between two reminders."""

    _attr_icon = "mdi:repeat"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = 0.5
    _attr_native_max_value = 24
    _attr_native_step = 0.5
    _attr_native_unit_of_measurement = UnitOfTime.HOURS
    _attr_mode = NumberMode.BOX

    @property
    def native_value(self) -> float:
        """Return the interval."""
        return self.value

    async def async_set_native_value(self, value: float) -> None:
        """Change the interval."""
        self.manager.async_set_global(self.key, value)


class LimitNumber(RoomEntity, NumberEntity):
    """A limit of a room."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX

    def __init__(self, manager, room, kind: str) -> None:
        """Initialize."""
        super().__init__(manager, room, kind, kind)
        if kind == KEY_HUM_HIGH:
            self._attr_device_class = NumberDeviceClass.HUMIDITY
            self._attr_native_unit_of_measurement = PERCENTAGE
            self._attr_native_min_value = 0
            self._attr_native_max_value = 100
            self._attr_native_step = 1
        else:
            self._attr_device_class = NumberDeviceClass.TEMPERATURE
            self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
            self._attr_native_min_value = TEMP_MIN
            self._attr_native_max_value = TEMP_MAX
            self._attr_native_step = 0.5

    @property
    def native_value(self) -> float:
        """Return the limit."""
        return self.room.settings[self.key]

    async def async_set_native_value(self, value: float) -> None:
        """Change the limit."""
        self.manager.async_set_room(self.room.room_id, self.key, value)
