"""Board hardware: motion sensor, battery, touch, backlight, sleep memory, deep sleep."""

import time
import alarm
import analogio
import board
import digitalio
import microcontroller

from homeegg import logic

# The motion sensor drives a 2N7000 transistor that pulls GPIO0 LOW on motion.
# (GPIO0 is the only free pin that can wake the board; it must idle HIGH so the
# board starts up normally, hence the transistor.)
PIR_PIN = microcontroller.pin.GPIO0
TOUCH_INT_PIN = microcontroller.pin.GPIO16
BAT_ADC_PIN = microcontroller.pin.GPIO4   # battery through a 200K/100K divider

CST820_ADDR = 0x15
TCA9554_ADDR = 0x20       # IO expander; its pin 1 is the touch chip's reset line
EXIO_TP_RESET = getattr(board, "EXIO_TP_RESET", 1)

# If taps land in the wrong place on the real board, flip these (bench check).
TOUCH_SWAP_XY = False
TOUCH_FLIP_X = False
TOUCH_FLIP_Y = False

NVM_SETTINGS_BYTES = 256   # on-device settings live in the first bytes of microcontroller.nvm


class Pir:
    def __init__(self):
        self._io = digitalio.DigitalInOut(PIR_PIN)
        self._io.direction = digitalio.Direction.INPUT
        self._io.pull = digitalio.Pull.UP

    @property
    def active(self):
        return not self._io.value          # LOW = motion

    def wait_until_quiet(self, max_s=6.0):
        """The AM312 holds its output for ~2 s. Sleeping while it's active
        would wake the board straight back up."""
        t0 = time.monotonic()
        while self.active and time.monotonic() - t0 < max_s:
            time.sleep(0.05)

    def deinit(self):
        self._io.deinit()


def battery_volts(samples=8):
    with analogio.AnalogIn(BAT_ADC_PIN) as adc:
        total = 0
        for _ in range(samples):
            total += adc.value
        raw = total / samples
        pin_v = raw / 65535 * adc.reference_voltage
    # x3 for the divider, with Waveshare's calibration factor.
    return pin_v * 3.0 / 0.992857


BACKLIGHT_PIN = getattr(board, "LCD_BACKLIGHT", microcontroller.pin.GPIO6)
_backlight = None


def set_brightness(fraction):
    """Backlight via PWM on GPIO6. The board turns the backlight fully on at
    startup and leaves the pin free; board.DISPLAY.brightness does nothing here."""
    global _backlight
    fraction = max(0.0, min(1.0, fraction))
    try:
        if _backlight is None:
            import pwmio
            _backlight = pwmio.PWMOut(BACKLIGHT_PIN, frequency=20_000, duty_cycle=0)
        _backlight.duty_cycle = int(fraction * 65535)
    except (ValueError, RuntimeError) as e:
        print("[backlight] PWM unavailable:", e)


def _backlight_off_for_sleep():
    """Release the PWM and hold the pin low through deep sleep, so the screen
    stays dark instead of glowing (pins otherwise float while asleep)."""
    global _backlight
    if _backlight is not None:
        _backlight.deinit()
        _backlight = None
    try:
        dio = digitalio.DigitalInOut(BACKLIGHT_PIN)
        dio.switch_to_output(value=False)
        return [dio]
    except (ValueError, RuntimeError):
        return []


def open_i2c():
    """The touch chip and IO expander bus (SCL GPIO7, SDA GPIO15).

    Uses software I2C (bitbangio). On CircuitPython 11.0.0 for this board the
    hardware bus found no devices after the display started, and re-opening it
    crashed the firmware, so the hardware I2C peripheral is avoided entirely."""
    try:
        import bitbangio
        return bitbangio.I2C(board.SCL, board.SDA, frequency=100_000)
    except Exception as e:  # noqa: BLE001
        print("[i2c] software bus failed (%r); trying board.I2C()" % (e,))
    try:
        return board.I2C()
    except Exception as e:  # noqa: BLE001 - touch is optional
        print("[i2c] no bus:", e)
        return None


class Touch:
    """Minimal CST820 reader: finger on the glass, and where."""

    def __init__(self):
        self._i2c = None
        self._buf = bytearray(6)
        self._ready = False
        self._errors = 0
        self._i2c = open_i2c()
        if self._i2c is None:
            return
        self._scan()
        self._reset_chip()
        self._ready = self._disable_auto_sleep()
        print("[touch] ready" if self._ready else "[touch] chip asleep; it will answer once the glass is touched")

    def _scan(self):
        while not self._i2c.try_lock():
            pass
        try:
            found = self._i2c.scan()
        finally:
            self._i2c.unlock()
        print("[i2c] devices:", ", ".join(hex(a) for a in found) or "none")

    def _expander_rw(self, reg, value=None):
        while not self._i2c.try_lock():
            pass
        try:
            if value is None:
                b = bytearray(1)
                self._i2c.writeto_then_readfrom(TCA9554_ADDR, bytes([reg]), b)
                return b[0]
            self._i2c.writeto(TCA9554_ADDR, bytes([reg, value & 0xFF]))
            return value
        finally:
            self._i2c.unlock()

    def _reset_chip(self):
        """Pulse the touch reset line on the TCA9554 (low, then high), leaving
        the expander's other pins (LCD reset, LCD chip select) as they are."""
        bit = 1 << EXIO_TP_RESET
        try:
            out = self._expander_rw(0x01)                    # output register
            cfg = self._expander_rw(0x03)                    # 1 = input, 0 = output
            self._expander_rw(0x01, out & ~bit)              # reset low
            self._expander_rw(0x03, cfg & ~bit)              # make it an output
            time.sleep(0.02)
            self._expander_rw(0x01, out | bit)               # release reset
            time.sleep(0.1)                                  # chip boots
            print("[touch] reset pulsed (expander out %02x -> %02x, cfg %02x -> %02x)"
                  % (out, out | bit, cfg, cfg & ~bit))
        except OSError as e:
            print("[touch] could not reach the IO expander:", e)

    def _disable_auto_sleep(self):
        """The CST820 dozes and ignores I2C until touched; stop that while we're awake."""
        try:
            self._write(bytes([0xFE, 0xFF]))
            return True
        except OSError:
            return False

    def _write(self, data):
        while not self._i2c.try_lock():
            pass
        try:
            self._i2c.writeto(CST820_ADDR, data)
        finally:
            self._i2c.unlock()

    def read(self):
        """Returns (pressed, x, y) in screen pixels (0-479)."""
        if self._i2c is None or not self._i2c.try_lock():
            return False, 0, 0
        try:
            # 0x01: gesture, finger count, X high, X low, Y high, Y low
            self._i2c.writeto_then_readfrom(CST820_ADDR, bytes([0x01]), self._buf)
        except OSError:
            self._errors += 1
            return False, 0, 0
        finally:
            self._i2c.unlock()
        if not self._ready:
            self._ready = self._disable_auto_sleep()
            if self._ready:
                print("[touch] chip answered after %d tries" % self._errors)
        b = self._buf
        x = ((b[2] & 0x0F) << 8) | b[3]
        y = ((b[4] & 0x0F) << 8) | b[5]
        if TOUCH_SWAP_XY:
            x, y = y, x
        if TOUCH_FLIP_X:
            x = 479 - x
        if TOUCH_FLIP_Y:
            y = 479 - y
        return b[1] != 0, x, y


def wake_reason():
    w = alarm.wake_alarm
    if w is None:
        return "power_on"
    if isinstance(w, alarm.time.TimeAlarm):
        return "heartbeat"
    if isinstance(w, alarm.pin.PinAlarm):
        return "touch" if w.pin == TOUCH_INT_PIN else "motion"
    return "other"


def load_memory():
    return logic.decode_memory(alarm.sleep_memory)


def save_memory(d):
    try:
        alarm.sleep_memory[:] = logic.encode_memory(d, len(alarm.sleep_memory))
    except ValueError as e:
        print("[mem] not saved:", e)


def device_id():
    """Short, stable ID for this board (from the chip's unique ID), e.g. 'A1B2C3'."""
    try:
        return "".join("%02X" % b for b in microcontroller.cpu.uid[-3:])
    except (AttributeError, TypeError):
        return "puck"


def load_settings():
    """Settings changed on the device (kept in flash, survive battery changes)."""
    try:
        return logic.decode_memory(microcontroller.nvm[0:NVM_SETTINGS_BYTES])
    except (TypeError, AttributeError):
        return {}


def save_settings(d):
    try:
        microcontroller.nvm[0:NVM_SETTINGS_BYTES] = logic.encode_memory(d, NVM_SETTINGS_BYTES)
        print("[settings] saved", d)
    except (TypeError, AttributeError, ValueError) as e:
        print("[settings] not saved:", e)


def deep_sleep(pir, heartbeat_min=0, touch_wake=False):
    """Sleep until motion (or a tap, or the heartbeat timer). Never returns."""
    pir.wait_until_quiet()
    pir.deinit()
    keep = _backlight_off_for_sleep()
    alarms = [alarm.pin.PinAlarm(pin=PIR_PIN, value=False, pull=True)]
    if touch_wake:
        alarms.append(alarm.pin.PinAlarm(pin=TOUCH_INT_PIN, value=False, pull=True))
    if heartbeat_min > 0:
        alarms.append(alarm.time.TimeAlarm(monotonic_time=time.monotonic() + heartbeat_min * 60))
    print("[power] sleeping")
    try:
        alarm.exit_and_deep_sleep_until_alarms(*alarms, preserve_dios=keep)
    except (TypeError, NotImplementedError, ValueError):
        alarm.exit_and_deep_sleep_until_alarms(*alarms)
