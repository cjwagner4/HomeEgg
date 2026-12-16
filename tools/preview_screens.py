#!/usr/bin/env python3
"""Render desktop previews of each puck screen using the firmware's own layout.

    pip install pillow
    python3 tools/preview_screens.py            # writes docs/images/screens/*.png

Approximates the on-device look (same geometry and colours; text uses Pillow's
built-in bitmap font scaled up, like CircuitPython's terminalio font).
"""

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "firmware" / "lib"))
from homeegg import layout as L  # noqa: E402
from homeegg import logic  # noqa: E402

OUT = ROOT / "docs" / "images" / "screens"


def rgb(c):
    return ((c >> 16) & 0xFF, (c >> 8) & 0xFF, c & 0xFF)


def text(img, s, cx, cy, scale, color, anchor_x=0.5):
    if not s.strip():
        return
    font = ImageFont.load_default()
    w = int(font.getlength(s)) + 2
    small = Image.new("RGBA", (w, 14), (0, 0, 0, 0))
    ImageDraw.Draw(small).text((1, 1), s, font=font, fill=rgb(color))
    big = small.resize((w * scale, 14 * scale), Image.NEAREST)
    img.alpha_composite(big, (int(cx - big.width * anchor_x), int(cy - big.height / 2)))


def ring(d, color):
    d.ellipse([L.CX - L.RING_OUTER, L.CY - L.RING_OUTER, L.CX + L.RING_OUTER, L.CY + L.RING_OUTER], fill=rgb(color))
    d.ellipse([L.CX - L.RING_INNER, L.CY - L.RING_INNER, L.CX + L.RING_INNER, L.CY + L.RING_INNER], fill=(0, 0, 0))


def dots(d, page):
    n = len(logic.PAGES)
    for i, name in enumerate(logic.PAGES):
        x = L.CX + (i - (n - 1) / 2) * L.DOT_GAP
        c = L.COLORS["white"] if name == page else L.COLORS["dim"]
        d.ellipse([x - L.DOT_R, L.DOTS_Y - L.DOT_R, x + L.DOT_R, L.DOTS_Y + L.DOT_R], fill=rgb(c))


def round_mask(img):
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).ellipse([0, 0, L.W - 1, L.H - 1], fill=255)
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out


def render_settings(values, ring_view="away", tapped=None):
    img = Image.new("RGBA", (L.W, L.H), (0, 0, 0, 255))
    d = ImageDraw.Draw(img)
    ring(d, L.COLORS[L.VIEW_STYLE[ring_view][0]])
    text(img, "SETTINGS", L.CX, L.TITLE_Y, L.TITLE_SCALE, L.COLORS["white"])
    for i, (key, label, _a, _n) in enumerate(logic.SETTINGS):
        top = L.ROW_TOPS[i]
        cy = top + L.ROW_H // 2
        fill = L.dim(L.COLORS["blue"], 0.45) if i == tapped else L.COLORS["dim"]
        d.rectangle([L.ROW_X, top, L.ROW_X + L.ROW_W - 1, top + L.ROW_H - 1], fill=rgb(fill))
        text(img, label, L.ROW_LABEL_X, cy, L.ROW_SCALE, L.COLORS["white"], anchor_x=0)
        text(img, logic.display_value(key, values[key]), L.ROW_VALUE_X, cy, L.ROW_SCALE, L.COLORS["blue"], anchor_x=1)
    text(img, "Tap a row to change", L.CX, L.HINT_Y, 2, L.COLORS["note"])
    dots(d, "settings")
    return round_mask(img)


def render_debug(info, ring_view="away"):
    img = Image.new("RGBA", (L.W, L.H), (0, 0, 0, 255))
    d = ImageDraw.Draw(img)
    ring(d, L.COLORS[L.VIEW_STYLE[ring_view][0]])
    text(img, "DEBUG", L.CX, L.TITLE_Y, L.TITLE_SCALE, L.COLORS["white"])
    for i, line in enumerate(logic.debug_lines(info)):
        y = L.DEBUG_LINE_Y0 + i * L.DEBUG_LINE_DY
        text(img, L.fit(line, y, L.DEBUG_SCALE), L.CX, y, L.DEBUG_SCALE, L.COLORS["note"])
    dots(d, "debug")
    return round_mask(img)


def render(view, note=None, battery=72, countdown=None):
    color_name, open_, label, _ = L.VIEW_STYLE[view]
    c = L.COLORS[color_name]
    img = Image.new("RGBA", (L.W, L.H), (0, 0, 0, 255))
    d = ImageDraw.Draw(img)
    # ring
    d.ellipse([L.CX - L.RING_OUTER, L.CY - L.RING_OUTER, L.CX + L.RING_OUTER, L.CY + L.RING_OUTER], fill=rgb(c))
    d.ellipse([L.CX - L.RING_INNER, L.CY - L.RING_INNER, L.CX + L.RING_INNER, L.CY + L.RING_INNER], fill=(0, 0, 0))
    # lock
    ox, oy = L.LOCK_X, L.LOCK_Y
    lift = L.LIFT if open_ else 0
    sx, sy = ox + L.SHACKLE_CX, oy + L.SHACKLE_CY - lift
    d.ellipse([sx - L.SHACKLE_R, sy - L.SHACKLE_R, sx + L.SHACKLE_R, sy + L.SHACKLE_R], fill=rgb(c))
    d.ellipse([sx - L.SHACKLE_R_IN, sy - L.SHACKLE_R_IN, sx + L.SHACKLE_R_IN, sy + L.SHACKLE_R_IN], fill=(0, 0, 0))
    d.rectangle([sx - L.SHACKLE_R - 1, sy, sx + L.SHACKLE_R + 1, sy + L.SHACKLE_R + 1], fill=(0, 0, 0))
    body_top = oy + L.BODY_Y
    ly = oy + L.LEG_TOP - lift
    d.rectangle([ox + L.LEG_L_X, ly, ox + L.LEG_L_X + L.LEG_W - 1, body_top + 4], fill=rgb(c))
    r_end = ly + 14 if open_ else body_top + 4
    d.rectangle([ox + L.LEG_R_X, ly, ox + L.LEG_R_X + L.LEG_W - 1, r_end], fill=rgb(c))
    d.rectangle([ox + L.BODY_X, body_top, ox + L.BODY_X + L.BODY_W - 1, body_top + L.BODY_H - 1], fill=rgb(c))
    # text
    text(img, label, L.CX, L.MODE_LABEL_Y, L.MODE_SCALE, c)
    if note is None:
        note = "No recent update" if view == "offline" else ""
        if view == "arming" and countdown is not None:
            note = "%d:%02d" % (countdown // 60, countdown % 60)
    text(img, note, L.CX, L.NOTE_Y, L.NOTE_SCALE, L.COLORS["note"])
    # battery
    bc = L.COLORS[L.battery_color(battery)]
    d.rectangle([L.BAT_X, L.BAT_Y, L.BAT_X + L.BAT_W - 1, L.BAT_Y + L.BAT_H - 1], fill=rgb(L.COLORS["dim"]))
    d.rectangle([L.BAT_X, L.BAT_Y, L.BAT_X + int(L.BAT_W * battery / 100) - 1, L.BAT_Y + L.BAT_H - 1], fill=rgb(bc))
    text(img, "%d%%" % battery, L.CX, L.BAT_LABEL_Y, L.BAT_SCALE, bc)
    # round mask, like the real glass
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).ellipse([0, 0, L.W - 1, L.H - 1], fill=255)
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    shots = {
        "away": render("away"),
        "home": render("home"),
        "off": render("off"),
        "arming": render("arming", countdown=45),
        "alarm": render("alarm"),
        "offline": render("offline", battery=14),
    }
    for name, im in shots.items():
        im.save(OUT / f"{name}.png")
    settings = render_settings({"motion": "medium", "brightness": 75, "awake_s": 10, "touch_wake": 0})
    debug = render_debug({"ssid": "HomeNet", "rssi": -58, "ip": "192.168.1.42", "mqtt": True, "relay": True,
                          "age_s": 12, "view": "away", "volts": 3.97, "pct": 72, "wake": "motion",
                          "boots": 418, "shown": 37, "skipped": 5, "fw": "0.2.0", "mem_k": 2048})
    settings.save(OUT / "settings.png")
    debug.save(OUT / "debug.png")
    pad = 24
    pages = Image.new("RGBA", (3 * (L.W + pad) + pad, L.H + 2 * pad), (255, 255, 255, 0))
    for i, im in enumerate((shots["away"], settings, debug)):
        pages.alpha_composite(im, (pad + i * (L.W + pad), pad))
    pages.save(OUT / "pages.png")
    # contact sheet
    pad = 24
    sheet = Image.new("RGBA", (3 * (L.W + pad) + pad, 2 * (L.H + pad) + pad), (255, 255, 255, 0))
    for i, im in enumerate(shots.values()):
        sheet.alpha_composite(im, (pad + (i % 3) * (L.W + pad), pad + (i // 3) * (L.H + pad)))
    sheet.save(OUT / "all_screens.png")
    print("wrote", OUT)


if __name__ == "__main__":
    main()


# ---- Design mocks for the Homebridge linking flow (docs/linking.md) ----
def render_message(ring_name, title, big, lines, big_scale=5, dots_page=None):
    img = Image.new("RGBA", (L.W, L.H), (0, 0, 0, 255))
    d = ImageDraw.Draw(img)
    ring(d, L.COLORS[ring_name])
    text(img, title, L.CX, 150, 3, L.COLORS[ring_name])
    if big:
        text(img, big, L.CX, 232, big_scale, L.COLORS["white"])
    for i, line in enumerate(lines):
        text(img, line, L.CX, 300 + i * 30, 2, L.COLORS["note"])
    return round_mask(img)


def linking_mocks():
    out = ROOT / "docs" / "images" / "linking"
    out.mkdir(parents=True, exist_ok=True)
    shots = [
        render_message("blue", "SET UP", "Wi-Fi", ["On your phone, join", "HomeEgg-4F2A", "password 58301274"]),
        render_message("blue", "FINDING", "Hub...", ["Looking for HomeEgg", "on Homebridge"]),
        render_message("blue", "LINK CODE", "482 913", ["Approve this code in", "Homebridge > HomeEgg"]),
        render_message("green", "LINKED", "Done", ["Connected to", "Homebridge (raspberrypi)"]),
    ]
    pad = 24
    sheet = Image.new("RGBA", (4 * (L.W + pad) + pad, L.H + 2 * pad), (255, 255, 255, 0))
    for i, im in enumerate(shots):
        sheet.alpha_composite(im, (pad + i * (L.W + pad), pad))
    sheet.save(out / "puck_link_screens.png")


if __name__ == "__main__":
    linking_mocks()
