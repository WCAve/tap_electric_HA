"""Counting free sockets at a followed location."""
import importlib
import sys
import types
import unittest
from pathlib import Path

# Import locations.py without the integration's __init__, which needs Home Assistant.
if "tap_electric" not in sys.modules:
    _package = types.ModuleType("tap_electric")
    _package.__path__ = [
        str(Path(__file__).parents[1] / "custom_components" / "tap_electric")
    ]
    sys.modules["tap_electric"] = _package
loc = importlib.import_module("tap_electric.locations")


def location(*connectors):
    return {"chargers": [{"outlets": [
        {"status_info": {
            "connector_status": c,
            "operation_status": "INOPERATIVE" if c == "INOPERATIVE" else "OPERATIVE",
        }} for c in connectors
    ]}]}


def free(*connectors):
    return loc.free_sockets(loc.count_sockets(location(*connectors)))


class FreeSocketsTest(unittest.TestCase):
    def test_counts(self):
        counts = loc.count_sockets(location(
            "AVAILABLE", "OCCUPIED", "OCCUPIED_CHARGING", "INOPERATIVE", "FAULTED", "UNKNOWN"
        ))
        self.assertEqual(
            counts, {"free": 1, "occupied": 2, "out_of_service": 2, "unknown": 1}
        )

    def test_out_of_service_may_be_free(self):
        self.assertEqual(free("OCCUPIED", "INOPERATIVE"), 0)
        counts = loc.count_sockets(location("OCCUPIED", "INOPERATIVE", "AVAILABLE"))
        self.assertEqual(loc.free_at_most(counts), 2)
        self.assertEqual(free("OCCUPIED", "INOPERATIVE", "AVAILABLE"), 1)

    def test_out_of_service_counted_as_free_if_chosen(self):
        counts = loc.count_sockets(location("OCCUPIED", "INOPERATIVE", "INOPERATIVE"))
        self.assertEqual(loc.free_sockets(counts, True), 2)
        idle = loc.count_sockets(location("INOPERATIVE", "INOPERATIVE"))
        self.assertEqual(loc.free_sockets(idle, True), 2)
        self.assertIsNone(loc.free_sockets(loc.count_sockets(location("UNKNOWN")), True))

    def test_missing_status_is_unknown_not_zero(self):
        self.assertIsNone(free())
        self.assertIsNone(free("UNKNOWN", None))
        self.assertIsNone(free("INOPERATIVE", "INOPERATIVE"))
        self.assertIsNone(loc.free_sockets(loc.count_sockets({})))


class SpotAvailableTest(unittest.TestCase):
    def test_states(self):
        for connectors, expected in (
            (("OCCUPIED", "INOPERATIVE", "AVAILABLE"), "available"),
            (("AVAILABLE", "UNKNOWN"), "available"),
            (("OCCUPIED", "INOPERATIVE"), "probably"),
            (("OCCUPIED", "INOPERATIVE", "UNKNOWN"), "probably"),
            (("OCCUPIED", "OCCUPIED_CHARGING"), "full"),
            (("OCCUPIED", "UNKNOWN"), None),
            (("UNKNOWN", None), None),
            ((), None),
        ):
            with self.subTest(connectors):
                counts = loc.count_sockets(location(*connectors))
                self.assertEqual(loc.spot_available(counts), expected)


class PlacesTest(unittest.TestCase):
    def test_places_and_labels(self):
        places = loc.places_in_sessions([
            {"location_details": {"location_id": "NLLMS-1", "address": "Plein  1", "city": "Utrecht"}},
            {"location_details": None},
        ])
        self.assertEqual(places, {"NLLMS-1": {"address": "Plein 1", "city": "Utrecht"}})
        self.assertEqual(loc.place_label("NLLMS-1", places["NLLMS-1"]), "Plein 1, Utrecht")
        self.assertEqual(loc.place_label("NLLMS-2", None), "NLLMS-2")


if __name__ == "__main__":
    unittest.main()
