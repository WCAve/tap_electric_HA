"""The charging state survives restarts and starts over for a new session."""
PRECONDITIONING = "binary_sensor.tap_electric_preconditioning"
TODAY = "sensor.tap_electric_preconditioning_today"


def check(tap, state, preconditioned=0):
    assert tap.state(PRECONDITIONING).attributes["state"] == state
    assert int(tap.state(TODAY).state) == preconditioned


async def test_restart_at_each_stage(tap):
    await tap.setup()
    check(tap, "disconnected")
    await tap.poll(5, restart=True)
    check(tap, "disconnected")

    await tap.poll(1, "a")
    check(tap, "awaiting")
    await tap.poll(1, "a", restart=True)
    check(tap, "awaiting")

    await tap.poll(1, "a", 7)
    check(tap, "charging")
    await tap.poll(5, "a", 7, restart=True)
    check(tap, "charging")

    # No power for 15 minutes ends the charge; a restart doesn't reset that clock.
    await tap.poll(5, "a")
    await tap.poll(5, "a", restart=True)
    check(tap, "charging")
    await tap.poll(10, "a")
    check(tap, "settled")
    await tap.poll(5, "a", restart=True)
    check(tap, "settled")

    await tap.poll(5, "a", 3)
    check(tap, "preconditioning", 1)
    await tap.poll(5, "a", 3, restart=True)
    check(tap, "preconditioning", 1)
    await tap.poll(5, "a")
    check(tap, "settled", 1)


async def finish_charge(tap):
    await tap.setup()
    await tap.poll(1, "a", 7)
    await tap.poll(5, "a")
    await tap.poll(15, "a")
    check(tap, "settled")


async def test_new_session_after_restart_starts_over(tap):
    await finish_charge(tap)
    await tap.poll(60, "b", 7, restart=True)
    check(tap, "charging")


async def test_new_session_between_polls_starts_over(tap):
    await finish_charge(tap)
    await tap.poll(5, "b", 7)
    check(tap, "charging")


async def test_unplugged_during_restart(tap):
    await finish_charge(tap)
    await tap.poll(60, restart=True)
    check(tap, "disconnected")


async def test_storage_from_before_1_0_2(tap, hass_storage):
    key = f"tap_electric_{tap.entry.entry_id}_precond"
    hass_storage[key] = {
        "version": 1,
        "key": key,
        "data": {"last": None, "events": [tap.now.isoformat()]},
    }
    await tap.setup()
    check(tap, "disconnected", 1)
