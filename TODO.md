# To do

- [ ] Add the Home Assistant tests to the repo and run all tests on every push.
      They need `pytest-homeassistant-custom-component` and should cover:
  - replaying a real charging session: average / max power, including a reload
    mid-session and the recent sessions list
  - the charging state surviving a restart at each stage, and starting over for a
    new session
  - the first notification waiting until Home Assistant has started

  `tests/test_api.py` (token refresh) is already there, but doesn't run on push yet.
