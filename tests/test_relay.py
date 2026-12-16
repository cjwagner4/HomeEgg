"""Desktop tests for the relay's SimpliSafe -> puck mapping."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "relay"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "firmware" / "lib"))

from homeegg_relay import Config, StateTracker  # noqa: E402
from homeegg import logic  # noqa: E402

T = 1_780_000_000.0


def view(payload):
    """What the puck would show for this relay payload."""
    s = logic.AlarmState.from_dict(dict(payload, valid=True))
    return logic.view_for(s, True, payload["ts"], 180)


def test_basic_states():
    t = StateTracker()
    assert t.payload("OFF", T) | {"ts": 0} == {"mode": "off", "armed": False, "pending": False, "entry": False,
                                              "alarm": False, "countdown_s": 0, "ts": 0, "source": "off"}
    assert view(t.payload("AWAY", T)) == "away"
    assert view(t.payload("HOME", T)) == "home"
    assert view(t.payload("OFF", T)) == "off"
    assert view(t.payload("ALARM", T)) == "alarm"
    assert view(t.payload("ENTRY_DELAY", T)) == "entry"
    assert view(t.payload("UNKNOWN", T)) == "unknown"
    assert view(t.payload("ERROR", T)) == "unknown"


def test_exit_delay_countdown_runs_down():
    t = StateTracker(exit_delay_away=45)
    p0 = t.payload("AWAY_COUNT", T)
    assert p0["pending"] and p0["mode"] == "away" and p0["countdown_s"] == 45
    p1 = t.payload("AWAY_COUNT", T + 20)
    assert p1["countdown_s"] == 25
    p2 = t.payload("AWAY", T + 46)
    assert not p2["pending"] and p2["countdown_s"] == 0 and view(p2) == "away"


def test_countdown_restarts_on_new_exit_delay():
    t = StateTracker(exit_delay_away=60)
    t.payload("AWAY_COUNT", T)
    t.payload("OFF", T + 10)
    assert t.payload("AWAY_COUNT", T + 20)["countdown_s"] == 60


def test_hint_fills_in_generic_states():
    t = StateTracker(exit_delay_away=60, exit_delay_home=30)
    t.hint_from_event("home_exit_delay")
    p = t.payload("EXIT_DELAY", T)
    assert p["mode"] == "home" and p["countdown_s"] == 30
    t.payload("AWAY", T + 1)                 # an armed state updates the hint
    assert t.payload("ALARM", T + 2)["mode"] == "away"


def test_config_from_env():
    c = Config.from_env({"MQTT_HOST": "broker", "MQTT_PORT": "1884", "SIMPLISAFE_SYSTEM_ID": "42",
                         "HOMEEGG_TOPIC_STATE": "x/state", "POLL_SECONDS": "30"})
    assert (c.mqtt_host, c.mqtt_port, c.system_id, c.topic_state, c.poll_seconds) == \
        ("broker", 1884, 42, "x/state", 30)
