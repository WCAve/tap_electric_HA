"""Average and maximum power per charging session, built up from the live polls.

The Tap API only reports the current power, so these are tracked here. The
average is time-weighted over the time power was actually flowing: hours spent
plugged in with a full battery don't drag it down.
"""
from __future__ import annotations

from typing import Any

KEEP_SESSIONS = 30  # the recent-sessions list only needs the newest 10
SAVE_EVERY = 300  # seconds between saves while the power stays constant


class SessionPowerTracker:
    """Tracks power per session id. Times are unix timestamps, power is in kW."""

    def __init__(self, min_power: float, max_gap: float, restored: Any = None) -> None:
        self._min_power = min_power
        # Longer gaps between polls (e.g. Home Assistant was off) are not counted,
        # as there is no telling what the power did in the meantime.
        self._max_gap = max_gap
        self._sessions: dict[str, dict[str, float]] = dict(restored or {})
        self._saved_at = 0.0

    def update(self, sessions: list[dict], now: float) -> bool:
        """Process one poll; return True if the data should be saved."""
        changed = drawing = False
        for session in sessions:
            sid = session.get("id")
            if not sid:
                continue
            power = session.get("speed_kw") or 0.0
            stats = self._sessions.get(sid)
            if stats is None:
                stats = {"max": 0.0, "kwh": 0.0, "hours": 0.0, "power": 0.0, "at": now}
                self._sessions[sid] = stats
                changed = True

            # The previous reading applied until now.
            elapsed = now - stats["at"]
            if stats["power"] >= self._min_power and 0 < elapsed <= self._max_gap:
                stats["kwh"] += stats["power"] * elapsed / 3600
                stats["hours"] += elapsed / 3600

            changed = changed or power != stats["power"]
            drawing = drawing or power >= self._min_power
            stats["max"] = max(stats["max"], power)
            stats["power"] = power
            stats["at"] = now

        if not changed and not (drawing and now - self._saved_at >= SAVE_EVERY):
            return False
        newest = sorted(self._sessions.items(), key=lambda i: i[1]["at"], reverse=True)
        self._sessions = dict(newest[:KEEP_SESSIONS])
        self._saved_at = now
        return True

    def as_dict(self) -> dict[str, dict[str, float]]:
        return self._sessions

    def average(self, session_id: str | None) -> float | None:
        """Average kW while drawing power; None for a session never tracked."""
        stats = self._sessions.get(session_id or "")
        if stats is None:
            return None
        if stats["hours"]:
            return round(stats["kwh"] / stats["hours"], 2)
        # First reading: no time has passed yet to average over.
        return round(stats["power"], 2) if stats["power"] >= self._min_power else 0.0

    def maximum(self, session_id: str | None) -> float | None:
        """Highest kW seen; None for a session never tracked."""
        stats = self._sessions.get(session_id or "")
        return None if stats is None else round(stats["max"], 2)
