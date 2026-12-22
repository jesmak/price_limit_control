"""What differs between the kinds of entity that can be controlled."""

from homeassistant.components.climate import HVACMode
from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant


class Device:
    """A climate entity, a switch or a toggle helper that is turned off and back on."""

    def __init__(self, hass: HomeAssistant, entity_id: str) -> None:
        """Take the entity."""
        self._hass = hass
        self.entity_id = entity_id
        self._climate = entity_id.startswith("climate.")

    @property
    def _state(self) -> str | None:
        state = self._hass.states.get(self.entity_id)
        return None if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN) else state.state

    @property
    def on(self) -> bool | None:
        """Return whether the device is on, None when that isn't known."""
        return None if self._state is None else self._state != STATE_OFF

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
