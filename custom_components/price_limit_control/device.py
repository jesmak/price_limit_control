"""What differs between the kinds of entity that can be controlled."""

from collections.abc import Mapping
from math import isfinite
from typing import Any

from homeassistant.components.climate import HVACMode
from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant

from .const import CONF_ENTITY, CONF_OFF_BELOW, CONF_ON_ABOVE, CONF_POWER_ENTITY


class Device:
    """A climate entity, a switch or a toggle helper that is turned off and back on."""

    def __init__(self, hass: HomeAssistant, settings: Mapping[str, Any]) -> None:
        """Take the entity, and the sensor of its power when there is one."""
        self._hass = hass
        self.entity_id: str = settings[CONF_ENTITY]
        self._climate = self.entity_id.startswith("climate.")
        self._power_entity: str | None = settings.get(CONF_POWER_ENTITY)
        self._off_below: float = settings.get(CONF_OFF_BELOW, 0)
        self._on_above: float = settings.get(CONF_ON_ABOVE, 0)

    @property
    def _state(self) -> str | None:
        state = self._hass.states.get(self.entity_id)
        return None if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN) else state.state

    @property
    def on(self) -> bool | None:
        """Return whether the entity is on, None when that isn't known."""
        return None if self._state is None else self._state != STATE_OFF

    @property
    def measured(self) -> bool:
        """Return whether the device has a power sensor."""
        return self._power_entity is not None

    @property
    def power_on(self) -> bool | None:
        """Return whether the device is on by the power it draws, None when that is between the limits or can't be read."""
        state = self._hass.states.get(self._power_entity) if self._power_entity else None
        try:
            power = float(state.state) if state else None
        except ValueError:
            return None
        if power is None or not isfinite(power) or self._off_below <= power <= self._on_above:
            return None
        return power > self._on_above

    @property
    def left_alone(self) -> bool:
        """Return whether the device is on without heating or cooling, which a price needn't stop."""
        return self._climate and self._state == HVACMode.FAN_ONLY

    @property
    def mode(self) -> str | None:
        """Return the mode to start in again, None for a device that has none or isn't in one."""
        return self._state if self._climate and self.on and not self.left_alone else None

    async def async_turn_off(self) -> None:
        """Turn the device off."""
        if self._climate:
            await self._async_set_mode(HVACMode.OFF)
        else:
            await self._hass.services.async_call("homeassistant", "turn_off", {"entity_id": self.entity_id}, blocking=True)

    async def async_turn_on(self, mode: str | None) -> None:
        """Turn the device on, a climate entity in the given mode, or in one Home Assistant picks when there is none."""
        if self._climate and mode:
            await self._async_set_mode(mode)
        else:
            await self._hass.services.async_call(
                "climate" if self._climate else "homeassistant", "turn_on", {"entity_id": self.entity_id}, blocking=True
            )

    async def _async_set_mode(self, mode: str) -> None:
        await self._hass.services.async_call("climate", "set_hvac_mode", {"entity_id": self.entity_id, "hvac_mode": mode}, blocking=True)
