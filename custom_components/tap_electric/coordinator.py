"""Coordinators for Tap Electric."""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import TapApiError, TapAuthError
from .const import DOMAIN, LOCATION_SCAN_INTERVAL
from .locations import places_in_sessions
from .power_stats import SessionPowerTracker

_LOGGER = logging.getLogger(__name__)


# Preconditioning state machine states
PC_DISCONNECTED = "disconnected"   # nothing plugged in
PC_AWAITING = "awaiting"           # plugged in, no charge drawn yet (delayed charge)
PC_CHARGING = "charging"           # the main charge is drawing power
PC_SETTLED = "settled"             # charge done (>= settle minutes with no power)
PC_PRECONDITIONING = "preconditioning"  # power after the charge settled = heat/cool


def _parse_dt(value):
    if not value:
        return None
    try:
        return dt_util.parse_datetime(value)
    except (ValueError, TypeError):
        return None


class TapCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls /4.0/home, fast while power is flowing and slowly while idle.

    Also classifies post-charge power draws as cabin preconditioning: once a
    charge has run and then sat with no power for `settle_seconds`, any further
    draw within the same plugged-in session is treated as heating/cooling.
    """

    def __init__(
        self, hass, client, active_interval: int, idle_interval: int,
        settle_seconds: int, min_power: float, store, restored,
        power_stats: SessionPowerTracker, power_store,
        places: dict[str, dict], places_store,
    ) -> None:
        super().__init__(
            hass, _LOGGER, name=DOMAIN,
            update_interval=timedelta(seconds=idle_interval),
        )
        self.client = client
        self._active_interval = active_interval
        self._idle_interval = idle_interval
        self._settle_seconds = settle_seconds
        self._min_power = min_power
        self._store = store
        self.power_stats = power_stats
        self._power_store = power_store
        self.places = places  # every location charged at so far, by id
        self._places_store = places_store
        self._pc_state = PC_DISCONNECTED
        self._pc_zero_since = None
        self._pc_session = None  # session id the state belongs to
        self._pc_last = None
        self._pc_events: list = []
        if restored:
            self._pc_last = _parse_dt(restored.get("last"))
            self._pc_events = [
                d for d in (_parse_dt(x) for x in restored.get("events", [])) if d
            ]
            # Continue where we left off if the car is still in the same session;
            # _run_precond starts over if it isn't.
            self._pc_state = restored.get("state", PC_DISCONNECTED)
            self._pc_zero_since = _parse_dt(restored.get("zero_since"))
            self._pc_session = restored.get("session")

    def _run_precond(self, sessions, now) -> bool:
        """Advance the state machine; return True if there is something to save."""
        before = (self._pc_state, self._pc_zero_since, self._pc_session)
        self._advance_precond(sessions, now)
        return before != (self._pc_state, self._pc_zero_since, self._pc_session)

    def _advance_precond(self, sessions, now) -> None:
        connected = len(sessions) > 0
        power = max((s.get("speed_kw") or 0) for s in sessions) if sessions else 0.0
        drawing = power >= self._min_power

        if not connected:
            self._pc_state = PC_DISCONNECTED
            self._pc_zero_since = None
            self._pc_session = None
            return
        if self._pc_session not in [s.get("id") for s in sessions]:
            self._pc_session = sessions[0].get("id")
            self._pc_state = PC_DISCONNECTED  # another session: start over
        if self._pc_state == PC_DISCONNECTED:
            self._pc_state = PC_AWAITING
            self._pc_zero_since = None

        if self._pc_state == PC_AWAITING:
            if drawing:
                self._pc_state = PC_CHARGING
                self._pc_zero_since = None
        elif self._pc_state == PC_CHARGING:
            if drawing:
                self._pc_zero_since = None
            elif self._pc_zero_since is None:
                self._pc_zero_since = now
            elif (now - self._pc_zero_since).total_seconds() >= self._settle_seconds:
                self._pc_state = PC_SETTLED
        elif self._pc_state == PC_SETTLED:
            if drawing:
                self._pc_state = PC_PRECONDITIONING
                self._pc_last = now
                self._pc_events.append(now)
        elif self._pc_state == PC_PRECONDITIONING:
            if not drawing:
                self._pc_state = PC_SETTLED

    def _precond_summary(self) -> dict[str, Any]:
        now = dt_util.utcnow()
        self._pc_events = [e for e in self._pc_events if (now - e).days < 7]
        today = dt_util.as_local(now).date()
        return {
            "state": self._pc_state,
            "active": self._pc_state == PC_PRECONDITIONING,
            "last": self._pc_last,
            "today": sum(1 for e in self._pc_events if dt_util.as_local(e).date() == today),
            "week": len(self._pc_events),
        }

    async def _save_precond(self) -> None:
        if self._store is None:
            return
        await self._store.async_save({
            "last": self._pc_last.isoformat() if self._pc_last else None,
            "events": [e.isoformat() for e in self._pc_events],
            "state": self._pc_state,
            "zero_since": self._pc_zero_since.isoformat() if self._pc_zero_since else None,
            "session": self._pc_session,
        })

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            home = await self.client.async_get_home()
        except TapAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except TapApiError as err:
            raise UpdateFailed(str(err)) from err
        sessions = home.get("active_sessions") or []
        now = dt_util.utcnow()

        if self._run_precond(sessions, now):
            await self._save_precond()
        if self.power_stats.update(sessions, now.timestamp()):
            await self._power_store.async_save(self.power_stats.as_dict())
        places = {**self.places, **places_in_sessions(sessions)}
        if places != self.places:
            self.places = places
            await self._places_store.async_save(places)

        power = max((s.get("speed_kw") or 0) for s in sessions) if sessions else 0.0
        drawing = power >= self._min_power
        # Poll quickly only while power is actually flowing; back off while idle
        # (even if still plugged in, since is_active stays true the whole time).
        self.update_interval = timedelta(
            seconds=self._active_interval if drawing else self._idle_interval
        )
        return {
            "active_sessions": sessions,
            "home": home,
            "precond": self._precond_summary(),
        }


def _ym(iso: str | None):
    dt = dt_util.parse_datetime(iso) if iso else None
    return (dt.year, dt.month) if dt else None


def _blank() -> dict[str, float]:
    return {"sessions": 0, "energy": 0.0, "cost": 0.0, "avg": 0.0}


def summarize_insights(data: Any) -> dict[str, dict]:
    """Reduce /insights to this-month / last-month / lifetime aggregates.

    Only totals are kept here; recent_sessions() returns the individual sessions,
    including charger addresses.
    """
    result = {"this_month": _blank(), "last_month": _blank(), "lifetime": _blank()}
    if not isinstance(data, dict):
        return result
    summaries = data.get("summaries") or {}
    months = summaries.get("EUR")
    if months is None:
        months = next((v for v in summaries.values() if isinstance(v, list)), [])

    now = dt_util.utcnow()
    cur = (now.year, now.month)
    prev = (now.year - 1, 12) if now.month == 1 else (now.year, now.month - 1)

    life_sessions = 0
    life_kwh = 0.0
    life_cost_ct = 0
    for m in months or []:
        if not isinstance(m, dict):
            continue
        sessions = m.get("total_sessions") or 0
        kwh = m.get("total_kwh") or 0.0
        cost_ct = m.get("total_cost_ct") or 0
        life_sessions += sessions
        life_kwh += kwh
        life_cost_ct += cost_ct
        ym = _ym(m.get("interval_start"))
        bucket = "this_month" if ym == cur else "last_month" if ym == prev else None
        if bucket:
            avg = m.get("cost_per_kwh")
            if avg is None:
                avg = (cost_ct / 100 / kwh) if kwh else 0.0
            result[bucket] = {
                "sessions": sessions,
                "energy": round(kwh, 3),
                "cost": round(cost_ct / 100, 2),
                "avg": round(avg, 4),
            }
    result["lifetime"] = {
        "sessions": life_sessions,
        "energy": round(life_kwh, 3),
        "cost": round(life_cost_ct / 100, 2),
        "avg": round(life_cost_ct / 100 / life_kwh, 4) if life_kwh else 0.0,
    }
    return result


def recent_sessions(data: Any, limit: int = 10) -> list[dict]:
    """Flatten the per-session history from /insights, newest first.

    The insights payload nests a `sessions` list inside each month summary.
    We pull them all out, sort by start time (newest first), de-duplicate by
    session id, and keep the most recent `limit`. Each entry is a compact,
    display-ready dict for a Lovelace card.
    """
    if not isinstance(data, dict):
        return []
    summaries = data.get("summaries") or {}
    months = summaries.get("EUR")
    if months is None:
        months = next((v for v in summaries.values() if isinstance(v, list)), [])

    seen: set[str] = set()
    out: list[dict] = []
    for m in months or []:
        if not isinstance(m, dict):
            continue
        for s in m.get("sessions") or []:
            if not isinstance(s, dict):
                continue
            sid = s.get("id") or ""
            if sid and sid in seen:
                continue
            if sid:
                seen.add(sid)
            final_ct = s.get("final_cost_incl_vat_ct")
            cost_ct = final_ct if final_ct is not None else s.get("current_cost_incl_vat_ct")
            cost = round((cost_ct or 0) / 100, 2)
            kwh = round(s.get("kwh") or 0.0, 2)
            # Per-session cost_per_kwh from the API is scaled oddly (EUR/kWh x1e4),
            # so derive it from cost/kWh instead - same EUR scale as `cost`.
            price = round(cost / kwh, 3) if kwh else 0.0
            out.append(
                {
                    "id": sid,
                    "start": s.get("start_date_time"),
                    "end": s.get("end_date_time"),
                    "ongoing": s.get("end_date_time") is None,
                    "operator": s.get("operator"),
                    "city": s.get("city"),
                    "address": s.get("address"),
                    "kwh": kwh,
                    "cost": cost,
                    "cost_per_kwh": price,
                }
            )
    out.sort(key=lambda e: e.get("start") or "", reverse=True)
    return out[:limit]


class TapInsightsCoordinator(DataUpdateCoordinator[dict[str, dict]]):
    """Polls /1.0/insights hourly; exposes month + lifetime aggregates."""

    def __init__(self, hass, client) -> None:
        super().__init__(
            hass, _LOGGER, name=f"{DOMAIN}_insights",
            update_interval=timedelta(hours=1),
        )
        self.client = client

    async def _async_update_data(self) -> dict[str, dict]:
        try:
            raw = await self.client.async_get_insights()
        except TapAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except TapApiError as err:
            raise UpdateFailed(str(err)) from err
        result = summarize_insights(raw)
        result["recent_sessions"] = recent_sessions(raw, limit=10)
        return result


class TapLocationCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls one followed location for the status of its sockets."""

    def __init__(self, hass, client, location_id: str) -> None:
        super().__init__(
            hass, _LOGGER, name=f"{DOMAIN}_location_{location_id}",
            update_interval=timedelta(seconds=LOCATION_SCAN_INTERVAL),
        )
        self.client = client
        self.location_id = location_id

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            location = await self.client.async_get_location(self.location_id)
        except TapAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except TapApiError as err:
            raise UpdateFailed(str(err)) from err
        if not isinstance(location, dict):
            raise UpdateFailed("unexpected location payload")
        return location
