"""A made-up heat pump, a heater on a switch, a door, a frost guard and a price that is known by the quarter."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

import pytest
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.price_limit_control.const import DOMAIN

PUMP = "climate.example_pump"
HEATER = "switch.example_heater"
DOOR = "binary_sensor.example_door"
FROST = "binary_sensor.example_frost"
PRICE = "sensor.example_price"
POWER = "sensor.example_power"
MEASURED = {"power_entity": POWER, "off_below": 10, "on_above": 100}
START = datetime.fromisoformat("2026-01-15T00:00:20+00:00")


class House:
    """Plays the devices, which obey while they can."""

    def __init__(self, hass: HomeAssistant, freezer: Any) -> None:
        self.hass, self.freezer = hass, freezer
        self.obeys = True
        # A slow device takes its commands, and the test sets its state later.
        self.slow = False
        self.commands: list[str] = []
        hass.services.async_register("climate", "set_hvac_mode", self._mode)
        hass.services.async_register("climate", "turn_on", self._climate_on)
        hass.services.async_register("homeassistant", "turn_on", self._switch)
        hass.services.async_register("homeassistant", "turn_off", self._switch)

    async def _mode(self, call: ServiceCall) -> None:
        self._obey(call.data["entity_id"], str(call.data["hvac_mode"]))

    async def _climate_on(self, call: ServiceCall) -> None:
        self._obey(call.data["entity_id"], "heat_cool")

    async def _switch(self, call: ServiceCall) -> None:
        self._obey(call.data["entity_id"], call.service.removeprefix("turn_"))

    def _obey(self, entity_id: str, state: str) -> None:
        self.commands.append(state)
        if not self.obeys:
            raise HomeAssistantError("No answer")
        if not self.slow:
            self.set(entity_id, state)

    def set(self, entity_id: str, state: str, **attributes: Any) -> None:
        self.hass.states.async_set(entity_id, state, attributes)

    def prices(self, hours: Sequence[float | Sequence[float]]) -> None:
        """Set the prices from midnight on, an hour's as one price or as its four quarters'."""
        quarters = [price for hour in hours for price in (hour if isinstance(hour, Sequence) else [hour] * 4)]
        midnight = START.replace(second=0)
        rows = [{"time": (midnight + timedelta(minutes=15 * n)).isoformat(), "price": price} for n, price in enumerate(quarters)]
        self.set(PRICE, "0", prices_today=rows, prices_tomorrow=[])

    async def add(self, entity_id: str = PUMP, limit: float | None = None, period: int = 60, **device: Any) -> MockConfigEntry:
        data = {"entity": entity_id, "force_off": [DOOR], "force_on": [FROST], "force_delay": 60, **device}
        if limit is not None:
            data["limit"] = limit
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="Example price",
            options={"price_entity": PRICE, "limit": 10, "period": period},
            subentries_data=[ConfigSubentryData(data=data, subentry_type="device", title="Example", unique_id=None)],
        )
        entry.add_to_hass(self.hass)
        await self.hass.config_entries.async_setup(entry.entry_id)
        await self.settle()
        return entry

    async def settle(self) -> None:
        await self.hass.async_block_till_done()
        await self.hass.async_block_till_done()

    async def until(self, clock: str) -> None:
        """Let the time pass to the given time of the day, half a minute at a time."""
        end = datetime.fromisoformat(f"2026-01-15T{clock}:20+00:00")
        while dt_util.utcnow() < end:
            self.freezer.tick(timedelta(seconds=30))
            async_fire_time_changed(self.hass, dt_util.utcnow())
            await self.settle()

    def state(self, entity_id: str = PUMP) -> str:
        return self.hass.states.get(entity_id).state

    @property
    def reason(self) -> str:
        return self.state("sensor.example_state_of_control")

    async def control(self, on: bool) -> None:
        # The fixture plays homeassistant.turn_on, so the switch's own service is used.
        await self.hass.services.async_call(
            "switch", "turn_on" if on else "turn_off", {"entity_id": "switch.example_price_control"}, blocking=True
        )
        await self.settle()


@pytest.fixture
async def house(hass: HomeAssistant, freezer: Any) -> House:
    """Return a house with the pump heating, the door closed and cheap electricity."""
    freezer.move_to(START)
    house = House(hass, freezer)
    house.set(PUMP, "heat")
    house.set(HEATER, "on")
    house.set(DOOR, "off")
    house.set(FROST, "off")
    house.prices([5] * 24)
    return house
