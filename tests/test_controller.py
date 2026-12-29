"""When a device is stopped and started, and the reason that is kept."""

import asyncio
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.price_limit_control import Store

from .conftest import DOOR, FROST, HEATER, PRICE, PUMP, House


async def test_the_price_stops_the_device_and_starts_it_in_its_mode(house: House) -> None:
    house.set(PUMP, "cool")
    house.prices([5, 20, 20, 5, 5])
    await house.add()
    await house.until("00:29")
    assert (house.state(), house.reason) == ("cool", "allowed")
    # The coming hour averages 5, 5, 20 and 20.
    await house.until("00:31")
    assert (house.state(), house.reason) == ("off", "price")
    await house.until("02:46")
    assert (house.state(), house.reason) == ("cool", "allowed")
    assert house.commands == ["off", "cool"]


async def test_a_short_peak_is_averaged_away(house: House) -> None:
    house.prices([5, [20, 5, 5, 5], 5, 5])
    await house.add()
    await house.until("03:00")
    assert house.commands == []


async def test_the_price_leaves_the_device_as_it_is_for_the_period(house: House) -> None:
    # The average falls under the limit at 00:15 already.
    house.prices([[30, 5, 5, 5], 5, 5])
    await house.add()
    assert house.reason == "price"
    await house.until("00:59")
    assert house.state() == "off"
    await house.until("01:01")
    assert house.state() == "heat"


async def test_the_users_off_stays(house: House) -> None:
    house.prices([5, 20, 5, 5])
    await house.add()
    house.set(PUMP, "off")
    await house.until("03:00")
    assert (house.state(), house.reason, house.commands) == ("off", "user", [])


async def test_a_device_added_while_off_stays_off(house: House) -> None:
    house.set(PUMP, "off")
    await house.add()
    await house.until("00:30")
    assert (house.reason, house.commands) == ("user", [])


async def test_the_user_can_start_the_device_at_any_price_for_a_period(house: House) -> None:
    house.prices([20] * 5)
    await house.add()
    await house.until("00:20")
    house.set(PUMP, "heat")
    await house.settle()
    assert house.reason == "allowed"
    await house.until("01:19")
    assert house.state() == "heat"
    await house.until("01:22")
    assert (house.state(), house.reason) == ("off", "price")


async def test_a_door_stops_the_device_after_its_delay(house: House) -> None:
    await house.add()
    house.set(DOOR, "on")
    await house.settle()
    # Open again within the delay, the door has to stay open for a whole delay anew.
    house.freezer.tick(50)
    house.set(DOOR, "off")
    await house.settle()
    house.set(DOOR, "on")
    await house.until("00:01")
    assert house.commands == []
    house.set(DOOR, "off")
    await house.until("00:05")
    assert house.commands == []
    house.set(DOOR, "on")
    await house.until("00:07")
    assert (house.state(), house.reason) == ("off", "forced_off")
    house.set(DOOR, "off")
    await house.settle()
    house.freezer.tick(50)
    await house.settle()
    assert house.state() == "off"
    await house.until("00:09")
    assert (house.state(), house.reason) == ("heat", "allowed")


async def test_the_reason_follows_the_block_in_force(house: House) -> None:
    house.prices([5, 20, 20, 5, 5])
    await house.add()
    house.set(DOOR, "on")
    await house.until("01:00")
    assert house.reason == "forced_off"
    house.set(DOOR, "off")
    await house.until("01:02")
    assert (house.state(), house.reason) == ("off", "price")


async def test_fan_only_is_left_alone(house: House) -> None:
    house.set(PUMP, "fan_only")
    house.set(DOOR, "on")
    house.prices([20] * 3)
    await house.add()
    await house.until("01:30")
    assert (house.reason, house.commands) == ("allowed", [])


async def test_switching_the_price_control_never_starts_the_device(house: House) -> None:
    house.prices([20, 20, 5, 5])
    await house.add()
    assert house.reason == "price"
    await house.control(False)
    assert (house.state(), house.reason) == ("off", "user")
    await house.control(True)
    await house.until("03:00")
    assert (house.reason, house.commands) == ("user", ["off"])


async def test_without_the_price_control_only_the_door_stops_the_device(house: House) -> None:
    house.prices([5, 20, 20, 20])
    await house.add()
    await house.control(False)
    await house.until("01:30")
    assert house.commands == []
    house.set(DOOR, "on")
    await house.until("01:32")
    assert house.reason == "forced_off"
    await house.control(True)
    house.set(DOOR, "off")
    await house.until("01:34")
    assert (house.state(), house.reason) == ("off", "price")


async def test_a_missing_price_changes_nothing(house: House) -> None:
    house.prices([20, 20, 20])
    await house.add()
    house.set(PRICE, "unavailable")
    await house.until("02:00")
    assert (house.state(), house.reason) == ("off", "price")
    # The sensor keeps its last price as its state, but has no price for today.
    house.set(PRICE, "5", prices_today=[], prices_tomorrow=[])
    await house.until("04:00")
    assert house.state() == "off"


async def test_a_device_that_does_not_obey_is_told_again(house: House) -> None:
    house.obeys = False
    house.prices([20] * 3)
    await house.add()
    await house.until("00:10")
    assert (house.state(), house.commands) == ("heat", ["off"])
    house.obeys = True
    await house.until("00:20")
    assert (house.state(), house.reason, house.commands) == ("off", "price", ["off", "off"])


async def test_a_device_that_did_not_obey_is_told_again_after_a_reload(hass: HomeAssistant, house: House) -> None:
    house.obeys = False
    house.prices([20] * 3)
    entry = await house.add()
    await house.until("00:02")
    assert (house.state(), house.commands) == ("heat", ["off"])
    house.obeys = True
    await hass.config_entries.async_reload(entry.entry_id)
    await house.settle()
    await house.until("00:04")
    assert (house.state(), house.reason, house.commands) == ("off", "price", ["off", "off"])


async def test_an_unavailable_device_comes_back_as_it_was(house: House) -> None:
    await house.add()
    house.set(PUMP, "unavailable")
    await house.until("00:05")
    assert house.reason == "allowed"
    house.set(PUMP, "heat")
    await house.until("00:10")
    assert (house.reason, house.commands) == ("allowed", [])


async def test_a_switch_is_turned_off_and_on_with_its_own_limit(house: House) -> None:
    house.prices([12, 12, 20, 20, 5, 5])
    await house.add(HEATER, limit=15)
    await house.until("01:00")
    assert house.commands == []
    await house.until("02:00")
    assert (house.state(HEATER), house.reason) == ("off", "price")
    await house.until("04:30")
    assert (house.state(HEATER), house.commands) == ("on", ["off", "on"])


async def test_a_reload_keeps_the_reason_the_mode_and_the_period(hass: HomeAssistant, house: House) -> None:
    house.set(PUMP, "cool")
    house.prices([[30, 5, 5, 5], 5, 5])
    entry = await house.add()
    await house.until("00:30")
    await hass.config_entries.async_reload(entry.entry_id)
    await house.settle()
    await house.until("00:59")
    assert (house.state(), house.reason) == ("off", "price")
    await house.until("01:01")
    assert house.state() == "cool"


async def test_a_changed_limit_is_judged_at_once(hass: HomeAssistant, house: House) -> None:
    house.prices([20] * 3)
    entry = await house.add()
    assert house.state() == "off"
    hass.config_entries.async_update_entry(entry, options={**entry.options, "limit": 30})
    await house.settle()
    await house.until("00:02")
    assert (house.state(), house.reason) == ("heat", "allowed")


async def test_a_changed_period_is_judged_at_once(hass: HomeAssistant, house: House) -> None:
    house.prices([[30, 5, 5, 5], 5, 5])
    entry = await house.add()
    assert house.state() == "off"
    hass.config_entries.async_update_entry(entry, options={**entry.options, "period": 120})
    await house.settle()
    await house.until("00:02")
    assert (house.state(), house.reason) == ("heat", "allowed")


async def test_a_device_changed_to_another_starts_from_nothing(hass: HomeAssistant, house: House) -> None:
    house.prices([20, 20, 5, 5])
    entry = await house.add()
    assert house.reason == "price"
    house.set(HEATER, "off")
    subentry = next(iter(entry.subentries.values()))
    hass.config_entries.async_update_subentry(entry, subentry, data={**subentry.data, "entity": HEATER})
    await house.settle()
    await house.until("03:00")
    assert (house.state(HEATER), house.reason, house.commands) == ("off", "user", ["off"])


async def test_switching_the_price_control_on_stops_a_running_device(house: House) -> None:
    house.prices([20] * 3)
    await house.add()
    await house.control(False)
    house.set(PUMP, "heat")
    await house.settle()
    await house.control(True)
    assert (house.state(), house.reason) == ("off", "price")


async def test_the_price_control_stays_off_over_a_reload(hass: HomeAssistant, house: House) -> None:
    entry = await house.add()
    await house.control(False)
    await hass.config_entries.async_reload(entry.entry_id)
    await house.settle()
    assert house.state("switch.example_price_control") == "off"


async def test_a_door_stops_a_device_the_user_started(house: House) -> None:
    house.prices([20] * 3)
    await house.add()
    house.set(PUMP, "heat")
    await house.settle()
    house.set(DOOR, "on")
    await house.until("00:02")
    assert (house.state(), house.reason) == ("off", "forced_off")


async def test_the_users_off_stays_when_the_device_was_unavailable(house: House) -> None:
    await house.add()
    house.set(PUMP, "off")
    await house.settle()
    house.set(PUMP, "unavailable")
    await house.until("00:03")
    house.set(PUMP, "off")
    await house.until("00:30")
    assert (house.reason, house.commands) == ("user", [])


async def test_nothing_is_stored_while_nothing_changes(house: House) -> None:
    entry = await house.add()
    await house.until("00:02")
    with patch.object(entry.runtime_data.store, "async_delay_save") as save:
        await house.until("00:10")
        assert not save.called
        house.set(PUMP, "off")
        await house.settle()
        assert save.called


async def test_a_stopped_device_that_was_unavailable_is_started_again(house: House) -> None:
    house.prices([20, 5, 5])
    await house.add()
    house.set(PUMP, "unavailable")
    await house.until("00:05")
    house.set(PUMP, "off")
    await house.until("01:02")
    assert (house.state(), house.reason) == ("heat", "allowed")


async def test_switching_the_price_control_on_again_changes_nothing(house: House) -> None:
    house.prices([[30, 5, 5, 5], 5, 5])
    await house.add()
    await house.until("00:20")
    await house.control(True)
    assert (house.state(), house.reason) == ("off", "price")


async def test_an_off_obeyed_late_is_not_the_users(house: House) -> None:
    await house.add()
    house.slow = True
    house.set(DOOR, "on")
    await house.until("00:02")
    house.set(DOOR, "off")
    await house.until("00:04")
    house.slow = False
    house.set(PUMP, "off")
    await house.until("00:06")
    assert (house.state(), house.reason) == ("heat", "allowed")


async def test_an_off_never_obeyed_is_forgotten(house: House) -> None:
    await house.add()
    house.slow = True
    house.set(DOOR, "on")
    await house.until("00:02")
    house.set(DOOR, "off")
    await house.until("00:20")
    assert house.reason == "allowed"
    house.set(PUMP, "off")
    await house.until("00:22")
    assert (house.reason, house.commands) == ("user", ["off"])


async def test_a_door_that_cannot_be_read_is_as_it_was(hass: HomeAssistant, house: House) -> None:
    entry = await house.add()
    house.set(DOOR, "unavailable")
    await house.until("00:03")
    assert house.state() == "heat"
    house.set(DOOR, "on")
    await house.until("00:05")
    house.set(DOOR, "unavailable")
    await house.until("00:08")
    await hass.config_entries.async_reload(entry.entry_id)
    await house.settle()
    assert (house.state(), house.reason) == ("off", "forced_off")
    house.set(DOOR, "off")
    await house.until("00:10")
    assert (house.state(), house.reason) == ("heat", "allowed")


async def test_the_price_decides_at_once_when_a_force_ends(house: House) -> None:
    house.prices([5, 20, 20, 20])
    await house.add()
    house.set(DOOR, "on")
    await house.until("00:25")
    house.set(DOOR, "off")
    await house.until("00:28")
    assert house.state() == "heat"
    await house.until("00:31")
    assert (house.state(), house.reason) == ("off", "price")
    house.set(FROST, "on")
    await house.until("00:33")
    assert (house.state(), house.reason) == ("heat", "forced_on")
    house.set(FROST, "off")
    await house.until("00:35")
    assert (house.state(), house.reason) == ("off", "price")


async def test_a_force_on_keeps_the_price_from_stopping_the_device(house: House) -> None:
    house.prices([20] * 3)
    house.set(FROST, "on")
    await house.add()
    await house.until("01:30")
    assert (house.state(), house.reason, house.commands) == ("heat", "forced_on", [])


async def test_a_force_on_starts_what_the_user_turned_off_and_turns_it_off_after(hass: HomeAssistant, house: House) -> None:
    entry = await house.add()
    house.set(PUMP, "cool")
    await house.settle()
    house.set(PUMP, "off")
    house.set(FROST, "on")
    await house.until("00:02")
    assert (house.state(), house.reason) == ("cool", "forced_on")
    await hass.config_entries.async_reload(entry.entry_id)
    await house.settle()
    house.set(FROST, "off")
    await house.until("00:04")
    assert (house.state(), house.reason) == ("off", "user")
    await house.until("00:30")
    assert house.commands == ["cool", "off"]


async def test_a_device_turned_off_during_a_force_on_starts_again_until_it_ends(house: House) -> None:
    house.set(FROST, "on")
    await house.add()
    house.set(PUMP, "off")
    await house.until("00:01")
    assert (house.state(), house.reason) == ("heat", "forced_on")
    house.set(FROST, "off")
    await house.until("00:03")
    assert (house.state(), house.reason) == ("off", "user")


async def test_a_force_off_wins_over_a_force_on(house: House) -> None:
    house.set(FROST, "on")
    await house.add()
    house.set(DOOR, "on")
    await house.until("00:02")
    assert (house.state(), house.reason) == ("off", "forced_off")
    house.set(DOOR, "off")
    await house.until("00:04")
    assert (house.state(), house.reason) == ("heat", "forced_on")


async def test_a_climate_entity_never_seen_on_starts_in_a_mode_of_home_assistants(house: House) -> None:
    house.set(PUMP, "off")
    house.set(FROST, "on")
    await house.add()
    await house.until("00:01")
    assert (house.state(), house.reason) == ("heat_cool", "forced_on")


@pytest.mark.parametrize("rows", [[{"time": "2026-01-15T00:00:00+00:00", "price": "-"}], [{"start": 1}], [5], [{"time": None, "price": 5}]])
async def test_prices_in_an_odd_shape_are_unknown(house: House, rows: list[Any], caplog: pytest.LogCaptureFixture) -> None:
    house.set(PRICE, "5", prices_today=rows, prices_tomorrow=[])
    await house.add()
    house.set(DOOR, "on")
    await house.until("00:05")
    assert (house.state(), house.reason) == ("off", "forced_off")
    assert caplog.text.count("can't be read") == 1


async def test_the_period_under_way_ends_with_a_force(house: House) -> None:
    # The average falls under the limit at 00:15, within the period of the price's stop.
    house.prices([[30, 5, 5, 5], 5, 5])
    await house.add()
    house.set(DOOR, "on")
    await house.until("00:20")
    assert house.reason == "forced_off"
    house.set(DOOR, "off")
    await house.until("00:22")
    assert (house.state(), house.reason) == ("heat", "allowed")


async def test_a_closed_door_that_cannot_be_read_does_not_hold_the_force(hass: HomeAssistant, house: House) -> None:
    back_door = "binary_sensor.example_back_door"
    house.set(back_door, "off")
    entry = await house.add(force_off=[DOOR, back_door])
    house.set(back_door, "unavailable")
    house.set(DOOR, "on")
    await house.until("00:03")
    await hass.config_entries.async_reload(entry.entry_id)
    await house.settle()
    assert house.reason == "forced_off"
    house.set(DOOR, "off")
    await house.until("00:05")
    assert (house.state(), house.reason) == ("heat", "allowed")


async def test_switching_the_price_control_off_leaves_a_running_device_on(house: House) -> None:
    house.obeys = False
    house.prices([20] * 3)
    await house.add()
    await house.until("00:16")
    house.obeys = True
    await house.control(False)
    await house.until("00:40")
    assert (house.state(), house.reason, house.commands) == ("heat", "allowed", ["off", "off"])


async def test_an_off_obeyed_after_the_price_control_was_switched_off_stays(house: House) -> None:
    house.slow = True
    house.prices([20] * 3)
    await house.add()
    await house.control(False)
    house.slow = False
    house.set(PUMP, "off")
    await house.until("00:20")
    assert (house.state(), house.reason) == ("off", "user")


async def test_switching_the_price_control_off_during_a_force_starts_nothing_later(house: House) -> None:
    house.prices([20] * 3)
    await house.add()
    house.set(DOOR, "on")
    await house.until("00:03")
    await house.control(False)
    house.set(DOOR, "off")
    await house.until("00:06")
    assert (house.state(), house.reason) == ("off", "user")


async def test_renamed_entities_are_followed_with_what_is_stored(hass: HomeAssistant, house: House) -> None:
    registry = register(hass, PUMP, DOOR, PRICE)
    house.set(DOOR, "on")
    entry = await house.add()
    await house.control(False)
    assert (house.state(), house.reason) == ("off", "forced_off")

    new = {PUMP: "climate.renamed_pump", DOOR: "binary_sensor.renamed_door", PRICE: "sensor.renamed_price"}
    for old_id, new_id in new.items():
        state = hass.states.get(old_id)
        registry.async_update_entity(old_id, new_entity_id=new_id)
        hass.states.async_remove(old_id)
        # The door can't be read at first, so it is as it was stored.
        if old_id != DOOR:
            hass.states.async_set(new_id, state.state, state.attributes)
        await house.settle()
    subentry = next(iter(entry.subentries.values()))
    assert entry.options["price_entity"] == new[PRICE]
    assert (subentry.data["entity"], subentry.data["force_off"], subentry.data["force_on"]) == (new[PUMP], [new[DOOR]], [FROST])
    assert house.reason == "forced_off"
    assert house.state("switch.example_price_control") == "off"

    house.set(new[DOOR], "off")
    await house.until("00:03")
    assert (house.state(new[PUMP]), house.reason) == ("heat", "allowed")


def register(hass: HomeAssistant, *entity_ids: str) -> er.EntityRegistry:
    registry = er.async_get(hass)
    for entity_id in entity_ids:
        domain, object_id = entity_id.split(".")
        # Out of the way for a moment, as an ID with a state isn't given to a new entity.
        state = hass.states.get(entity_id)
        hass.states.async_remove(entity_id)
        registry.async_get_or_create(domain, "test", object_id, suggested_object_id=object_id)
        hass.states.async_set(entity_id, state.state, state.attributes)
    return registry


async def test_a_rename_during_a_reload_keeps_what_is_stored(hass: HomeAssistant, house: House) -> None:
    registry = register(hass, PUMP, PRICE)
    entry = await house.add()
    await house.control(False)
    loading, goes_on = asyncio.Event(), asyncio.Event()
    load = Store.async_load

    async def slow_load(store: Store) -> Any:
        loading.set()
        await goes_on.wait()
        return await load(store)

    with patch.object(Store, "async_load", slow_load):
        registry.async_update_entity(PRICE, new_entity_id="sensor.renamed_price")
        await loading.wait()
        registry.async_update_entity(PUMP, new_entity_id="climate.renamed_pump")
        goes_on.set()
        await house.settle()
    assert next(iter(entry.subentries.values())).data["entity"] == "climate.renamed_pump"
    assert house.state("switch.example_price_control") == "off"


async def test_a_renamed_price_leaves_the_device_as_it_is_for_the_period(hass: HomeAssistant, house: House) -> None:
    registry = register(hass, PRICE)
    # The average falls under the limit at 00:15 already.
    house.prices([[30, 5, 5, 5], 5, 5])
    await house.add()
    await house.until("00:20")
    state = hass.states.get(PRICE)
    registry.async_update_entity(PRICE, new_entity_id="sensor.renamed_price")
    hass.states.async_remove(PRICE)
    hass.states.async_set("sensor.renamed_price", state.state, state.attributes)
    await house.until("00:59")
    assert (house.state(), house.reason) == ("off", "price")
    await house.until("01:01")
    assert house.state() == "heat"
