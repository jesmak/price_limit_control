"""Price limit control: turns devices off while electricity is expensive or something else blocks them, and back on afterwards."""

from dataclasses import dataclass
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .controller import Controller

PLATFORMS = [Platform.SENSOR, Platform.SWITCH]
SAVE_DELAY = 5


@dataclass
class Runtime:
    """The controllers of an entry's devices by their subentry, and what is stored of them."""

    store: Store[dict[str, Any]]
    controllers: dict[str, Controller]

    def data(self) -> dict[str, Any]:
        """Return what is stored of every device."""
        return {subentry_id: controller.data for subentry_id, controller in self.controllers.items()}


type PriceLimitConfigEntry = ConfigEntry[Runtime]


def _store(hass: HomeAssistant, entry: PriceLimitConfigEntry) -> Store[dict[str, Any]]:
    return Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")


async def async_setup_entry(hass: HomeAssistant, entry: PriceLimitConfigEntry) -> bool:
    """Set up a price limit and its devices."""
    store = _store(hass, entry)
    stored = await store.async_load() or {}
    runtime = entry.runtime_data = Runtime(store, {})

    def save() -> None:
        store.async_delay_save(runtime.data, SAVE_DELAY)

    for subentry_id, subentry in entry.subentries.items():
        runtime.controllers[subentry_id] = Controller(hass, entry, subentry, stored.get(subentry_id, {}), save)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    for controller in runtime.controllers.values():
        controller.start()
    entry.async_on_unload(entry.add_update_listener(_async_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PriceLimitConfigEntry) -> bool:
    """Unload a price limit."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        for controller in entry.runtime_data.controllers.values():
            controller.stop()
        await entry.runtime_data.store.async_save(entry.runtime_data.data())
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: PriceLimitConfigEntry) -> None:
    """Remove what was stored of the devices."""
    await _store(hass, entry).async_remove()


async def _async_updated(hass: HomeAssistant, entry: PriceLimitConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
