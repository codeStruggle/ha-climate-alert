"""Climate Alert: spoken temperature and humidity alarms for each room."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from . import transfer
from .const import DOMAIN, PLATFORMS
from .manager import AlertManager, ClimateAlertEntry, get_store

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions."""

    def _manager() -> AlertManager:
        for entry in hass.config_entries.async_entries(DOMAIN):
            if entry.state is ConfigEntryState.LOADED:
                return entry.runtime_data
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="not_loaded"
        )

    async def _export(call: ServiceCall) -> ServiceResponse:
        return transfer.export_data(_manager())

    async def _import(call: ServiceCall) -> ServiceResponse:
        manager = _manager()
        try:
            data = transfer.IMPORT_SCHEMA(call.data["data"])
        except vol.Invalid as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_import",
                translation_placeholders={"error": str(err)},
            ) from err
        return await transfer.async_import(hass, manager, data, call.data["replace"])

    hass.services.async_register(
        DOMAIN, "export_config", _export, supports_response=SupportsResponse.ONLY
    )
    hass.services.async_register(
        DOMAIN,
        "import_config",
        _import,
        schema=vol.Schema(
            {
                vol.Required("data"): dict,
                vol.Optional("replace", default=False): cv.boolean,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ClimateAlertEntry) -> bool:
    """Set up the rooms."""
    manager = AlertManager(hass, entry)
    await manager.async_load()
    entry.runtime_data = manager
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    manager.async_start()
    entry.async_on_unload(entry.add_update_listener(_async_updated))
    return True


async def _async_updated(hass: HomeAssistant, entry: ClimateAlertEntry) -> None:
    """Reload after a change of the options or the rooms."""
    if not entry.runtime_data.importing:
        hass.config_entries.async_schedule_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ClimateAlertEntry) -> bool:
    """Unload."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_unload()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ClimateAlertEntry) -> None:
    """Delete the stored settings."""
    await get_store(hass).async_remove()
