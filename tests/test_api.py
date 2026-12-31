"""Token refresh errors: only a rejected token may trigger a re-login prompt.

Run on its own, this file needs only aiohttp:  python tests/test_api.py
"""
import importlib
import sys
import types
import unittest
from pathlib import Path

# Import api.py without the integration's __init__, which needs Home Assistant.
_package = types.ModuleType("tap_electric")
_package.__path__ = [
    str(Path(__file__).parents[1] / "custom_components" / "tap_electric")
]
sys.modules["tap_electric"] = _package
api = importlib.import_module("tap_electric.api")


class FakeResponse:
    def __init__(self, status, body):
        self.status = status
        self._body = body

    async def text(self):
        return self._body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakeSession:
    """Google answers with token_status; the Tap API always works."""

    def __init__(self, token_status):
        self.token_status = token_status

    def post(self, url, **kwargs):
        return FakeResponse(self.token_status, '{"id_token": "id"}')

    def get(self, url, **kwargs):
        return FakeResponse(200, '{"active_sessions": []}')


class TokenRefreshTest(unittest.IsolatedAsyncioTestCase):
    async def test_outage_is_temporary_and_recovers(self):
        for status in (429, 500, 503):
            with self.subTest(status=status):
                session = FakeSession(status)
                client = api.TapElectricClient(session, refresh_token="token")
                with self.assertRaises(api.TapApiError):
                    await client.async_get_home()
                session.token_status = 200
                self.assertEqual(
                    await client.async_get_home(), {"active_sessions": []}
                )

    async def test_rejected_token_asks_for_login(self):
        client = api.TapElectricClient(FakeSession(400), refresh_token="token")
        with self.assertRaises(api.TapAuthError):
            await client.async_get_home()


if __name__ == "__main__":
    unittest.main()
