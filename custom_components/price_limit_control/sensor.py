"""Why a device is off."""

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PriceLimitConfigEntry
from .const import Reason
from .entity import PriceLimitEntity


async def async_setup_entry(hass: HomeAssistant, entry: PriceLimitConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    """Add a sensor for each device."""
    for subentry_id, controller in entry.runtime_data.controllers.items():
        async_add_entities([ReasonSensor(controller, "reason")], config_subentry_id=subentry_id)


class ReasonSensor(PriceLimitEntity, SensorEntity):
    """Why the device is off, or that it may run."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [str(reason) for reason in Reason]

    @property
    def native_value(self) -> str:
        """Return the reason."""
        return str(self._controller.reason)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the two prices that were compared."""
        average = self._controller.average
        return {"average_price": None if average is None else round(average, 4), "limit": self._controller.limit}
