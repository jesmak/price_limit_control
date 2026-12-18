"""Choosing the price, the limit and the devices."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
)

from .const import (
    CONF_BLOCKER_DELAY,
    CONF_BLOCKERS,
    CONF_ENTITY,
    CONF_LIMIT,
    CONF_PERIOD,
    CONF_PRICE_ENTITY,
    DOMAIN,
    SUBENTRY_DEVICE,
)

PRICE = NumberSelector(NumberSelectorConfig(min=-1000, max=1000, step="any", mode=NumberSelectorMode.BOX))
PERIOD = NumberSelector(NumberSelectorConfig(min=15, max=480, step=15, unit_of_measurement="min", mode=NumberSelectorMode.BOX))
DELAY = NumberSelector(NumberSelectorConfig(min=0, max=3600, step=1, unit_of_measurement="s", mode=NumberSelectorMode.BOX))


def _schema(values: Mapping[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_PRICE_ENTITY, default=values.get(CONF_PRICE_ENTITY, vol.UNDEFINED)): EntitySelector(
                EntitySelectorConfig(domain=["sensor", "input_number"])
            ),
            vol.Required(CONF_LIMIT, default=values.get(CONF_LIMIT, vol.UNDEFINED)): PRICE,
            vol.Required(CONF_PERIOD, default=values.get(CONF_PERIOD, 60)): PERIOD,
        }
    )


class PriceLimitConfigFlow(ConfigFlow, domain=DOMAIN):
    """Adds a price limit."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> PriceLimitOptionsFlow:
        """Return the flow of the settings."""
        return PriceLimitOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        """Return the flow of a device."""
        return {SUBENTRY_DEVICE: DeviceSubentryFlow}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the price, the limit and the period."""
        if user_input is not None:
            self._async_abort_entries_match({CONF_PRICE_ENTITY: user_input[CONF_PRICE_ENTITY]})
            state = self.hass.states.get(user_input[CONF_PRICE_ENTITY])
            return self.async_create_entry(title=state.name if state else user_input[CONF_PRICE_ENTITY], data={}, options=user_input)
        return self.async_show_form(step_id="user", data_schema=_schema({}))


class PriceLimitOptionsFlow(OptionsFlow):
    """Changes the price, the limit or the period."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the same things again."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(step_id="init", data_schema=_schema(self.config_entry.options))


class DeviceSubentryFlow(ConfigSubentryFlow):
    """Adds or changes a device."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Ask for a new device."""
        return self._form("user", user_input, {})

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Ask for the same things again."""
        subentry = self._get_reconfigure_subentry()
        return self._form("reconfigure", user_input, {CONF_NAME: subentry.title, **subentry.data})

    def _form(self, step_id: str, user_input: dict[str, Any] | None, values: Mapping[str, Any]) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if self._taken(user_input[CONF_ENTITY]):
                errors[CONF_ENTITY] = "already_configured"
            else:
                data = dict(user_input)
                name = data.pop(CONF_NAME)
                if self.source == "reconfigure":
                    return self.async_update_and_abort(self._get_entry(), self._get_reconfigure_subentry(), title=name, data=data)
                return self.async_create_entry(title=name, data=data)
        return self.async_show_form(step_id=step_id, data_schema=self._schema(user_input or values), errors=errors)

    def _taken(self, entity_id: str) -> bool:
        """Return whether another device, of any entry, is the same entity. Two limits would fight over it."""
        own = self._get_reconfigure_subentry().subentry_id if self.source == "reconfigure" else None
        return any(
            subentry.data[CONF_ENTITY] == entity_id and subentry.subentry_id != own
            for entry in self.hass.config_entries.async_entries(DOMAIN)
            for subentry in entry.subentries.values()
        )

    def _schema(self, values: Mapping[str, Any]) -> vol.Schema:
        # The optional ones get a suggested value rather than a default, so that the field can be emptied.
        return vol.Schema(
            {
                vol.Required(CONF_NAME, default=values.get(CONF_NAME, vol.UNDEFINED)): TextSelector(),
                vol.Required(CONF_ENTITY, default=values.get(CONF_ENTITY, vol.UNDEFINED)): EntitySelector(
                    EntitySelectorConfig(domain=["climate", "switch", "input_boolean"])
                ),
                vol.Optional(CONF_LIMIT, description={"suggested_value": values.get(CONF_LIMIT)}): PRICE,
                vol.Optional(CONF_BLOCKERS, description={"suggested_value": values.get(CONF_BLOCKERS)}): EntitySelector(
                    EntitySelectorConfig(domain="binary_sensor", multiple=True)
                ),
                vol.Required(CONF_BLOCKER_DELAY, default=values.get(CONF_BLOCKER_DELAY, 60)): DELAY,
            }
        )
