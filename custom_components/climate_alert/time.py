"""Start and end of the quiet hours."""

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.const import EntityCategory

from .const import KEY_QUIET_END, KEY_QUIET_START
from .entity import GlobalEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Set up the times."""
    async_add_entities(
        QuietTime(entry.runtime_data, key) for key in (KEY_QUIET_START, KEY_QUIET_END)
    )


class QuietTime(GlobalEntity, TimeEntity):
    """A limit of the quiet hours."""

    _attr_icon = "mdi:clock-outline"
    _attr_entity_category = EntityCategory.CONFIG

    @property
    def native_value(self) -> time:
        """Return the time."""
        return time.fromisoformat(self.value)

    async def async_set_value(self, value: time) -> None:
        """Change the time."""
        self.manager.async_set_global(self.key, value.isoformat())
