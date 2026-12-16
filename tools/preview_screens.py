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

OUT = ROOT / "docs" / "images" / "screens"


def rgb(c):
    return ((c >> 16) & 0xFF, (c >> 8) & 0xFF, c & 0xFF)


def text(img, s, cx, cy, scale, color):
    if not s.strip():
        return
    font = ImageFont.load_default()
    w = int(font.getlength(s)) + 2
    small = Image.new("RGBA", (w, 14), (0, 0, 0, 0))
    ImageDraw.Draw(small).text((1, 1), s, font=font, fill=rgb(color))
    big = small.resize((w * scale, 14 * scale), Image.NEAREST)
    img.alpha_composite(big, (int(cx - big.width / 2), int(cy - big.height / 2)))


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
    # contact sheet
    pad = 24
    sheet = Image.new("RGBA", (3 * (L.W + pad) + pad, 2 * (L.H + pad) + pad), (255, 255, 255, 0))
    for i, im in enumerate(shots.values()):
        sheet.alpha_composite(im, (pad + (i % 3) * (L.W + pad), pad + (i // 3) * (L.H + pad)))
    sheet.save(OUT / "all_screens.png")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
