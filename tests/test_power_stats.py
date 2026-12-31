"""Average and maximum power per session."""
import pytest

AVERAGE = "sensor.tap_electric_average_power_draw_this_session"
MAXIMUM = "sensor.tap_electric_max_power_draw_this_session"
RECENT = "sensor.tap_electric_recent_sessions"

# A real session: (minutes after plugging in, reported kW). 18.7 kWh in total.
READINGS = [
    (0, 0), (10, 6.443), (16, 6.862), (24, 5.904), (33, 3.39), (41, 3.384),
    (49, 3.39), (57, 3.405), (66, 3.412), (74, 3.427), (82, 3.42), (91, 3.434),
    (107, 3.916), (116, 7.005), (124, 7.013), (132, 7.034), (141, 7.02),
    (149, 6.984), (157, 6.955), (166, 6.983), (174, 6.969), (182, 6.984),
    (199, 6.78), (207, 3.052), (216, 1.101), (224, 0.05), (234, 0),
]  # fmt: skip
ENERGY_KWH = 18.7
DRAWING_HOURS = (224 - 10) / 60


def power_at(minute):
    return [kw for start, kw in READINGS if start <= minute][-1]


async def test_replay_real_session(tap):
    tap.insights = {
        "summaries": {
            "EUR": [
                {
                    "sessions": [
                        {"id": "new", "start_date_time": "2026-01-15T09:01:00Z"},
                        {"id": "old", "start_date_time": "2026-01-01T09:00:00Z"},
                    ]
                }
            ]
        }
    }
    await tap.setup()
    assert float(tap.state(AVERAGE).state) == 0
    assert float(tap.state(MAXIMUM).state) == 0

    for minute in range(270):
        before = float(tap.state(AVERAGE).state)
        reload = minute == 107
        await tap.poll(1, "new", power_at(minute), restart=reload)
        if reload:
            assert float(tap.state(AVERAGE).state) == pytest.approx(before, abs=0.05)

    assert float(tap.state(MAXIMUM).state) == 7.03
    # Time spent plugged in without drawing power must not lower the average.
    average = float(tap.state(AVERAGE).state)
    assert average == pytest.approx(ENERGY_KWH / DRAWING_HOURS, abs=0.25)

    # After unplugging the sensors reset, but the session keeps its values.
    await tap.poll(1)
    await tap.coordinator("insights").async_refresh()
    await tap.hass.async_block_till_done()
    assert float(tap.state(AVERAGE).state) == 0
    assert float(tap.state(MAXIMUM).state) == 0
    new, old = tap.state(RECENT).attributes["sessions"]
    assert (new["id"], new["avg_kw"], new["max_kw"]) == ("new", average, 7.03)
    assert (old["id"], old["avg_kw"], old["max_kw"]) == ("old", None, None)


async def test_long_gap_is_not_averaged(tap):
    await tap.setup()
    await tap.poll(1, "a", 10)
    await tap.poll(1, "a", 10)
    await tap.poll(24 * 60, "a", 2)  # Home Assistant was off for a day
    await tap.poll(1, "a", 2)
    assert float(tap.state(AVERAGE).state) == 6
    assert float(tap.state(MAXIMUM).state) == 10


async def test_missing_power_reading(tap):
    await tap.setup()
    await tap.poll(1, "a", None)
    assert float(tap.state(AVERAGE).state) == 0
    assert float(tap.state(MAXIMUM).state) == 0
