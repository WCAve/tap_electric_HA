"""The first notification waits until Home Assistant has started."""
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState
from pytest_homeassistant_custom_component.common import async_mock_service


async def setup_charging(tap):
    tap.hass.config_entries.async_update_entry(
        tap.entry, options={"notify_enabled": True, "notify_targets": ["phone"]}
    )
    tap.sessions = [{"id": "a", "speed_kw": 7, "energy_kwh": 1}]
    await tap.setup()


async def finish_startup(hass):
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()


async def test_waits_for_startup(tap, hass, caplog):
    hass.set_state(CoreState.starting)
    await setup_charging(tap)
    assert "notify to phone failed" not in caplog.text

    # The companion app registers its action late during startup.
    calls = async_mock_service(hass, "notify", "phone")
    assert not calls
    await finish_startup(hass)
    assert len(calls) == 1
    assert "Charging" in calls[0].data["title"]


async def test_sent_right_away_when_running(tap, hass):
    calls = async_mock_service(hass, "notify", "phone")
    await setup_charging(tap)
    assert len(calls) == 1


async def test_unloaded_before_startup_finishes(tap, hass):
    calls = async_mock_service(hass, "notify", "phone")
    hass.set_state(CoreState.starting)
    await setup_charging(tap)
    assert await hass.config_entries.async_unload(tap.entry.entry_id)
    await finish_startup(hass)
    assert not calls
