"""Price control on or off."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PriceLimitConfigEntry
from .entity import PriceLimitEntity


async def async_setup_entry(hass: HomeAssistant, entry: PriceLimitConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    """Add a switch for each device."""
    for subentry_id, controller in entry.runtime_data.controllers.items():
        async_add_entities([PriceControlSwitch(controller, "price_control")], config_subentry_id=subentry_id)


class PriceControlSwitch(PriceLimitEntity, SwitchEntity):
    """Whether the price may stop the device."""

    @property
    def is_on(self) -> bool:
        """Return whether it may."""
        return self._controller.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Let the price stop the device."""
        self._controller.set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Leave the device to its user."""
        self._controller.set_enabled(False)
