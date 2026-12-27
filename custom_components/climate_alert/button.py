"""Test announcement."""

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.exceptions import HomeAssistantError

from . import texts
from .const import DOMAIN
from .entity import GlobalEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Set up the button."""
    async_add_entities([TestButton(entry.runtime_data, "test")])


class TestButton(GlobalEntity, ButtonEntity):
    """Speak a test sentence, even in quiet hours."""

    __test__ = False
    _attr_icon = "mdi:bullhorn"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    async def async_press(self) -> None:
        """Speak."""
        message = texts.test_message(self.manager.language)
        if not await self.manager.async_speak(message):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="no_player"
            )
