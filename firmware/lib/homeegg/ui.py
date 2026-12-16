"""The puck's screen, drawn with displayio and vectorio."""

import time
import displayio
import terminalio
import vectorio
from adafruit_display_text import label

from homeegg import layout as L

C = L.COLORS


def _palette(color):
    p = displayio.Palette(1)
    p[0] = color
    return p


def _label(scale, y, color):
    return label.Label(terminalio.FONT, text=" ", color=color, scale=scale,
                       anchor_point=(0.5, 0.5), anchored_position=(L.CX, y))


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

        self.root.append(vectorio.Rectangle(pixel_shader=self._bg, width=L.W, height=L.H, x=0, y=0))
        self.root.append(vectorio.Circle(pixel_shader=self._ring, radius=L.RING_OUTER, x=L.CX, y=L.CY))
        self.root.append(vectorio.Circle(pixel_shader=self._bg, radius=L.RING_INNER, x=L.CX, y=L.CY))

        # Lock icon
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
        self.root.append(self._lock)

        # Text
        self._mode = _label(L.MODE_SCALE, L.MODE_LABEL_Y, C["gray"])
        self._note = _label(L.NOTE_SCALE, L.NOTE_Y, C["note"])
        self.root.append(self._mode)
        self.root.append(self._note)

        # Battery bar
        self._bat_group = displayio.Group()
        self._bat_group.append(vectorio.Rectangle(pixel_shader=self._dim, width=L.BAT_W, height=L.BAT_H,
                                                  x=L.BAT_X, y=L.BAT_Y))
        self._bat_fill = vectorio.Rectangle(pixel_shader=self._bat, width=1, height=L.BAT_H,
                                            x=L.BAT_X, y=L.BAT_Y)
        self._bat_group.append(self._bat_fill)
        self._bat_label = _label(L.BAT_SCALE, L.BAT_LABEL_Y, C["gray"])
        self._bat_group.append(self._bat_label)
        self._bat_group.hidden = True
        self.root.append(self._bat_group)

        # Debug panel (long press)
        self._debug = displayio.Group()
        self._debug.append(vectorio.Rectangle(pixel_shader=self._bg, width=L.DEBUG_W, height=L.DEBUG_H,
                                              x=L.DEBUG_X, y=L.DEBUG_Y))
        self._debug_label = label.Label(terminalio.FONT, text=" ", color=C["white"], scale=2,
                                        anchor_point=(0, 0),
                                        anchored_position=(L.DEBUG_X + 16, L.DEBUG_Y + 16),
                                        line_spacing=1.1)
        self._debug.append(self._debug_label)
        self._debug.hidden = True
        self.root.append(self._debug)

        self.show("offline", -1)

    # ---- state ----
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

    def set_debug(self, visible, text=None):
        if text is not None:
            self._debug_label.text = text
        self._debug.hidden = not visible

    @property
    def debug_visible(self):
        return not self._debug.hidden

    def update_mode(self, note):
        self._pulse_ms = 0
        self._ring[0] = C["blue"]
        self._lock.hidden = True
        self._mode.color = C["blue"]
        self._mode.text = "UPDATE"
        self._note.text = note or " "

    def tick(self):
        """Call often: animates the pulsing ring."""
        if self._pulse_ms:
            on = int(time.monotonic() * 1000 / self._pulse_ms) % 2 == 0
            self._ring[0] = self._ring_color if on else L.dim(self._ring_color)
