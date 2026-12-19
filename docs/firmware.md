# Firmware (CircuitPython)

The puck runs **CircuitPython 11**, which supports this board directly: the display, I2C bus and expander pins are set up before `code.py` runs.

## Layout

```
firmware/
  code.py                 main program: wake, draw, connect, sleep
  settings.toml.example   copy to CIRCUITPY/settings.toml
  requirements.txt        Adafruit libraries (for circup)
  lib/homeegg/
    logic.py              state, views, settings, motion filter, gestures, pages (pure Python, tested on desktop)
    layout.py             screen geometry and colours (shared with tools/preview_screens.py)
    ui.py                 drawing with displayio and vectorio
    hw.py                 motion sensor, touch, battery, backlight, deep sleep
    net.py                Wi-Fi, NTP, MQTT
```

## First install

1. **Install CircuitPython.** On [circuitpython.org](https://circuitpython.org) find *Waveshare ESP32-S3-Touch-LCD-2.1* and follow its install steps (the web installer is easiest). Plug into the port marked **USB**. A drive named `CIRCUITPY` appears.
2. **Copy the code.**
   ```bash
   cp firmware/code.py /path/to/CIRCUITPY/
   cp -r firmware/lib/homeegg /path/to/CIRCUITPY/lib/
   ```
3. **Install libraries** with [circup](https://github.com/adafruit/circup):
   ```bash
   pip install circup
   circup install -r firmware/requirements.txt
   ```
4. **Settings.**
   ```bash
   cp firmware/settings.toml.example /path/to/CIRCUITPY/settings.toml
   ```
   Fill in Wi-Fi, the broker address and password. All options are listed in the [spec](spec.md#74-puck-configuration-settingstoml).
5. The board restarts on every save. With the relay running (or `homeegg_relay.py demo`), the screen should show the alarm state.

## Working on it

- **Serial console:** `screen /dev/ttyACM0 115200` (or the Mu or Thonny editor). Every wake prints a line like `[homeegg] v0.1.0 wake=motion boots=12 battery=3.97V (72%)`.
- **Stay awake:** set `HOMEEGG_DEV_MODE = 1` while editing. Otherwise the board sleeps after 10 s and the drive disappears.
- **Ctrl-C** in the console stops `code.py` and gives a Python prompt.
- **Settings and Debug pages:** swipe left from the status screen. If taps land in the wrong place, flip `TOUCH_SWAP_XY` / `TOUCH_FLIP_X` / `TOUCH_FLIP_Y` at the top of `hw.py`.
- **Try every screen:** run `python3 relay/homeegg_relay.py demo` on any machine that can reach the broker.
- **Desktop tests:** `pytest tests` checks the shared logic without hardware.
- **Screen previews:** `python3 tools/preview_screens.py` redraws `docs/images/screens` from `layout.py`.

## Updating on the wall

See [spec section 10](spec.md#10-updating-the-puck). In short: publish `ota` (retained) to `homeegg/puck/cmd`, wave at the puck, then open `http://homeegg.local`.

## Notes

**Board quirks found on CircuitPython 11.0.0** (first bench test, December 2026):

- The hardware I2C bus (`board.I2C()`) finds no devices once the display has started, and closing and reopening it crashes the firmware into safe mode. HomeEgg uses software I2C (`bitbangio`) on the same pins instead; all four chips answer (0x15 touch, 0x20 IO expander, 0x51 clock, 0x6b motion sensor). `firmware/i2ctest.py` is the bench test for this.
- `board.DISPLAY.brightness` has no effect. HomeEgg drives the backlight on GPIO6 with PWM itself, and holds it low during deep sleep.
- The touch chip is released from reset by the board at power-on, but HomeEgg pulses its reset line (IO expander pin 1) again at startup to be safe.

- Deep sleep drops the USB connection. That is expected; it is why dev mode exists.
- The backlight is set to zero first thing at boot and before sleeping, so the screen does not flash.
- State survives sleep in `alarm.sleep_memory` (with a small header so garbage is ignored). It is lost when the battery is unplugged; the puck then shows OFFLINE until it hears from the relay.
- `code.py` wraps everything in `try/finally`, so the board always goes back to sleep even after an error.
