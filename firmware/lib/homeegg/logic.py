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
    """Percent from battery voltage, or -1 if no battery seems connected."""
    if v < 2.5:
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
