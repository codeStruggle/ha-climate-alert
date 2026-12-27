"""Choice of the announcement device."""

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory

from .const import KEY_PLAYER
from .entity import GlobalEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Set up the select."""
    async_add_entities([PlayerSelect(entry.runtime_data, KEY_PLAYER)])


class PlayerSelect(GlobalEntity, SelectEntity):
    """Announcement device."""

    _attr_icon = "mdi:speaker-message"
    _attr_entity_category = EntityCategory.CONFIG

    def _labels(self) -> dict[str, str]:
        """Map entity IDs to labels; equal names get the entity ID added."""
        names = {
            player: state.name if (state := self.hass.states.get(player)) else player
            for player in self.manager.players
        }
        all_names = list(names.values())
        return {
            player: label if all_names.count(label) == 1 else f"{label} ({player})"
            for player, label in names.items()
        }

    @property
    def options(self) -> list[str]:
        """Return the labels."""
        return list(self._labels().values())

    @property
    def current_option(self) -> str | None:
        """Return the label of the chosen device."""
        return self._labels().get(self.value)

    async def async_select_option(self, option: str) -> None:
        """Choose a device."""
        for player, label in self._labels().items():
            if label == option:
                self.manager.async_set_global(self.key, player)
                return
