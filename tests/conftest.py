"""Shared fixtures: a fake Tap account behind the real integration."""
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import custom_components
import pytest
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    mock_component,
)

# The test package ships its own `custom_components`, which hides ours.
custom_components.__path__ = [
    str(Path(__file__).parents[1] / "custom_components"),
    *custom_components.__path__,
]

INTEGRATION = "custom_components.tap_electric"
CLIENT = f"{INTEGRATION}.api.TapElectricClient"


@pytest.fixture(autouse=True, scope="session")
def mock_bluetooth_adapters():
    """Replace the test package's Bluetooth fixture; it needs matching libraries."""


class FakeTap:
    """Sets what the Tap API returns and moves the clock between polls."""

    def __init__(self, hass, freezer) -> None:
        self.hass = hass
        self.freezer = freezer
        self.now = datetime(2026, 1, 15, 9, 0, tzinfo=dt_util.UTC)
        self.sessions: list[dict] = []
        self.insights: dict = {}
        self.entry = MockConfigEntry(
            domain="tap_electric", data={"refresh_token": "token"}
        )
        self.entry.add_to_hass(hass)
        freezer.move_to(self.now)

    async def setup(self) -> None:
        assert await self.hass.config_entries.async_setup(self.entry.entry_id)
        await self.hass.async_block_till_done()

    async def poll(self, minutes, session_id=None, power=0, *, restart=False) -> None:
        """Advance time, then poll. A restart reloads everything from storage."""
        self.now += timedelta(minutes=minutes)
        self.freezer.move_to(self.now)
        self.sessions = (
            [{"id": session_id, "status": "ONGOING", "speed_kw": power}]
            if session_id
            else []
        )
        if restart:
            assert await self.hass.config_entries.async_reload(self.entry.entry_id)
        else:
            await self.coordinator("live").async_refresh()
        await self.hass.async_block_till_done()

    def coordinator(self, name):
        return self.hass.data["tap_electric"][self.entry.entry_id][name]

    def state(self, entity_id):
        return self.hass.states.get(entity_id)


@pytest.fixture
async def tap(hass, freezer, hass_storage, enable_custom_integrations):
    for component in ("http", "frontend"):
        mock_component(hass, component)
    fake = FakeTap(hass, freezer)

    async def home(_client):
        return {"active_sessions": fake.sessions}

    async def insights(_client):
        return fake.insights

    async def nothing(*_args):
        return None

    with (
        patch(f"{CLIENT}.async_get_home", home),
        patch(f"{CLIENT}.async_get_insights", insights),
        patch(f"{CLIENT}.async_fetch_account", nothing),
        patch(f"{INTEGRATION}._async_register_frontend_card", nothing),
    ):
        yield fake
