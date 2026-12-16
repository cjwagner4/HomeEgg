"""Screen geometry and colours, shared by the puck UI and the desktop preview tool.

The screen is 480 x 480 and round; (240, 240) is the centre.
"""

W = H = 480
CX = CY = 240

COLORS = {
    "black": 0x000000,
    "red": 0xE24B4A,
    "green": 0x5FB236,
    "amber": 0xEF9F27,
    "gray": 0x6B6B6B,
    "blue": 0x378ADD,
    "dim": 0x2A2A2A,
    "note": 0xBBBBBB,
    "white": 0xFFFFFF,
}

# Status ring around the edge
RING_OUTER = 226
RING_INNER = 208

# Lock icon, in a 160 x 176 box whose top-left corner sits here
LOCK_X, LOCK_Y = 160, 94
SHACKLE_CX, SHACKLE_CY = 80, 48       # centre of the shackle arc, inside the box
SHACKLE_R, SHACKLE_R_IN = 48, 30      # outer and inner radius (18 px stroke)
LEG_W = 18
LEG_L_X, LEG_R_X = 32, 110
LEG_TOP = 46
BODY_X, BODY_Y, BODY_W, BODY_H = 10, 76, 140, 100
LIFT = 26                             # how far the shackle rises when unlocked

# Text
MODE_LABEL_Y = 318                    # big label (centre)
MODE_SCALE = 6                        # terminalio font is 6 x 12 px per character
NOTE_Y = 372
NOTE_SCALE = 3

# Battery bar along the bottom
BAT_X, BAT_Y, BAT_W, BAT_H = 180, 412, 120, 10
BAT_LABEL_Y = 440
BAT_SCALE = 2

# Settings and debug pages (swipe left from the status screen)
TITLE_Y, TITLE_SCALE = 112, 3
ROW_X, ROW_W, ROW_H = 80, 320, 48
ROW_TOPS = (144, 200, 256, 312)       # one row per setting, top edges
ROW_LABEL_X, ROW_VALUE_X = 96, 384    # label left-aligned, value right-aligned
ROW_SCALE = 2
HINT_Y = 392                          # "Tap to change"
DEBUG_LINE_Y0, DEBUG_LINE_DY, DEBUG_LINES = 150, 26, 10
DEBUG_SCALE = 2
DOTS_Y, DOT_R, DOT_GAP = 428, 6, 24   # page indicator

# view -> (colour, lock open?, label, pulse period in ms or 0)
VIEW_STYLE = {
    "away":    ("red",   False, "AWAY",    0),
    "home":    ("red",   False, "HOME",    0),
    "off":     ("green", True,  "OFF",     0),
    "arming":  ("amber", False, "ARMING",  700),
    "entry":   ("red",   False, "ENTRY",   400),
    "alarm":   ("red",   False, "ALARM",   220),
    "unknown": ("gray",  False, "UNKNOWN", 0),
    "offline": ("gray",  False, "OFFLINE", 0),
}


def battery_color(pct):
    if pct <= 10:
        return "red"
    if pct <= 20:
        return "amber"
    return "gray"


def dim(color, factor=0.25):
    r = int(((color >> 16) & 0xFF) * factor)
    g = int(((color >> 8) & 0xFF) * factor)
    b = int((color & 0xFF) * factor)
    return (r << 16) | (g << 8) | b


def row_at(x, y):
    """Which settings row (0-3) a tap at (x, y) hits, or None."""
    if not ROW_X <= x < ROW_X + ROW_W:
        return None
    for i, top in enumerate(ROW_TOPS):
        if top <= y < top + ROW_H:
            return i
    return None


def chars_that_fit(y, scale, radius=RING_INNER - 6):
    """How many terminalio characters fit across the round screen at height y."""
    dy = abs(y - CY)
    if dy >= radius:
        return 0
    half = (radius * radius - dy * dy) ** 0.5
    return int(2 * half / (6 * scale))


def fit(text, y, scale):
    n = chars_that_fit(y, scale)
    return text if len(text) <= n else text[:max(0, n - 1)] + "~"
