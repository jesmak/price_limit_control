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
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
)

from .const import (
    CONF_ENTITY,
    CONF_FORCE_DELAY,
    CONF_FORCE_OFF,
    CONF_FORCE_ON,
    CONF_LIMIT,
    CONF_OFF_BELOW,
    CONF_ON_ABOVE,
    CONF_PERIOD,
    CONF_POWER_ENTITY,
    CONF_PRICE_ENTITY,
    DOMAIN,
    SUBENTRY_DEVICE,
)

PRICE = NumberSelector(NumberSelectorConfig(step="any", mode=NumberSelectorMode.BOX))
POWER = NumberSelector(NumberSelectorConfig(min=0, step="any", mode=NumberSelectorMode.BOX))
PERIOD = NumberSelector(NumberSelectorConfig(min=15, max=480, step=15, unit_of_measurement="min", mode=NumberSelectorMode.BOX))
FORCES = EntitySelector(EntitySelectorConfig(domain=["binary_sensor", "input_boolean"], multiple=True))
DELAY = NumberSelector(NumberSelectorConfig(min=0, max=3600, step=1, unit_of_measurement="s", mode=NumberSelectorMode.BOX))


def _title(hass: HomeAssistant, price_entity: str) -> str:
    state = hass.states.get(price_entity)
    return state.name if state else price_entity


def _limits_fit(device: Mapping[str, Any]) -> bool:
    """Return whether a power sensor has both of its limits, in their order."""
    if CONF_POWER_ENTITY not in device:
        return True
    return CONF_OFF_BELOW in device and CONF_ON_ABOVE in device and device[CONF_OFF_BELOW] <= device[CONF_ON_ABOVE]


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
            return self.async_create_entry(title=_title(self.hass, user_input[CONF_PRICE_ENTITY]), data={}, options=user_input)
        return self.async_show_form(step_id="user", data_schema=_schema({}))


class PriceLimitOptionsFlow(OptionsFlow):
    """Changes the price, the limit or the period."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the same things again."""
        entry, errors = self.config_entry, {}
        if user_input is not None:
            price_entity = user_input[CONF_PRICE_ENTITY]
            others = [other for other in self.hass.config_entries.async_entries(DOMAIN) if other.entry_id != entry.entry_id]
            if any(other.options[CONF_PRICE_ENTITY] == price_entity for other in others):
                errors[CONF_PRICE_ENTITY] = "already_configured"
            else:
                if price_entity != entry.options[CONF_PRICE_ENTITY]:
                    # The options go in the same update, as each update reloads the entry.
                    self.hass.config_entries.async_update_entry(entry, title=_title(self.hass, price_entity), options=user_input)
                return self.async_create_entry(data=user_input)
        return self.async_show_form(step_id="init", data_schema=_schema(user_input or entry.options), errors=errors)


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
            elif not _limits_fit(user_input):
                errors[CONF_OFF_BELOW] = "power_limits"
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
                vol.Optional(CONF_FORCE_OFF, description={"suggested_value": values.get(CONF_FORCE_OFF)}): FORCES,
                vol.Optional(CONF_FORCE_ON, description={"suggested_value": values.get(CONF_FORCE_ON)}): FORCES,
                vol.Required(CONF_FORCE_DELAY, default=values.get(CONF_FORCE_DELAY, 60)): DELAY,
                vol.Optional(CONF_POWER_ENTITY, description={"suggested_value": values.get(CONF_POWER_ENTITY)}): EntitySelector(
                    EntitySelectorConfig(domain="sensor", device_class="power")
                ),
                vol.Optional(CONF_OFF_BELOW, description={"suggested_value": values.get(CONF_OFF_BELOW)}): POWER,
                vol.Optional(CONF_ON_ABOVE, description={"suggested_value": values.get(CONF_ON_ABOVE)}): POWER,
            }
        )
