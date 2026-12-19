"""Desktop tests for settings, motion sensitivity, gestures and pages."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "firmware" / "lib"))

from homeegg import layout as L  # noqa: E402
from homeegg import logic  # noqa: E402

DEFAULTS = {"motion": "medium", "brightness": 80, "awake_s": 10, "touch_wake": 0}


def test_saved_settings_win_and_snap_to_allowed_values():
    s = logic.effective_settings(DEFAULTS, {})
    assert s == {"motion": "medium", "brightness": 75, "awake_s": 10, "touch_wake": 0}
    s = logic.effective_settings(DEFAULTS, {"motion": "low", "brightness": 100})
    assert s["motion"] == "low" and s["brightness"] == 100
    s = logic.effective_settings({"motion": "banana", "brightness": "nope", "awake_s": 12, "touch_wake": 1}, {})
    assert s == {"motion": "high", "brightness": 25, "awake_s": 10, "touch_wake": 1}


def test_tap_cycles_values():
    assert logic.next_value("motion", "high") == "medium"
    assert logic.next_value("motion", "low") == "high"
    assert logic.next_value("brightness", 100) == 25
    assert logic.next_value("touch_wake", 0) == 1
    assert logic.display_value("awake_s", 20) == "20 s"


def test_high_sensitivity_confirms_instantly():
    mc = logic.MotionConfirm(logic.confirm_seconds("high"), 0.0)
    assert mc.update(False, 0.0) is True


def test_brief_motion_is_filtered():
    mc = logic.MotionConfirm(logic.confirm_seconds("medium"), 0.0)
    t = 0.0
    while mc.result is None:
        mc.update(t < 0.6, t)            # sensor drops after 0.6 s
        t += 0.05
    assert mc.result is False


def test_sustained_motion_confirms():
    mc = logic.MotionConfirm(logic.confirm_seconds("low"), 0.0)
    t = 0.0
    while mc.result is None:
        mc.update(True, t)
        t += 0.05
    assert mc.result is True and t >= 3.0


def test_second_movement_confirms_early():
    mc = logic.MotionConfirm(logic.confirm_seconds("low"), 0.0)
    assert mc.update(True, 0.1) is None
    assert mc.update(False, 0.5) is None
    assert mc.update(True, 0.9) is True


def feed(g, points, t0=0.0, dt=0.03):
    t = t0
    for x, y in points:
        assert g.update(True, x, y, t) is None
        t += dt
    return g.update(False, 0, 0, t)       # release; chip may report 0,0


def test_gestures():
    g = logic.Gestures()
    assert feed(g, [(400, 240), (330, 245), (250, 250)]) == "left"
    assert feed(g, [(100, 240), (200, 230), (260, 240)]) == "right"
    assert feed(g, [(200, 180), (205, 182)]) == ("tap", 200, 180)
    assert feed(g, [(240, 100), (250, 200), (260, 320)]) is None        # vertical: ignored
    assert feed(g, [(200, 200)] * 40) is None                           # too long for a tap
    assert g.update(False, 0, 0, 9.0) is None                           # no touch at all


def test_page_navigation():
    p = "status"
    p = logic.next_page(p, "left"); assert p == "settings"
    p = logic.next_page(p, "left"); assert p == "debug"
    p = logic.next_page(p, "left"); assert p == "debug"
    p = logic.next_page(p, "right"); assert p == "settings"
    assert logic.next_page("status", "right") == "status"


def test_rows_and_text_fit():
    assert L.row_at(240, L.ROW_TOPS[0] + 5) == 0
    assert L.row_at(240, L.ROW_TOPS[3] + 40) == 3
    assert L.row_at(20, L.ROW_TOPS[0] + 5) is None
    assert L.row_at(240, 140) is None
    for i, top in enumerate(L.ROW_TOPS):                   # rows stay inside the ring
        for y in (top, top + L.ROW_H):
            assert L.chars_that_fit(y, 1) * 6 >= L.ROW_W
    assert L.fit("x" * 100, 400, 2).endswith("~")


def test_debug_lines_fit_the_round_screen():
    lines = logic.debug_lines({"ssid": "Wagner-Home-5G", "rssi": -58, "ip": "192.168.100.123", "mqtt": True,
                               "relay": True, "age_s": 12, "view": "away", "volts": 3.97, "pct": 72,
                               "wake": "motion", "boots": 4180, "shown": 1234, "skipped": 567,
                               "fw": "0.2.0", "mem_k": 2048, "pir": True})
    assert len(lines) == L.DEBUG_LINES
    assert lines[8].startswith("PIR YES")
    assert "good" in lines[1] and "AWAY" in lines[5]
    for i, line in enumerate(lines):
        y = L.DEBUG_LINE_Y0 + i * L.DEBUG_LINE_DY
        assert len(line) <= L.chars_that_fit(y, L.DEBUG_SCALE), line
    assert logic.debug_lines({})[4] == "Update never"
