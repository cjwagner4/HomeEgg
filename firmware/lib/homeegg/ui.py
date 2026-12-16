"""The puck's screen, drawn with displayio and vectorio.

Three pages, changed by swiping: status (the alarm), settings, debug.
The coloured ring always shows the alarm state, whichever page is open.
"""

import time
import displayio
import terminalio
import vectorio
from adafruit_display_text import label

from homeegg import layout as L
from homeegg import logic

C = L.COLORS


def _palette(color):
    p = displayio.Palette(1)
    p[0] = color
    return p


def _label(scale, y, color, x=L.CX, anchor=(0.5, 0.5)):
    return label.Label(terminalio.FONT, text=" ", color=color, scale=scale,
                       anchor_point=anchor, anchored_position=(x, y))


class UI:
    def __init__(self):
        self.root = displayio.Group()
        self._bg = _palette(C["black"])
        self._ring = _palette(C["gray"])      # ring colour (pulses)
        self._accent = _palette(C["gray"])    # lock colour
        self._bat = _palette(C["gray"])
        self._dim = _palette(C["dim"])
        self._ring_color = C["gray"]
        self._pulse_ms = 0
        self.page = "status"
        self._flash_until = 0
        self._flash_row = None

        self.root.append(vectorio.Rectangle(pixel_shader=self._bg, width=L.W, height=L.H, x=0, y=0))
        self.root.append(vectorio.Circle(pixel_shader=self._ring, radius=L.RING_OUTER, x=L.CX, y=L.CY))
        self.root.append(vectorio.Circle(pixel_shader=self._bg, radius=L.RING_INNER, x=L.CX, y=L.CY))

        self._status = displayio.Group()
        self._build_status(self._status)
        self.root.append(self._status)

        self._settings = displayio.Group()
        self._build_settings(self._settings)
        self.root.append(self._settings)

        self._debug = displayio.Group()
        self._build_debug(self._debug)
        self.root.append(self._debug)

        self._dots = displayio.Group()
        self._dot_palettes = []
        for i in range(len(logic.PAGES)):
            p = _palette(C["dim"])
            self._dot_palettes.append(p)
            x = L.CX + (i - (len(logic.PAGES) - 1) / 2) * L.DOT_GAP
            self._dots.append(vectorio.Circle(pixel_shader=p, radius=L.DOT_R, x=int(x), y=L.DOTS_Y))
        self.root.append(self._dots)

        self.show("offline", -1)
        self.set_page("status")

    # ---- building ----
    def _build_status(self, g):
        self._lock = displayio.Group(x=L.LOCK_X, y=L.LOCK_Y)
        self._shackle = displayio.Group()
        self._shackle.append(vectorio.Circle(pixel_shader=self._accent, radius=L.SHACKLE_R,
                                             x=L.SHACKLE_CX, y=L.SHACKLE_CY))
        self._shackle.append(vectorio.Circle(pixel_shader=self._bg, radius=L.SHACKLE_R_IN,
                                             x=L.SHACKLE_CX, y=L.SHACKLE_CY))
        # hide the lower half of the circle, leaving an arch
        self._shackle.append(vectorio.Rectangle(pixel_shader=self._bg, width=2 * L.SHACKLE_R + 2,
                                                height=L.SHACKLE_R + 2,
                                                x=L.SHACKLE_CX - L.SHACKLE_R - 1, y=L.SHACKLE_CY))
        self._lock.append(self._shackle)
        self._leg_l = vectorio.Rectangle(pixel_shader=self._accent, width=L.LEG_W, height=34,
                                         x=L.LEG_L_X, y=L.LEG_TOP)
        self._leg_r = vectorio.Rectangle(pixel_shader=self._accent, width=L.LEG_W, height=34,
                                         x=L.LEG_R_X, y=L.LEG_TOP)
        self._lock.append(self._leg_l)
        self._lock.append(self._leg_r)
        self._lock.append(vectorio.Rectangle(pixel_shader=self._accent, width=L.BODY_W, height=L.BODY_H,
                                             x=L.BODY_X, y=L.BODY_Y))
        g.append(self._lock)

        self._mode = _label(L.MODE_SCALE, L.MODE_LABEL_Y, C["gray"])
        self._note = _label(L.NOTE_SCALE, L.NOTE_Y, C["note"])
        g.append(self._mode)
        g.append(self._note)

        self._bat_group = displayio.Group()
        self._bat_group.append(vectorio.Rectangle(pixel_shader=self._dim, width=L.BAT_W, height=L.BAT_H,
                                                  x=L.BAT_X, y=L.BAT_Y))
        self._bat_fill = vectorio.Rectangle(pixel_shader=self._bat, width=1, height=L.BAT_H,
                                            x=L.BAT_X, y=L.BAT_Y)
        self._bat_group.append(self._bat_fill)
        self._bat_label = _label(L.BAT_SCALE, L.BAT_LABEL_Y, C["gray"])
        self._bat_group.append(self._bat_label)
        self._bat_group.hidden = True
        g.append(self._bat_group)

    def _build_settings(self, g):
        title = _label(L.TITLE_SCALE, L.TITLE_Y, C["white"])
        title.text = "SETTINGS"
        g.append(title)
        self._row_palettes = []
        self._row_values = []
        for i, (key, text, _allowed, _names) in enumerate(logic.SETTINGS):
            top = L.ROW_TOPS[i]
            cy = top + L.ROW_H // 2
            p = _palette(C["dim"])
            self._row_palettes.append(p)
            g.append(vectorio.Rectangle(pixel_shader=p, width=L.ROW_W, height=L.ROW_H, x=L.ROW_X, y=top))
            name = _label(L.ROW_SCALE, cy, C["white"], x=L.ROW_LABEL_X, anchor=(0.0, 0.5))
            name.text = text
            g.append(name)
            value = _label(L.ROW_SCALE, cy, C["blue"], x=L.ROW_VALUE_X, anchor=(1.0, 0.5))
            self._row_values.append(value)
            g.append(value)
        hint = _label(2, L.HINT_Y, C["note"])
        hint.text = "Tap a row to change"
        g.append(hint)

    def _build_debug(self, g):
        title = _label(L.TITLE_SCALE, L.TITLE_Y, C["white"])
        title.text = "DEBUG"
        g.append(title)
        self._debug_lines = []
        for i in range(L.DEBUG_LINES):
            lbl = _label(L.DEBUG_SCALE, L.DEBUG_LINE_Y0 + i * L.DEBUG_LINE_DY, C["note"])
            self._debug_lines.append(lbl)
            g.append(lbl)

    # ---- pages ----
    def set_page(self, page):
        self.page = page
        self._status.hidden = page != "status"
        self._settings.hidden = page != "settings"
        self._debug.hidden = page != "debug"
        self._dots.hidden = page == "status"
        for i, name in enumerate(logic.PAGES):
            self._dot_palettes[i][0] = C["white"] if name == page else C["dim"]

    def set_settings(self, values):
        for i, key in enumerate(logic.SETTING_KEYS):
            self._row_values[i].text = logic.display_value(key, values[key])

    def flash_row(self, i):
        """Brief highlight so a tap feels acknowledged."""
        self._flash_row = i
        self._row_palettes[i][0] = L.dim(C["blue"], 0.45)
        self._flash_until = time.monotonic() + 0.15

    def set_debug_lines(self, lines):
        for i, lbl in enumerate(self._debug_lines):
            text = lines[i] if i < len(lines) else ""
            lbl.text = L.fit(text, L.DEBUG_LINE_Y0 + i * L.DEBUG_LINE_DY, L.DEBUG_SCALE) or " "

    # ---- status ----
    def _set_lock(self, open_):
        lift = L.LIFT if open_ else 0
        body_top = L.BODY_Y
        self._shackle.y = -lift
        self._leg_l.y = L.LEG_TOP - lift
        self._leg_l.height = body_top - L.LEG_TOP + 4 + lift   # left leg stays in the body
        self._leg_r.y = L.LEG_TOP - lift
        self._leg_r.height = 14 if open_ else body_top - L.LEG_TOP + 4
        self._lock.hidden = False

    def show(self, view, countdown_left=-1):
        color_name, open_, text, pulse = L.VIEW_STYLE.get(view, L.VIEW_STYLE["offline"])
        color = C[color_name]
        self._ring_color = color
        self._ring[0] = color
        self._accent[0] = color
        self._mode.color = color
        self._mode.text = text
        self._pulse_ms = pulse
        self._set_lock(open_)
        if view == "arming" and countdown_left >= 0:
            self._note.text = "%d:%02d" % (countdown_left // 60, countdown_left % 60)
        elif view == "offline":
            self._note.text = "No recent update"
        else:
            self._note.text = " "

    def set_note(self, text):
        self._note.text = text or " "

    def set_battery(self, pct):
        if pct < 0:
            self._bat_group.hidden = True
            return
        c = C[L.battery_color(pct)]
        self._bat[0] = c
        self._bat_fill.width = max(1, int(L.BAT_W * pct / 100))
        self._bat_label.color = c
        self._bat_label.text = "%d%%" % pct
        self._bat_group.hidden = False

    def update_mode(self, note):
        self.set_page("status")
        self._pulse_ms = 0
        self._ring[0] = C["blue"]
        self._lock.hidden = True
        self._mode.color = C["blue"]
        self._mode.text = "UPDATE"
        self._note.text = note or " "

    def tick(self):
        """Call often: animates the pulsing ring and tap highlights."""
        now = time.monotonic()
        if self._pulse_ms:
            on = int(now * 1000 / self._pulse_ms) % 2 == 0
            self._ring[0] = self._ring_color if on else L.dim(self._ring_color)
        if self._flash_row is not None and now > self._flash_until:
            self._row_palettes[self._flash_row][0] = C["dim"]
            self._flash_row = None
