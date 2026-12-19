"""Desktop tests for the puck's pure logic (firmware/lib/homeegg/logic.py)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "firmware" / "lib"))

from homeegg import logic  # noqa: E402
from homeegg.logic import AlarmState  # noqa: E402

NOW = 1_780_000_000
STALE = 180


def fresh(**kw):
    kw.setdefault("ts", NOW - 5)
    kw.setdefault("valid", True)
    return AlarmState(**kw)


def test_views_for_each_state():
    assert logic.view_for(fresh(mode="away", armed=True), True, NOW, STALE) == "away"
    assert logic.view_for(fresh(mode="home", armed=True), True, NOW, STALE) == "home"
    assert logic.view_for(fresh(mode="off"), True, NOW, STALE) == "off"
    assert logic.view_for(fresh(mode="away", pending=True), True, NOW, STALE) == "arming"
    assert logic.view_for(fresh(mode="away", armed=True, entry=True), True, NOW, STALE) == "entry"
    assert logic.view_for(fresh(mode="away", armed=True, alarm=True), True, NOW, STALE) == "alarm"
    assert logic.view_for(fresh(mode="unknown"), True, NOW, STALE) == "unknown"


def test_never_green_when_in_doubt():
    off = fresh(mode="off")
    assert logic.view_for(off, False, NOW, STALE) == "offline"                       # relay down
    assert logic.view_for(fresh(mode="off", ts=NOW - 600), True, NOW, STALE) == "offline"  # stale
    assert logic.view_for(AlarmState(), True, NOW, STALE) == "offline"               # nothing received
    assert logic.view_for(None, True, NOW, STALE) == "offline"


def test_staleness_skipped_until_clock_is_set():
    s = fresh(mode="away", armed=True, ts=NOW - 10_000)
    assert logic.view_for(s, True, 1000, STALE) == "away"


def test_alarm_beats_everything():
    s = fresh(mode="off", pending=True, entry=True, alarm=True)
    assert logic.view_for(s, True, NOW, STALE) == "alarm"


def test_home_or_away_without_armed_shows_off():
    assert logic.view_for(fresh(mode="away", armed=False), True, NOW, STALE) == "off"


def test_countdown():
    s = fresh(mode="away", pending=True, countdown_s=45, ts=NOW - 10)
    assert logic.countdown_left(s, NOW) == 35
    assert logic.countdown_left(s, NOW + 100) == 0
    assert logic.countdown_left(fresh(mode="away", armed=True), NOW) == -1
    assert logic.format_countdown(35) == "0:35"
    assert logic.format_countdown(75) == "1:15"
    assert logic.format_countdown(-1) == ""


def test_from_json():
    s = AlarmState.from_json('{"mode":"away","armed":true,"pending":false,"countdown_s":0,"ts":123}')
    assert s.valid and s.mode == "away" and s.armed and s.ts == 123
    assert AlarmState.from_json("not json") is None
    assert AlarmState.from_json("[1,2]") is None
    assert AlarmState.from_json('{"mode":"banana"}').mode == "unknown"


def test_round_trip_dict():
    s = fresh(mode="home", armed=True, countdown_s=7)
    t = AlarmState.from_dict(s.to_dict())
    assert t.to_dict() == s.to_dict()


def test_battery_curve():
    assert logic.battery_pct_from_volts(4.25) == 100
    assert logic.battery_pct_from_volts(4.20) == 100
    assert logic.battery_pct_from_volts(3.84) == 50
    assert logic.battery_pct_from_volts(3.20) == 0
    assert logic.battery_pct_from_volts(0.1) == -1
    assert logic.battery_pct_from_volts(7.09) == -1      # floating pin, no battery
    assert 70 < logic.battery_pct_from_volts(3.97) < 75
    # monotonic
    last = -1
    for mv in range(3300, 4250, 5):
        p = logic.battery_pct_from_volts(mv / 1000)
        assert p >= last
        last = p


def test_sleep_memory_round_trip():
    d = {"boots": 3, "state": fresh(mode="away", armed=True).to_dict(), "relay": True, "ntp": NOW}
    buf = logic.encode_memory(d, 512)
    assert len(buf) == 512
    assert logic.decode_memory(buf) == d
    assert logic.decode_memory(bytearray(512)) == {}
    assert logic.decode_memory(b"HE1\xff\xff garbage") == {}
