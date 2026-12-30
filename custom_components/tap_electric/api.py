"""Async client for the Tap Electric private app API.

Auth: the user pastes a Firebase refresh token at setup. It is exchanged for
short-lived idTokens via securetoken; if it is ever rejected, TapAuthError makes
Home Assistant ask for a new one.
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any
from urllib.parse import quote

import aiohttp

from .const import (
    API_BASE,
    APP_VERSION,
    FIREBASE_API_KEY,
    GATEWAY_KEY,
    TENANT_ID,
    TOKEN_URL,
    USER_AGENT,
)

_LOGGER = logging.getLogger(__name__)


class TapAuthError(Exception):
    """Token rejected."""


class TapApiError(Exception):
    """Any non-auth API/connection failure."""


def _find_profile_id(obj: Any) -> str | None:
    if isinstance(obj, str):
        return obj if obj.startswith("usr_") else None
    if isinstance(obj, dict):
        for value in obj.values():
            found = _find_profile_id(value)
            if found:
                return found
    if isinstance(obj, list):
        for item in obj:
            found = _find_profile_id(item)
            if found:
                return found
    return None


class TapElectricClient:
    """Handles token refresh and authenticated GETs."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        *,
        refresh_token: str | None = None,
    ) -> None:
        self._session = session
        self._refresh_token = refresh_token
        self._id_token: str | None = None
        self._expires_at: float = 0.0
        self.profile_id: str | None = None
        self.account_label: str | None = None

    @property
    def refresh_token(self) -> str | None:
        return self._refresh_token

    async def _refresh_via_token(self) -> None:
        if not self._refresh_token:
            raise TapAuthError("no refresh token")
        try:
            async with self._session.post(
                TOKEN_URL,
                params={"key": FIREBASE_API_KEY},
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": self._refresh_token,
                },
            ) as resp:
                body = await resp.text()
                status = resp.status
        except aiohttp.ClientError as err:
            raise TapApiError(f"token refresh connection error: {err}") from err

        if status == 429 or status >= 500:
            # Google is busy or down; this says nothing about our token.
            raise TapApiError(f"token refresh unavailable ({status}): {body[:200]}")
        if status != 200:
            raise TapAuthError(f"token refresh failed ({status}): {body[:200]}")

        data = json.loads(body)
        self._id_token = data["id_token"]
        self._expires_at = time.time() + int(data.get("expires_in", 3600)) - 60
        if data.get("refresh_token"):
            self._refresh_token = data["refresh_token"]

    async def _ensure_token(self) -> None:
        if self._id_token and time.time() < self._expires_at:
            return
        await self._refresh_via_token()

    def _headers(self) -> dict[str, str]:
        headers = {
            "authorization": f"Bearer {self._id_token}",
            "x-api-key": GATEWAY_KEY,
            "x-app-version": APP_VERSION,
            "x-tenant-id": TENANT_ID,
            "user-agent": USER_AGENT,
            "accept-encoding": "gzip",
        }
        if self.profile_id:
            headers["x-profile-id"] = self.profile_id
        return headers

    async def _get(self, path: str) -> Any:
        await self._ensure_token()
        url = f"{API_BASE}{path}"
        try:
            async with self._session.get(url, headers=self._headers()) as resp:
                body = await resp.text()
                status = resp.status
            if status == 401:
                self._id_token = None
                await self._ensure_token()
                async with self._session.get(url, headers=self._headers()) as resp:
                    body = await resp.text()
                    status = resp.status
        except aiohttp.ClientError as err:
            raise TapApiError(f"GET {path} connection error: {err}") from err

        if status == 401:
            raise TapAuthError(f"GET {path} unauthorized: {body[:200]}")
        if status != 200:
            raise TapApiError(f"GET {path} -> {status}: {body[:200]}")
        return json.loads(body)

    async def async_fetch_account(self) -> None:
        try:
            data = await self._get("/3.0/user")
        except (TapApiError, TapAuthError):
            return
        pid = _find_profile_id(data)
        if pid:
            self.profile_id = pid
        if isinstance(data, dict):
            self.account_label = (
                data.get("email")
                or data.get("name")
                or data.get("first_name")
                or self.account_label
            )

    async def async_get_home(self) -> dict[str, Any]:
        data = await self._get("/4.0/home")
        if not isinstance(data, dict):
            raise TapApiError("unexpected home payload")
        return data

    async def async_get_insights(self) -> Any:
        return await self._get("/1.0/insights")

    async def async_get_location(self, location_id: str) -> Any:
        """One charging location with its chargers and outlets, as Tap returns it."""
        return await self._get(f"/1.0/locations/{quote(location_id, safe='')}")

    async def async_validate(self) -> None:
        await self._ensure_token()
        await self.async_fetch_account()
        await self.async_get_home()
