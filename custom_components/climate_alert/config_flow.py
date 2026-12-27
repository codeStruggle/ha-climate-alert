"""Set-up dialogs."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from . import texts, transfer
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
    KEY_HUM_HIGH,
    KEY_TEMP_HIGH,
    KEY_TEMP_LOW,
    LANGUAGES,
    ROOM_DEFAULTS,
    SUBENTRY_ROOM,
    TEMP_MAX,
    TEMP_MIN,
)

LANGUAGE_NAMES = {"zh": "中文", "de": "Deutsch", "en": "English"}
CONF_FILE = "file"
CONF_TEXT = "text"
CONF_REPLACE = "replace"


def _general_schema(hass: HomeAssistant) -> vol.Schema:
    notify = {state.entity_id for state in hass.states.async_all("notify")}
    notify |= {
        f"notify.{service}"
        for service in hass.services.async_services_for_domain("notify")
        if service not in ("send_message", "persistent_notification", "notify")
    }
    return vol.Schema(
        {
            vol.Required(CONF_LANGUAGE): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        selector.SelectOptionDict(value=k, label=LANGUAGE_NAMES[k])
                        for k in LANGUAGES
                    ],
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Required(CONF_PLAYERS): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain=["assist_satellite", "media_player"], multiple=True
                )
            ),
            vol.Optional(CONF_TTS): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="tts")
            ),
            vol.Optional(CONF_TTS_LANGUAGE): selector.TextSelector(),
            vol.Optional(CONF_NOTIFY): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=sorted(notify), multiple=True, custom_value=True
                )
            ),
        }
    )


def _check_general(data: dict[str, Any]) -> dict[str, str]:
    if not data.get(CONF_PLAYERS):
        return {CONF_PLAYERS: "player_required"}
    if any(p.startswith("media_player.") for p in data[CONF_PLAYERS]) and not data.get(
        CONF_TTS
    ):
        return {CONF_TTS: "tts_required"}
    return {}


class ClimateAlertConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add the integration."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return ClimateAlertOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return the types of subentries."""
        return {SUBENTRY_ROOM: RoomFlow}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the devices and the language."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _check_general(user_input)
            if not errors:
                return self.async_create_entry(
                    title=texts.name(user_input[CONF_LANGUAGE], "device"),
                    data={},
                    options=user_input,
                )
        language = self.hass.config.language.split("-")[0]
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                _general_schema(self.hass),
                user_input
                or {CONF_LANGUAGE: language if language in LANGUAGES else "en"},
            ),
            errors=errors,
        )


class ClimateAlertOptionsFlow(OptionsFlow):
    """Change the devices, export, import and dashboard."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the menu."""
        if self.config_entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="not_loaded")
        return self.async_show_menu(
            step_id="init", menu_options=["general", "export", "import", "dashboard"]
        )

    async def async_step_general(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the devices."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _check_general(user_input)
            if not errors:
                return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="general",
            data_schema=self.add_suggested_values_to_schema(
                _general_schema(self.hass), user_input or self.config_entry.options
            ),
            errors=errors,
        )

    def _show_text(self, step_id: str, text: str, **placeholders: str):
        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_TEXT, default=text): selector.TextSelector(
                        selector.TextSelectorConfig(multiline=True)
                    )
                }
            ),
            description_placeholders=placeholders,
        )

    async def async_step_export(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the export and save it as a file."""
        if user_input is not None:
            return self.async_abort(reason="done")
        text = transfer.export_json(self.config_entry.runtime_data)
        path = self.hass.config.path("climate_alert_export.json")

        def _write() -> None:
            with open(path, "w", encoding="utf-8") as file:
                file.write(text)

        await self.hass.async_add_executor_job(_write)
        return self._show_text("export", text, path=path)

    async def async_step_dashboard(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the dashboard view."""
        if user_input is not None:
            return self.async_abort(reason="done")
        return self._show_text(
            "dashboard",
            transfer.dashboard_yaml(self.hass, self.config_entry.runtime_data),
        )

    async def async_step_import(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Read an export from a file or from text."""
        errors: dict[str, str] = {}
        placeholders = {"error": ""}
        if user_input is not None:
            raw = user_input.get(CONF_TEXT, "").strip()
            if file_id := user_input.get(CONF_FILE):

                def _read() -> str:
                    with process_uploaded_file(self.hass, file_id) as path:
                        return path.read_text(encoding="utf-8-sig")

                try:
                    raw = await self.hass.async_add_executor_job(_read)
                except (ValueError, OSError):
                    raw = "?"
            if not raw:
                errors["base"] = "nothing_to_import"
            else:
                try:
                    data = transfer.parse(raw)
                except vol.Invalid as err:
                    errors["base"] = "invalid_import"
                    placeholders["error"] = str(err)
                else:
                    result = await transfer.async_import(
                        self.hass,
                        self.config_entry.runtime_data,
                        data,
                        user_input[CONF_REPLACE],
                    )
                    return self.async_abort(
                        reason="imported",
                        description_placeholders={
                            "rooms": str(result["rooms"]),
                            "removed": str(result["removed"]),
                            "missing": ", ".join(result["missing"]) or "–",
                        },
                    )
        return self.async_show_form(
            step_id="import",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_FILE): selector.FileSelector(
                        selector.FileSelectorConfig(accept=".json,application/json")
                    ),
                    vol.Optional(CONF_TEXT): selector.TextSelector(
                        selector.TextSelectorConfig(multiline=True)
                    ),
                    vol.Required(CONF_REPLACE, default=False): bool,
                }
            ),
            errors=errors,
            description_placeholders=placeholders,
        )


def _number(minimum: float, maximum: float, step: float, unit: str):
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=minimum,
            max=maximum,
            step=step,
            unit_of_measurement=unit,
            mode=selector.NumberSelectorMode.BOX,
        )
    )


class RoomFlow(ConfigSubentryFlow):
    """Add or edit a room."""

    def _schema(self, new: bool) -> vol.Schema:
        def sensor(device_class: str):
            return selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="sensor", device_class=device_class
                )
            )

        fields: dict[Any, Any] = {
            vol.Required(CONF_NAME): selector.TextSelector(),
            vol.Optional(CONF_TEMP_SENSOR): sensor("temperature"),
            vol.Optional(CONF_HUM_SENSOR): sensor("humidity"),
            vol.Required(CONF_DURATION, default=DEFAULT_DURATION): _number(
                0, 240, 1, UnitOfTime.MINUTES
            ),
        }
        if new:
            # Later these are changed with the number entities
            temperature = _number(TEMP_MIN, TEMP_MAX, 0.5, "°C")
            fields |= {
                vol.Required(
                    KEY_TEMP_LOW, default=ROOM_DEFAULTS[KEY_TEMP_LOW]
                ): temperature,
                vol.Required(
                    KEY_TEMP_HIGH, default=ROOM_DEFAULTS[KEY_TEMP_HIGH]
                ): temperature,
                vol.Required(
                    KEY_HUM_HIGH, default=ROOM_DEFAULTS[KEY_HUM_HIGH]
                ): _number(0, 100, 1, "%"),
            }
        return vol.Schema(fields)

    def _check(self, data: dict[str, Any], own_id: str | None) -> dict[str, str]:
        data[CONF_NAME] = data[CONF_NAME].strip()
        data[CONF_DURATION] = int(data[CONF_DURATION])
        if not data[CONF_NAME]:
            return {CONF_NAME: "name_required"}
        if any(
            subentry.data.get(CONF_NAME) == data[CONF_NAME]
            for subentry_id, subentry in self._get_entry().subentries.items()
            if subentry_id != own_id
        ):
            return {CONF_NAME: "name_exists"}
        if not data.get(CONF_TEMP_SENSOR) and not data.get(CONF_HUM_SENSOR):
            return {"base": "sensor_required"}
        if KEY_TEMP_LOW in data and data[KEY_TEMP_LOW] >= data[KEY_TEMP_HIGH]:
            return {KEY_TEMP_LOW: "limits"}
        return {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a room."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._check(user_input, None)
            if not errors:
                return self.async_create_entry(
                    title=user_input[CONF_NAME], data=user_input
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                self._schema(True), user_input
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Edit a room."""
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._check(user_input, subentry.subentry_id)
            if not errors:
                # Keep the first limits; a cleared sensor must really disappear
                keep = {k: v for k, v in subentry.data.items() if k in ROOM_DEFAULTS}
                return self.async_update_and_abort(
                    self._get_entry(),
                    subentry,
                    title=user_input[CONF_NAME],
                    data=keep | user_input,
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                self._schema(False), user_input or subentry.data
            ),
            errors=errors,
        )
