"""Adding and changing devices, and changing the price."""

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

from custom_components.price_limit_control.const import DOMAIN

from .conftest import HEATER, MEASURED, PUMP, House


async def test_devices_are_added_and_changed_without_sharing_an_entity(hass: HomeAssistant, house: House) -> None:
    entry = await house.add()
    subentry_id = next(iter(entry.subentries))
    flows = hass.config_entries.subentries
    flow = await flows.async_init((entry.entry_id, "device"), context={"source": "user"})
    device = {"name": "Heater", "entity": PUMP, "force_delay": 60}
    result = await flows.async_configure(flow["flow_id"], device)
    assert result["errors"] == {"entity": "already_configured"}
    result = await flows.async_configure(flow["flow_id"], {**device, "entity": HEATER})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await house.settle()
    assert hass.states.get("sensor.heater_state_of_control").state == "allowed"

    flow = await flows.async_init((entry.entry_id, "device"), context={"source": "reconfigure", "subentry_id": subentry_id})
    result = await flows.async_configure(flow["flow_id"], {**device, "name": "Pump", "limit": 15})
    assert result["reason"] == "reconfigure_successful"
    await house.settle()
    # The forcing sensors were left out, so they are gone.
    assert dict(entry.subentries[subentry_id].data) == {"entity": PUMP, "limit": 15, "force_delay": 60}


async def test_a_power_sensor_needs_its_limits_in_their_order(hass: HomeAssistant, house: House) -> None:
    entry = await house.add()
    flows = hass.config_entries.subentries
    flow = await flows.async_init((entry.entry_id, "device"), context={"source": "user"})
    device = {"name": "Heater", "entity": HEATER, "force_delay": 60, **MEASURED}
    without_upper = {key: value for key, value in device.items() if key != "on_above"}
    for wrong in (without_upper, {**device, "on_above": 5}):
        result = await flows.async_configure(flow["flow_id"], wrong)
        assert result["errors"] == {"off_below": "power_limits"}
    result = await flows.async_configure(flow["flow_id"], device)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await house.settle()


async def test_a_changed_price_renames_the_entry_and_is_not_shared(hass: HomeAssistant, house: House) -> None:
    entry = await house.add()
    MockConfigEntry(domain=DOMAIN, options={"price_entity": "sensor.taken", "limit": 10, "period": 60}).add_to_hass(hass)
    house.set("sensor.other", "5", friendly_name="Other price")
    flows = hass.config_entries.options
    flow = await flows.async_init(entry.entry_id)
    options = {"price_entity": "sensor.taken", "limit": 12, "period": 60}
    result = await flows.async_configure(flow["flow_id"], options)
    assert result["errors"] == {"price_entity": "already_configured"}
    result = await flows.async_configure(flow["flow_id"], {**options, "price_entity": "sensor.other"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await house.settle()
    assert (entry.title, entry.options["price_entity"], entry.options["limit"]) == ("Other price", "sensor.other", 12)

    # A name its user has given stays when the price isn't changed.
    hass.config_entries.async_update_entry(entry, title="Own name")
    await house.settle()
    flow = await flows.async_init(entry.entry_id)
    await flows.async_configure(flow["flow_id"], {**options, "price_entity": "sensor.other", "limit": 14})
    await house.settle()
    assert (entry.title, entry.options["limit"]) == ("Own name", 14)
