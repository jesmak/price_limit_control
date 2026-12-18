"""Adding and changing devices."""

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import HEATER, PUMP, House


async def test_devices_are_added_and_changed_without_sharing_an_entity(hass: HomeAssistant, house: House) -> None:
    entry = await house.add()
    subentry_id = next(iter(entry.subentries))
    flows = hass.config_entries.subentries
    flow = await flows.async_init((entry.entry_id, "device"), context={"source": "user"})
    device = {"name": "Heater", "entity": PUMP, "blocker_delay": 60}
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
    # The blocking sensors were left out, so they are gone.
    assert dict(entry.subentries[subentry_id].data) == {"entity": PUMP, "limit": 15, "blocker_delay": 60}
