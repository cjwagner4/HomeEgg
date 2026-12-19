"""Bench test for the I2C bus (touch chip, IO expander). Not part of the puck program.

Copy to CIRCUITPY, press RESET, stop code.py with Ctrl+C in the serial console, then type:
    import i2ctest
Touch and swipe the screen while it runs (about 15 seconds).
"""

import time
import board
import bitbangio
import digitalio

SCL, SDA = board.SCL, board.SDA
print("\n=== HomeEgg I2C test ===")


def levels(note):
    out = []
    for name, pin in (("SCL", SCL), ("SDA", SDA)):
        d = digitalio.DigitalInOut(pin)
        d.switch_to_input()                      # no pull: what the board's resistors say
        bare = d.value
        d.pull = digitalio.Pull.UP
        pulled = d.value
        d.deinit()
        out.append("%s=%s(pulled %s)" % (name, int(bare), int(pulled)))
    print("[lines %s] %s" % (note, "  ".join(out)))


def recover():
    """Clock SCL nine times to free a chip that is holding SDA low, then send STOP."""
    scl = digitalio.DigitalInOut(SCL)
    sda = digitalio.DigitalInOut(SDA)
    sda.switch_to_input(pull=digitalio.Pull.UP)
    scl.switch_to_output(value=True, drive_mode=digitalio.DriveMode.OPEN_DRAIN)
    for _ in range(9):
        scl.value = False
        time.sleep(0.0001)
        scl.value = True
        time.sleep(0.0001)
    sda.switch_to_output(value=False, drive_mode=digitalio.DriveMode.OPEN_DRAIN)
    time.sleep(0.0001)
    sda.value = True                             # STOP: SDA rises while SCL is high
    scl.deinit()
    sda.deinit()
    print("[recover] sent 9 clocks + STOP")


def scan(freq):
    try:
        i2c = bitbangio.I2C(SCL, SDA, frequency=freq)
    except Exception as e:  # noqa: BLE001
        print("[scan %dk] could not open bus: %r" % (freq // 1000, e))
        return None
    while not i2c.try_lock():
        pass
    found = i2c.scan()
    i2c.unlock()
    print("[scan %dk] %s" % (freq // 1000, ", ".join(hex(a) for a in found) or "none"))
    return i2c


# Uses software I2C only. Do not call board.I2C() first: opening and closing the
# hardware bus crashed CircuitPython 11.0.0 on this board.
levels("at start")
i2c = scan(100_000)
if i2c is not None:
    i2c.deinit()
recover()
levels("after recover")
i2c = scan(100_000)
if i2c is None:
    raise SystemExit

while not i2c.try_lock():
    pass
try:
    b = bytearray(1)
    i2c.writeto_then_readfrom(0x20, bytes([0x01]), b)
    out = b[0]
    i2c.writeto_then_readfrom(0x20, bytes([0x03]), b)
    print("[expander] output=%02x config=%02x" % (out, b[0]))
    i2c.writeto(0x20, bytes([0x01, out & ~0x02]))   # touch reset low
    time.sleep(0.02)
    i2c.writeto(0x20, bytes([0x01, out | 0x02]))    # release
    time.sleep(0.15)
    print("[expander] touch reset pulsed")
except OSError as e:
    print("[expander] not answering:", e)
finally:
    i2c.unlock()

while not i2c.try_lock():
    pass
print("[scan after reset]", ", ".join(hex(a) for a in i2c.scan()) or "none")
i2c.unlock()

print("Touch and swipe the screen now (15 s)...")
buf = bytearray(6)
last = None
errors = 0
end = time.monotonic() + 15
while time.monotonic() < end:
    while not i2c.try_lock():
        pass
    try:
        i2c.writeto_then_readfrom(0x15, bytes([0x01]), buf)
        x = ((buf[2] & 0x0F) << 8) | buf[3]
        y = ((buf[4] & 0x0F) << 8) | buf[5]
        now = (buf[1], x, y) if buf[1] else (0,)
        if now != last:
            print("[touch] fingers=%d x=%d y=%d gesture=%02x" % (buf[1], x, y, buf[0]))
            last = now
    except OSError:
        errors += 1
    finally:
        i2c.unlock()
    time.sleep(0.03)
print("[touch] read errors: %d" % errors)
i2c.deinit()
print("=== done; press Ctrl+D to restart HomeEgg ===")
