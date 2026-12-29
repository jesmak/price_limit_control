"""A device that Home Assistant can't hear, as its entity shows only what was last told to it. The power tells the rest."""

import asyncio

import pytest
from homeassistant.core import HomeAssistant, ServiceCall

from .conftest import DOOR, FROST, MEASURED, POWER, PUMP, House


async def test_a_device_turned_off_with_its_remote_stays_off(house: House) -> None:
    house.set(POWER, "800")
    house.prices([5, 20, 5, 5])
    await house.add(**MEASURED)
    await house.until("00:05")
    house.set(POWER, "0")
    await house.until("00:10")
    assert house.reason == "allowed"
    await house.until("00:12")
    assert house.reason == "user"
    await house.until("03:30")
    assert (house.reason, house.commands) == ("user", [])


async def test_a_short_drop_of_the_power_means_nothing(house: House) -> None:
    house.set(POWER, "800")
    await house.add(**MEASURED)
    for minute in range(0, 50, 5):
        house.set(POWER, "0")
        await house.until(f"00:{minute + 3:02}")
        house.set(POWER, "800")
        await house.until(f"00:{minute + 5:02}")
    assert (house.reason, house.commands) == ("allowed", [])


async def test_a_device_started_with_its_remote_runs_for_a_period_and_is_stopped(house: House) -> None:
    house.set(POWER, "800")
    house.prices([20] * 5)
    await house.add(**MEASURED)
    house.set(POWER, "0")
    await house.until("00:20")
    assert (house.reason, house.commands) == ("price", ["off"])
    house.set(POWER, "900")
    await house.until("00:27")
    # The entity still shows off.
    assert (house.state(), house.reason) == ("off", "allowed")
    await house.until("01:20")
    assert house.commands == ["off"]
    await house.until("01:28")
    assert (house.reason, house.commands) == ("price", ["off", "off"])


async def test_an_open_door_stops_a_device_started_with_its_remote(house: House) -> None:
    house.set(POWER, "0")
    house.set(PUMP, "off")
    house.set(DOOR, "on")
    await house.add(**MEASURED)
    house.set(POWER, "900")
    await house.until("00:07")
    assert (house.reason, house.commands) == ("forced_off", ["off"])


async def test_power_between_the_limits_leaves_the_device_as_it_was(house: House) -> None:
    house.set(POWER, "800")
    house.prices([5, 5, 20, 20, 20, 5, 5])
    await house.add(**MEASURED)
    await house.until("00:05")
    # On, but idle.
    house.set(POWER, "24")
    await house.until("01:20")
    assert (house.reason, house.commands) == ("allowed", [])
    await house.until("01:40")
    assert (house.reason, house.commands) == ("price", ["off"])
    # Off, but warming its compressor.
    house.set(POWER, "50")
    await house.until("03:00")
    assert (house.reason, house.commands) == ("price", ["off"])


async def test_a_stop_that_never_reached_the_device_is_given_again(house: House) -> None:
    house.set(POWER, "800")
    house.prices([20] * 5)
    await house.add(**MEASURED)
    await house.until("00:14")
    assert (house.state(), house.reason, house.commands) == ("off", "price", ["off"])
    await house.until("00:17")
    assert (house.reason, house.commands) == ("price", ["off", "off"])
    house.set(POWER, "0")
    await house.until("01:30")
    assert (house.reason, house.commands) == ("price", ["off", "off"])


async def test_a_start_that_never_reached_the_device_is_given_again(house: House) -> None:
    house.set(POWER, "800")
    house.set(DOOR, "on")
    await house.add(**MEASURED)
    house.set(POWER, "0")
    await house.until("00:10")
    house.set(DOOR, "off")
    await house.until("00:25")
    assert (house.state(), house.reason, house.commands) == ("heat", "allowed", ["off", "heat"])
    await house.until("00:28")
    assert (house.reason, house.commands) == ("allowed", ["off", "heat", "heat"])
    # Idle from the start is as good as running.
    house.set(POWER, "24")
    await house.until("01:30")
    assert (house.reason, house.commands) == ("allowed", ["off", "heat", "heat"])


async def test_the_users_own_off_is_given_again_when_it_never_reached_the_device(house: House) -> None:
    house.set(POWER, "800")
    await house.add(**MEASURED)
    await house.until("00:05")
    house.set(PUMP, "off")
    await house.until("00:12")
    assert (house.reason, house.commands) == ("user", ["off"])


async def test_the_users_off_during_a_failed_start_stays(house: House) -> None:
    house.set(POWER, "800")
    house.set(DOOR, "on")
    await house.add(**MEASURED)
    house.set(POWER, "0")
    await house.until("00:05")
    house.set(DOOR, "off")
    await house.until("00:14")
    house.set(PUMP, "off")
    await house.until("01:00")
    assert (house.reason, house.commands) == ("user", ["off", "heat"])


async def test_a_force_on_starts_what_was_turned_off_with_the_remote(house: House) -> None:
    house.set(POWER, "800")
    await house.add(**MEASURED)
    await house.until("00:02")
    house.set(POWER, "0")
    await house.until("00:10")
    assert house.reason == "user"
    house.set(FROST, "on")
    await house.until("00:12")
    house.set(POWER, "800")
    await house.until("00:14")
    # The entity showed heat all along.
    assert (house.reason, house.commands) == ("forced_on", ["heat"])
    house.set(FROST, "off")
    await house.until("00:16")
    assert (house.reason, house.commands) == ("user", ["heat", "off"])


async def test_what_the_power_told_is_kept_over_a_reload(hass: HomeAssistant, house: House) -> None:
    house.set(POWER, "800")
    entry = await house.add(**MEASURED)
    await house.until("00:02")
    house.set(POWER, "0")
    await house.until("00:10")
    await hass.config_entries.async_reload(entry.entry_id)
    await house.settle()
    await house.until("00:30")
    assert (house.state(), house.reason, house.commands) == ("heat", "user", [])
    house.set(POWER, "800")
    await house.until("00:37")
    assert house.reason == "allowed"


async def test_a_start_that_never_reached_the_device_is_given_again_after_a_reload(hass: HomeAssistant, house: House) -> None:
    house.set(POWER, "800")
    house.set(DOOR, "on")
    entry = await house.add(**MEASURED)
    house.set(POWER, "0")
    await house.until("00:10")
    house.set(DOOR, "off")
    await house.until("00:12")
    assert (house.reason, house.commands) == ("allowed", ["off", "heat"])
    await hass.config_entries.async_reload(entry.entry_id)
    await house.settle()
    await house.until("00:30")
    assert (house.reason, house.commands) == ("allowed", ["off", "heat", "heat"])


async def test_a_stop_that_never_reached_the_device_is_given_again_after_a_reload(hass: HomeAssistant, house: House) -> None:
    house.set(POWER, "800")
    house.prices([20] * 5)
    entry = await house.add(**MEASURED)
    await house.until("00:02")
    assert (house.reason, house.commands) == ("price", ["off"])
    await hass.config_entries.async_reload(entry.entry_id)
    await house.settle()
    await house.until("00:20")
    assert (house.reason, house.commands) == ("price", ["off", "off"])


async def test_a_power_sensor_added_later_shows_that_the_remote_has_the_device_off(hass: HomeAssistant, house: House) -> None:
    house.set(POWER, "0")
    entry = await house.add()
    house.set(PUMP, "off")
    await house.settle()
    house.set(PUMP, "heat")
    await house.settle()
    subentry = next(iter(entry.subentries.values()))
    hass.config_entries.async_update_subentry(entry, subentry, data={**subentry.data, **MEASURED})
    await house.settle()
    await house.until("00:30")
    assert (house.reason, house.commands) == ("user", [])


async def test_without_the_power_sensor_the_entity_counts_again(hass: HomeAssistant, house: House) -> None:
    house.set(POWER, "800")
    entry = await house.add(**MEASURED)
    house.set(PUMP, "off")
    house.set(POWER, "0")
    await house.until("00:02")
    house.set(POWER, "800")
    await house.until("00:10")
    assert (house.state(), house.reason) == ("off", "allowed")
    subentry = next(iter(entry.subentries.values()))
    data = {key: value for key, value in subentry.data.items() if key not in MEASURED}
    hass.config_entries.async_update_subentry(entry, subentry, data=data)
    await house.settle()
    # The device already runs, and now its entity shows it too.
    assert (house.state(), house.reason, house.commands) == ("heat", "allowed", ["heat"])
    house.set(PUMP, "off")
    await house.until("00:30")
    assert (house.reason, house.commands) == ("user", ["heat"])


async def test_a_device_added_while_its_remote_has_it_on_is_the_users(house: House) -> None:
    house.set(POWER, "800")
    house.set(PUMP, "off")
    await house.add(**MEASURED)
    await house.until("00:10")
    assert (house.reason, house.commands) == ("allowed", [])


async def test_a_power_that_cannot_be_read_tells_nothing(house: House) -> None:
    house.set(POWER, "800")
    house.prices([20, 5, 5])
    await house.add(**MEASURED)
    await house.until("00:02")
    for state, clock in (("unavailable", "00:14"), ("unknown", "00:24"), ("nan", "00:34")):
        house.set(POWER, state)
        await house.until(clock)
        assert (house.reason, house.commands) == ("price", ["off"])
    await house.until("01:10")
    assert (house.state(), house.reason, house.commands) == ("heat", "allowed", ["off", "heat"])


async def test_a_command_that_fails_is_given_again_without_the_power(house: House) -> None:
    house.obeys = False
    house.set(POWER, "unavailable")
    house.prices([20] * 3)
    await house.add(**MEASURED)
    await house.until("00:20")
    assert (house.state(), house.commands) == ("heat", ["off", "off"])


async def test_a_start_missed_during_standby_is_given_again(house: House) -> None:
    house.set(POWER, "800")
    house.set(DOOR, "on")
    await house.add(**MEASURED)
    house.set(POWER, "50")
    await house.until("00:10")
    house.set(DOOR, "off")
    await house.until("00:14")
    house.set(POWER, "0")
    await house.until("00:35")
    assert (house.reason, house.commands) == ("allowed", ["off", "heat", "heat"])


async def test_a_stop_missed_while_idling_is_given_again(house: House) -> None:
    house.set(POWER, "24")
    house.prices([20] * 5)
    await house.add(**MEASURED)
    await house.until("00:05")
    house.set(POWER, "800")
    await house.until("00:17")
    assert (house.reason, house.commands) == ("price", ["off", "off"])


@pytest.mark.parametrize("gone", [POWER, PUMP])
async def test_a_gap_in_the_readings_breaks_the_five_minutes(house: House, gone: str) -> None:
    house.set(POWER, "800")
    await house.add(**MEASURED)
    await house.until("00:02")
    house.set(POWER, "0")
    await house.until("00:04")
    back = house.state(gone)
    house.set(gone, "unavailable")
    await house.until("00:14")
    house.set(gone, back)
    await house.until("00:16")
    assert house.reason == "allowed"


async def test_a_user_who_acts_before_a_command_returns_is_heard(hass: HomeAssistant, house: House) -> None:
    async def slow(call: ServiceCall) -> None:
        house.commands.append(call.data["hvac_mode"])
        house.set(PUMP, call.data["hvac_mode"])
        await asyncio.sleep(0)
        if len(house.commands) == 1:
            # Its user turns it back on while the first command is still under way.
            house.set(PUMP, "heat")
            await asyncio.sleep(0)

    hass.services.async_register("climate", "set_hvac_mode", slow)
    house.set(POWER, "unavailable")
    house.set(DOOR, "on")
    await house.add(**MEASURED)
    await house.until("00:03")
    assert (house.state(), house.reason, house.commands) == ("off", "forced_off", ["off", "off"])
