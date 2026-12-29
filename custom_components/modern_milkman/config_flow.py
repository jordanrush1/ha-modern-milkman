"""Config flow, reauth, reconfigure, and options flow for Modern Milkman."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.components.calendar import CalendarEntityFeature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    ModernMilkmanAuthError,
    ModernMilkmanClient,
    ModernMilkmanConnectionError,
    ModernMilkmanRateLimitError,
)
from .const import (
    CONF_BASE_URL,
    CONF_CALENDAR_WEEKS,
    CONF_CUTOFF_FALLBACK_TIME,
    CONF_EXTERNAL_CALENDAR,
    CONF_HISTORY_DAYS,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
    DEFAULT_BASE_URL,
    DEFAULT_CALENDAR_WEEKS,
    DEFAULT_CUTOFF_TIME,
    DEFAULT_HISTORY_DAYS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_CALENDAR_WEEKS,
    MAX_HISTORY_DAYS,
    MAX_SCAN_INTERVAL,
    MIN_CALENDAR_WEEKS,
    MIN_HISTORY_DAYS,
    MIN_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)


def _writable_calendar_options(hass: HomeAssistant) -> list[SelectOptionDict]:
    """Return SelectSelector options for writable calendars plus built-in only."""
    options: list[SelectOptionDict] = [
        SelectOptionDict(value="", label="Built-in calendar only (recommended)")
    ]
    ent_reg = er.async_get(hass)
    for entity_id, entry in ent_reg.entities.items():
        if not entity_id.startswith("calendar."):
            continue
        if entry.platform == DOMAIN:
            continue
        state = hass.states.get(entity_id)
        if state is None:
            continue
        features = int(state.attributes.get("supported_features", 0) or 0)
        if features & CalendarEntityFeature.CREATE_EVENT:
            label = state.attributes.get("friendly_name") or entry.original_name or entity_id
            options.append(SelectOptionDict(value=entity_id, label=str(label)))
    return options


async def _validate_credentials(
    username: str,
    password: str,
    base_url: str,
) -> dict[str, Any]:
    """Verify credentials against The Modern Milkman API and return account info."""
    client = ModernMilkmanClient(
        username=username,
        password=password,
        base_url=base_url,
    )
    try:
        await client.async_login()
        user_state = await client.async_get_user_state()
    finally:
        await client.async_close()

    customer = user_state.get("customer") or {}
    user = customer.get("user") or user_state.get("user") or {}
    forename = str(user.get("forename") or "").strip()
    surname = str(user.get("surname") or "").strip()
    full_name = f"{forename} {surname}".strip()
    title = f"Modern Milkman ({full_name})" if full_name else "Modern Milkman"
    return {"title": title, "user": user}


class ModernMilkmanConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Modern Milkman."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Handle the initial setup step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            username = str(user_input[CONF_USERNAME]).strip()
            password = str(user_input[CONF_PASSWORD])
            scan_interval = int(user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
            ext_calendar = str(user_input.get(CONF_EXTERNAL_CALENDAR) or "").strip()

            try:
                info = await _validate_credentials(username, password, DEFAULT_BASE_URL)
            except ModernMilkmanAuthError:
                errors["base"] = "invalid_auth"
            except ModernMilkmanRateLimitError:
                errors["base"] = "rate_limited"
            except ModernMilkmanConnectionError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error during Modern Milkman setup")
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(username.lower())
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=info["title"],
                    data={
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                        CONF_BASE_URL: DEFAULT_BASE_URL,
                    },
                    options={
                        CONF_SCAN_INTERVAL: scan_interval,
                        CONF_EXTERNAL_CALENDAR: ext_calendar,
                        CONF_CALENDAR_WEEKS: DEFAULT_CALENDAR_WEEKS,
                        CONF_HISTORY_DAYS: DEFAULT_HISTORY_DAYS,
                        CONF_CUTOFF_FALLBACK_TIME: DEFAULT_CUTOFF_TIME,
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_USERNAME): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.EMAIL)
                ),
                vol.Required(CONF_PASSWORD): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                vol.Required(
                    CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                ),
                vol.Optional(
                    CONF_EXTERNAL_CALENDAR, default=""
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=_writable_calendar_options(self.hass),
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> config_entries.ConfigFlowResult:
        """Handle re-authentication when session/password fails."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Prompt user for updated Modern Milkman credentials."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            username = str(entry.data[CONF_USERNAME])
            password = str(user_input[CONF_PASSWORD])
            base_url = str(entry.data.get(CONF_BASE_URL, DEFAULT_BASE_URL))
            try:
                await _validate_credentials(username, password, base_url)
            except ModernMilkmanAuthError:
                errors["base"] = "invalid_auth"
            except ModernMilkmanRateLimitError:
                errors["base"] = "rate_limited"
            except ModernMilkmanConnectionError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error during Modern Milkman reauth")
                errors["base"] = "unknown"
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={CONF_PASSWORD: password},
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_PASSWORD): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            errors=errors,
            description_placeholders={"username": str(entry.data.get(CONF_USERNAME, ""))},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Handle updating account credentials or base URL."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            username = str(user_input[CONF_USERNAME]).strip()
            password = str(user_input[CONF_PASSWORD])
            base_url = str(user_input.get(CONF_BASE_URL) or DEFAULT_BASE_URL).strip().rstrip("/")
            try:
                info = await _validate_credentials(username, password, base_url)
            except ModernMilkmanAuthError:
                errors["base"] = "invalid_auth"
            except ModernMilkmanRateLimitError:
                errors["base"] = "rate_limited"
            except ModernMilkmanConnectionError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error during Modern Milkman reconfigure")
                errors["base"] = "unknown"
            else:
                new_uid = username.lower()
                if new_uid != (entry.unique_id or "").lower():
                    await self.async_set_unique_id(new_uid)
                    self._abort_if_unique_id_configured()
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=new_uid,
                    title=info["title"],
                    data_updates={
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                        CONF_BASE_URL: base_url,
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_USERNAME, default=entry.data.get(CONF_USERNAME, "")
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL)),
                vol.Required(
                    CONF_PASSWORD, default=""
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
                vol.Required(
                    CONF_BASE_URL,
                    default=entry.data.get(CONF_BASE_URL, DEFAULT_BASE_URL),
                ): str,
            }
        )
        return self.async_show_form(
            step_id="reconfigure", data_schema=schema, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> ModernMilkmanOptionsFlow:
        """Return the options flow handler."""
        return ModernMilkmanOptionsFlow()


class ModernMilkmanOptionsFlow(config_entries.OptionsFlow):
    """Handle Modern Milkman options."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Manage runtime options."""
        if user_input is not None:
            return self.async_create_entry(
                title="",
                data={
                    CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                    CONF_CALENDAR_WEEKS: int(user_input[CONF_CALENDAR_WEEKS]),
                    CONF_HISTORY_DAYS: int(user_input[CONF_HISTORY_DAYS]),
                    CONF_EXTERNAL_CALENDAR: str(
                        user_input.get(CONF_EXTERNAL_CALENDAR) or ""
                    ).strip(),
                    CONF_CUTOFF_FALLBACK_TIME: str(
                        user_input.get(CONF_CUTOFF_FALLBACK_TIME) or DEFAULT_CUTOFF_TIME
                    ).strip()[:5],
                },
            )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=int(
                        self.config_entry.options.get(
                            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
                        )
                    ),
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                ),
                vol.Required(
                    CONF_CALENDAR_WEEKS,
                    default=int(
                        self.config_entry.options.get(
                            CONF_CALENDAR_WEEKS, DEFAULT_CALENDAR_WEEKS
                        )
                    ),
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_CALENDAR_WEEKS, max=MAX_CALENDAR_WEEKS),
                ),
                vol.Required(
                    CONF_HISTORY_DAYS,
                    default=int(
                        self.config_entry.options.get(
                            CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS
                        )
                    ),
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_HISTORY_DAYS, max=MAX_HISTORY_DAYS),
                ),
                vol.Optional(
                    CONF_EXTERNAL_CALENDAR,
                    default=str(
                        self.config_entry.options.get(CONF_EXTERNAL_CALENDAR, "")
                    ),
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=_writable_calendar_options(self.hass),
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(
                    CONF_CUTOFF_FALLBACK_TIME,
                    default=str(
                        self.config_entry.options.get(
                            CONF_CUTOFF_FALLBACK_TIME, DEFAULT_CUTOFF_TIME
                        )
                    ),
                ): str,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
