"""Followed charging locations: how many sockets are free.

Tap reports the status of chargers that are missing from its public map too, but
only by location id. Those ids are remembered from the sessions charged there.
"""
from __future__ import annotations

from typing import Any

FREE = "free"
OCCUPIED = "occupied"
OUT_OF_SERVICE = "out_of_service"
UNKNOWN = "unknown"

# Whether there is a spot. Not "yes"/"no": YAML turns an unquoted yes or no into a boolean.
SPOT_AVAILABLE = "available"
SPOT_PROBABLY = "probably"
SPOT_FULL = "full"
SPOT_STATES = [SPOT_AVAILABLE, SPOT_PROBABLY, SPOT_FULL]


def _text(value: Any) -> str:
    """Tap pads some addresses with double spaces."""
    return " ".join(str(value or "").split())


def place_label(location_id: str, place: dict[str, Any] | None) -> str:
    """How a location is shown when choosing which ones to follow."""
    place = place or {}
    label = ", ".join(p for p in (_text(place.get("address")), _text(place.get("city"))) if p)
    return label or location_id


def places_in_sessions(sessions: list[dict]) -> dict[str, dict[str, str]]:
    """The locations of these sessions, by location id."""
    places = {}
    for session in sessions:
        details = session.get("location_details") or {}
        if location_id := details.get("location_id"):
            places[location_id] = {
                "address": _text(details.get("address")),
                "city": _text(details.get("city")),
            }
    return places


def _outlet_state(outlet: dict) -> str:
    info = outlet.get("status_info") or {}
    connector = str(info.get("connector_status") or "").upper()
    if connector.startswith("OCCUPIED"):
        return OCCUPIED
    if {connector, str(info.get("operation_status") or "").upper()} & {
        "INOPERATIVE", "FAULTED",
    }:
        return OUT_OF_SERVICE
    if connector == "AVAILABLE":
        return FREE
    return UNKNOWN


def count_sockets(location: dict) -> dict[str, int]:
    """Number of sockets per state, over all chargers at the location."""
    counts = {FREE: 0, OCCUPIED: 0, OUT_OF_SERVICE: 0, UNKNOWN: 0}
    for charger in location.get("chargers") or []:
        for outlet in charger.get("outlets") or []:
            counts[_outlet_state(outlet)] += 1
    return counts


def free_sockets(counts: dict[str, int], count_out_of_service: bool = False) -> int | None:
    """Free sockets, or None if no socket has a usable status.

    Some chargers report idle sockets as out of service. That can't be told from
    a real defect, so counting those as free is a choice per location.
    """
    free, usable = counts[FREE], counts[FREE] + counts[OCCUPIED]
    if count_out_of_service:
        free += counts[OUT_OF_SERVICE]
        usable += counts[OUT_OF_SERVICE]
    return free if usable else None


def spot_available(counts: dict[str, int]) -> str | None:
    """Whether there is a spot, or None if that can't be told.

    Out of service is "probably", as some chargers report idle sockets that way.
    """
    if counts[FREE]:
        return SPOT_AVAILABLE
    if counts[OUT_OF_SERVICE]:
        return SPOT_PROBABLY
    if counts[OCCUPIED] and not counts[UNKNOWN]:
        return SPOT_FULL
    return None


def free_at_most(counts: dict[str, int]) -> int:
    """Free sockets if every one without a usable status turns out to be free."""
    return sum(counts.values()) - counts[OCCUPIED]
