"""Adding the integration and its options."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    BooleanSelector,
    DeviceSelector,
    DeviceSelectorConfig,
    EntityFilterSelectorConfig,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TimeSelector,
)

from .automatic import not_selectable, plan_from_options
from .const import (
    CONF_AUTO_BACKUP,
    CONF_AUTO_BATTERY,
    CONF_AUTO_ENABLED,
    CONF_AUTO_FROM,
    CONF_AUTO_RESTART,
    CONF_AUTO_SOFTWARE,
    CONF_AUTO_UNTIL,
    CONF_AUTO_WAIT_DAYS,
    CONF_AUTOMATIC,
    CONF_BLOCKED,
    CONF_COMMUNITY_LIST,
    CONF_HIDE_BLOCKED,
    CONF_NOTIFICATIONS,
    CONF_NOTIFY_DEVICES,
    CONF_NOTIFY_NEW,
    CONF_NOTIFY_PATH,
    CONF_NOTIFY_RESULT,
    CONF_PROTECT_SAFETY,
    DOMAIN,
    ZHA_DOMAIN,
)
from .watch import notification_options


def clean_options(user_input: dict[str, Any]) -> dict[str, Any]:
    """The options the way they are kept."""
    notify = notification_options(user_input)
    plan = plan_from_options(user_input)
    return {
        CONF_BLOCKED: list(user_input.get(CONF_BLOCKED) or []),
        CONF_PROTECT_SAFETY: bool(user_input.get(CONF_PROTECT_SAFETY, True)),
        CONF_HIDE_BLOCKED: bool(user_input.get(CONF_HIDE_BLOCKED, True)),
        CONF_COMMUNITY_LIST: bool(user_input.get(CONF_COMMUNITY_LIST, True)),
        CONF_NOTIFICATIONS: {
            CONF_NOTIFY_DEVICES: list(notify.get(CONF_NOTIFY_DEVICES) or []),
            CONF_NOTIFY_NEW: bool(notify.get(CONF_NOTIFY_NEW, True)),
            CONF_NOTIFY_RESULT: bool(notify.get(CONF_NOTIFY_RESULT, True)),
            CONF_NOTIFY_PATH: str(notify.get(CONF_NOTIFY_PATH) or "").strip(),
        },
        CONF_AUTOMATIC: {
            CONF_AUTO_ENABLED: plan.enabled,
            CONF_AUTO_FROM: plan.start.isoformat(),
            CONF_AUTO_UNTIL: plan.end.isoformat(),
            CONF_AUTO_BATTERY: plan.battery,
            CONF_AUTO_SOFTWARE: list(plan.software),
            CONF_AUTO_WAIT_DAYS: plan.wait_days,
            CONF_AUTO_RESTART: plan.restart,
            CONF_AUTO_BACKUP: plan.backup,
        },
    }


class FirmwareMonitorConfigFlow(ConfigFlow, domain=DOMAIN):
    """There is nothing to fill in: it uses ZHA."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Confirm."""
        if not self.hass.config_entries.async_entries(ZHA_DOMAIN, include_ignore=False, include_disabled=False):
            return self.async_abort(reason="no_zha")
        if user_input is None:
            return self.async_show_form(step_id="user")
        return self.async_create_entry(title="Zigbee Firmware Monitor", data={}, options=clean_options({}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> FirmwareMonitorOptionsFlow:
        """The options."""
        return FirmwareMonitorOptionsFlow()


class FirmwareMonitorOptionsFlow(OptionsFlowWithReload):
    """Blocked devices, the community list, the push messages and the automatic updates."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """One form."""
        errors: dict[str, str] = {}
        options = clean_options(dict(self.config_entry.options) if user_input is None else user_input)
        automatic = options[CONF_AUTOMATIC]
        if user_input is not None:
            if automatic[CONF_AUTO_FROM] != automatic[CONF_AUTO_UNTIL]:
                return self.async_create_entry(data=options)
            errors["base"] = "same_time"
        notify = options[CONF_NOTIFICATIONS]
        excluded = not_selectable(self.hass)
        software = [item for item in automatic[CONF_AUTO_SOFTWARE] if item not in excluded]
        schema = vol.Schema(
            {
                vol.Optional(CONF_BLOCKED, default=options[CONF_BLOCKED]): DeviceSelector(
                    DeviceSelectorConfig(
                        integration=ZHA_DOMAIN, entity=[EntityFilterSelectorConfig(domain="update")], multiple=True
                    )
                ),
                vol.Required(CONF_PROTECT_SAFETY, default=options[CONF_PROTECT_SAFETY]): BooleanSelector(),
                vol.Required(CONF_HIDE_BLOCKED, default=options[CONF_HIDE_BLOCKED]): BooleanSelector(),
                vol.Required(CONF_COMMUNITY_LIST, default=options[CONF_COMMUNITY_LIST]): BooleanSelector(),
                vol.Required(CONF_NOTIFICATIONS): section(
                    vol.Schema(
                        {
                            vol.Optional(CONF_NOTIFY_DEVICES, default=notify[CONF_NOTIFY_DEVICES]): DeviceSelector(
                                DeviceSelectorConfig(integration="mobile_app", multiple=True)
                            ),
                            vol.Optional(CONF_NOTIFY_NEW, default=notify[CONF_NOTIFY_NEW]): BooleanSelector(),
                            vol.Optional(CONF_NOTIFY_RESULT, default=notify[CONF_NOTIFY_RESULT]): BooleanSelector(),
                            vol.Optional(
                                CONF_NOTIFY_PATH, description={"suggested_value": notify[CONF_NOTIFY_PATH] or None}
                            ): TextSelector(),
                        }
                    ),
                    {"collapsed": False},
                ),
                vol.Required(CONF_AUTOMATIC): section(
                    vol.Schema(
                        {
                            vol.Optional(CONF_AUTO_ENABLED, default=automatic[CONF_AUTO_ENABLED]): BooleanSelector(),
                            vol.Optional(CONF_AUTO_FROM, default=automatic[CONF_AUTO_FROM]): TimeSelector(),
                            vol.Optional(CONF_AUTO_UNTIL, default=automatic[CONF_AUTO_UNTIL]): TimeSelector(),
                            vol.Optional(CONF_AUTO_BATTERY, default=automatic[CONF_AUTO_BATTERY]): BooleanSelector(),
                            vol.Optional(CONF_AUTO_SOFTWARE, default=software): EntitySelector(
                                EntitySelectorConfig(domain="update", multiple=True, exclude_entities=excluded)
                            ),
                            vol.Optional(CONF_AUTO_WAIT_DAYS, default=automatic[CONF_AUTO_WAIT_DAYS]): NumberSelector(
                                NumberSelectorConfig(min=0, max=30, step=1, mode=NumberSelectorMode.BOX)
                            ),
                            vol.Optional(CONF_AUTO_RESTART, default=automatic[CONF_AUTO_RESTART]): BooleanSelector(),
                            vol.Optional(CONF_AUTO_BACKUP, default=automatic[CONF_AUTO_BACKUP]): BooleanSelector(),
                        }
                    ),
                    {"collapsed": False},
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
