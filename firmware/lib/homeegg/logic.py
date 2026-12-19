"""Pure logic for the HomeEgg puck.

No hardware imports here, so the same file runs on the puck (CircuitPython)
and on a desktop for the tests in /tests.
"""

import json

MODE_UNKNOWN = "unknown"
MODE_OFF = "off"
MODE_HOME = "home"
MODE_AWAY = "away"
_MODES = (MODE_OFF, MODE_HOME, MODE_AWAY)

VIEW_OFFLINE = "offline"
VIEW_UNKNOWN = "unknown"
VIEW_OFF = "off"
VIEW_HOME = "home"
VIEW_AWAY = "away"
VIEW_ARMING = "arming"
VIEW_ENTRY = "entry"
VIEW_ALARM = "alarm"

# Unix times before this mean "clock not set yet".
CLOCK_VALID = 1600000000


class AlarmState:
    """The alarm state the relay publishes on homeegg/alarm/state."""

    def __init__(self, mode=MODE_UNKNOWN, armed=False, pending=False, entry=False,
                 alarm=False, countdown_s=0, ts=0, valid=False):
        self.mode = mode if mode in _MODES else MODE_UNKNOWN
        self.armed = bool(armed)
        self.pending = bool(pending)
        self.entry = bool(entry)
        self.alarm = bool(alarm)
        self.countdown_s = int(countdown_s or 0)
        self.ts = int(ts or 0)
        self.valid = bool(valid)

    @classmethod
    def from_dict(cls, d):
        if not isinstance(d, dict):
            return cls()
        return cls(
            mode=d.get("mode", MODE_UNKNOWN),
            armed=d.get("armed", False),
            pending=d.get("pending", False),
            entry=d.get("entry", False),
            alarm=d.get("alarm", False),
            countdown_s=d.get("countdown_s", 0),
            ts=d.get("ts", 0),
            valid=d.get("valid", True),
        )

    @classmethod
    def from_json(cls, text):
        """Parse a relay message. Returns None if it isn't usable."""
        try:
            d = json.loads(text)
        except (ValueError, TypeError):
            return None
        if not isinstance(d, dict):
            return None
        d["valid"] = True
        return cls.from_dict(d)

    def to_dict(self):
        return {
            "mode": self.mode, "armed": self.armed, "pending": self.pending,
            "entry": self.entry, "alarm": self.alarm, "countdown_s": self.countdown_s,
            "ts": self.ts, "valid": self.valid,
        }


def view_for(state, relay_online, now, stale_after_s):
    """Decide what the screen shows.

    Never shows green (disarmed) unless the data is fresh and the relay is up.
    When in doubt, the puck shows OFFLINE.
    """
    if state is None or not state.valid or not relay_online:
        return VIEW_OFFLINE
    # Only judge staleness when both clocks are real.
    if now >= CLOCK_VALID and state.ts >= CLOCK_VALID and now - state.ts > stale_after_s:
        return VIEW_OFFLINE
    if state.alarm:
        return VIEW_ALARM
    if state.entry:
        return VIEW_ENTRY
    if state.pending:
        return VIEW_ARMING
    if state.mode == MODE_OFF:
        return VIEW_OFF
    if state.mode == MODE_HOME:
        return VIEW_HOME if state.armed else VIEW_OFF
    if state.mode == MODE_AWAY:
        return VIEW_AWAY if state.armed else VIEW_OFF
    return VIEW_UNKNOWN


def countdown_left(state, now):
    """Seconds left in the exit delay, or -1 when there's nothing to count."""
    if state is None or not state.pending or state.countdown_s <= 0:
        return -1
    elapsed = 0
    if now >= CLOCK_VALID and state.ts >= CLOCK_VALID and now > state.ts:
        elapsed = now - state.ts
    return max(0, int(state.countdown_s - elapsed))


def format_countdown(seconds):
    if seconds < 0:
        return ""
    return "%d:%02d" % (seconds // 60, seconds % 60)


# Rough LiPo curve: resting voltage -> percent.
_CURVE = (
    (3.27, 0), (3.61, 5), (3.69, 10), (3.71, 15), (3.73, 20), (3.75, 25), (3.77, 30),
    (3.79, 35), (3.80, 40), (3.82, 45), (3.84, 50), (3.85, 55), (3.87, 60), (3.91, 65),
    (3.95, 70), (3.98, 75), (4.02, 80), (4.08, 85), (4.11, 90), (4.15, 95), (4.20, 100),
)


def battery_pct_from_volts(v):
    """Percent from battery voltage, or -1 if no battery seems connected.
    With no battery plugged in the sense pin floats (readings like 7 V), so
    anything a single LiPo cell can't produce also means "no battery"."""
    if v < 2.5 or v > 4.5:
        return -1
    if v <= _CURVE[0][0]:
        return 0
    if v >= _CURVE[-1][0]:
        return 100
    for i in range(1, len(_CURVE)):
        v1, p1 = _CURVE[i]
        if v <= v1:
            v0, p0 = _CURVE[i - 1]
            return int(p0 + (v - v0) / (v1 - v0) * (p1 - p0) + 0.5)
    return 100


# ---- Sleep memory: a small dict kept across deep sleep ----
_MAGIC = b"HE1"


def encode_memory(d, size):
    """Pack a dict into `size` bytes for alarm.sleep_memory."""
    body = json.dumps(d).encode("utf-8")
    if len(body) + 5 > size:
        raise ValueError("sleep memory too small")
    out = bytearray(size)
    out[0:3] = _MAGIC
    out[3] = len(body) >> 8
    out[4] = len(body) & 0xFF
    out[5:5 + len(body)] = body
    return out


def decode_memory(buf):
    """Unpack encode_memory() output. Returns {} if empty or corrupt."""
    try:
        if bytes(buf[0:3]) != _MAGIC:
            return {}
        n = (buf[3] << 8) | buf[4]
        d = json.loads(bytes(buf[5:5 + n]).decode("utf-8"))
        return d if isinstance(d, dict) else {}
    except (ValueError, IndexError, UnicodeError):
        return {}


# ---- On-device settings (changed on the settings page, kept in flash) ----
# key -> (label, allowed values, how each value is shown)
SETTINGS = (
    ("motion",     "Motion",      ("high", "medium", "low"), ("High", "Medium", "Low")),
    ("brightness", "Brightness",  (25, 50, 75, 100),         ("25%", "50%", "75%", "100%")),
    ("awake_s",    "Screen time", (5, 10, 20, 30),           ("5 s", "10 s", "20 s", "30 s")),
    ("touch_wake", "Tap to wake", (0, 1),                    ("Off", "On")),
)
SETTING_KEYS = tuple(s[0] for s in SETTINGS)

# Motion sensitivity. The AM312 has no sensitivity knob, so this is a filter in
# software: after a motion wake, the sensor must still report motion for this
# many seconds (or trigger again) before the screen turns on. Anything shorter,
# such as a pet at the edge of the range or a draught of warm air, sends the
# board straight back to sleep without lighting the screen or using Wi-Fi.
# The sensor holds its output for about 2 s after the last movement and the
# board takes about 1 s to boot, so "medium" filters a single brief movement.
SENSITIVITY_CONFIRM_S = {"high": 0.0, "medium": 1.5, "low": 3.0}


def _nearest(value, allowed):
    if value in allowed:
        return value
    if isinstance(allowed[0], str):
        return allowed[0]
    try:
        value = int(value)
    except (TypeError, ValueError):
        return allowed[0]
    return min(allowed, key=lambda a: abs(a - value))


def effective_settings(defaults, saved):
    """Values saved on the device win over settings.toml defaults.
    Everything is snapped to an allowed value so the settings page can show it."""
    out = {}
    for key, _label, allowed, _names in SETTINGS:
        value = saved.get(key) if isinstance(saved, dict) and key in saved else defaults.get(key)
        out[key] = _nearest(value, allowed)
    return out


def next_value(key, value):
    """The value after `value` for a setting, wrapping around (tap to cycle)."""
    for k, _label, allowed, _names in SETTINGS:
        if k == key:
            v = _nearest(value, allowed)
            return allowed[(allowed.index(v) + 1) % len(allowed)]
    raise KeyError(key)


def display_value(key, value):
    for k, _label, allowed, names in SETTINGS:
        if k == key:
            return names[allowed.index(_nearest(value, allowed))]
    raise KeyError(key)


def confirm_seconds(sensitivity):
    return SENSITIVITY_CONFIRM_S.get(sensitivity, SENSITIVITY_CONFIRM_S["medium"])


class MotionConfirm:
    """Decides whether a motion wake is real. Feed it sensor readings.

    Confirmed if motion is still reported after the confirm time, or if the
    sensor goes quiet and then triggers again inside the window."""

    def __init__(self, confirm_s, t0):
        self.confirm_s = confirm_s
        self.t0 = t0
        self._went_quiet = False
        self.result = True if confirm_s <= 0 else None   # None = still deciding

    def update(self, active, t):
        if self.result is not None:
            return self.result
        if not active:
            self._went_quiet = True
        elif self._went_quiet:
            self.result = True          # a second, separate movement
            return True
        if t - self.t0 >= self.confirm_s:
            self.result = bool(active)
        return self.result


# ---- Touch gestures ----
SWIPE_MIN_PX = 70        # horizontal travel for a swipe
TAP_MAX_PX = 25          # movement allowed for a tap
TAP_MAX_S = 0.6


class Gestures:
    """Turns raw touch samples into 'left', 'right', ('tap', x, y) events.

    The touch chip reports a finger count and coordinates. On release it may
    stop updating coordinates, so the last position seen while pressed is used.
    'left' means the finger moved right-to-left (the next page slides in)."""

    def __init__(self):
        self._down = False
        self._x0 = self._y0 = self._x = self._y = 0
        self._t0 = 0.0

    def update(self, pressed, x, y, t):
        if pressed:
            if not self._down:
                self._down = True
                self._x0, self._y0, self._t0 = x, y, t
            self._x, self._y = x, y
            return None
        if not self._down:
            return None
        self._down = False
        dx, dy = self._x - self._x0, self._y - self._y0
        if abs(dx) >= SWIPE_MIN_PX and abs(dx) > 1.5 * abs(dy):
            return "left" if dx < 0 else "right"
        if abs(dx) <= TAP_MAX_PX and abs(dy) <= TAP_MAX_PX and t - self._t0 <= TAP_MAX_S:
            return ("tap", self._x0, self._y0)
        return None


PAGES = ("status", "settings", "debug")


def next_page(page, gesture):
    """Swipe left moves forward (status -> settings -> debug), right moves back."""
    i = PAGES.index(page) if page in PAGES else 0
    if gesture == "left":
        i = min(i + 1, len(PAGES) - 1)
    elif gesture == "right":
        i = max(i - 1, 0)
    return PAGES[i]


def signal_word(rssi):
    if rssi == 0:
        return "none"
    if rssi >= -60:
        return "good"
    if rssi >= -72:
        return "fair"
    return "weak"


def debug_lines(i):
    """Lines for the debug page, from a dict of readings (missing keys show '-')."""
    g = lambda k, d="-": i.get(k, d) if i.get(k) is not None else d  # noqa: E731
    age = g("age_s", -1)
    relay = {True: "on", False: "OFF"}.get(i.get("relay"), "?")
    rssi = g("rssi", 0)
    return [
        "Wi-Fi %s" % g("ssid"),
        "Signal %d dBm %s" % (rssi, signal_word(rssi)),
        "IP %s" % g("ip"),
        "MQTT %s  Relay %s" % ("ok" if i.get("mqtt") else "down", relay),
        "Update %s" % ("%d s ago" % age if age >= 0 else "never"),
        "Alarm %s" % str(g("view")).upper(),
        "Battery %.2f V %d%%" % (g("volts", 0.0), g("pct", -1)),
        "Wake %s  Boot %d" % (g("wake"), g("boots", 0)),
        "PIR %s  shown %d skip %d" % ({True: "YES", False: "no"}.get(i.get("pir"), "-"),
                                     g("shown", 0), g("skipped", 0)),
        "v%s  %dK free" % (g("fw"), g("mem_k", 0)),
    ]
