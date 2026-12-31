"""The sensors of a followed location, through the real integration."""
from unittest.mock import patch

from homeassistant.helpers import device_registry as dr, entity_registry as er

GET_LOCATION = "custom_components.tap_electric.api.TapElectricClient.async_get_location"
SPOT = "sensor.plein_1_utrecht"
FREE = "sensor.plein_1_utrecht_free_sockets"


async def test_location_sensors(tap):
    status = ["AVAILABLE"]

    async def location(_client, _location_id):
        outlets = [{"status_info": {"connector_status": s}} for s in status]
        return {"address": "Plein 1", "city": "Utrecht", "chargers": [{"outlets": outlets}]}

    tap.hass.config_entries.async_update_entry(
        tap.entry,
        options={"locations": ["NLLMS-1"], "count_out_of_service": ["NLLMS-1"]},
    )
    with patch(GET_LOCATION, location):
        await tap.setup()
        for status[:], spot, free in (
            (["AVAILABLE", "OCCUPIED", "INOPERATIVE"], "available", "2"),
            (["OCCUPIED", "INOPERATIVE"], "probably", "1"),
            (["OCCUPIED", "OCCUPIED"], "full", "0"),
            (["UNKNOWN"], "unknown", "unknown"),
        ):
            await tap.coordinator("locations")[0].async_refresh()
            await tap.hass.async_block_till_done()
            assert (tap.state(SPOT).state, tap.state(FREE).state) == (spot, free)

    # The main sensor goes by the name of the location, also after renaming that.
    assert tap.state(SPOT).name == "Plein 1, Utrecht"
    device_id = er.async_get(tap.hass).async_get(SPOT).device_id
    dr.async_get(tap.hass).async_update_device(device_id, name_by_user="Werk")
    await tap.hass.async_block_till_done()
    assert tap.state(SPOT).name == "Werk"
