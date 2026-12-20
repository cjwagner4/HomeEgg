# Hardware

## The board

**Waveshare ESP32-S3-Touch-LCD-2.1** (flat-glass version, Amazon ASIN B0DK1RPNKR).

| Item | Value |
|---|---|
| Chip | ESP32-S3R8, dual-core 240 MHz, 8 MB PSRAM, 16 MB flash |
| Display | 2.1" round IPS, 480 x 480, ST7701 over RGB parallel |
| Touch | CST820 capacitive, I2C address 0x15, interrupt on GPIO16 |
| IO expander | TCA9554 at 0x20 (LCD reset, touch reset, LCD chip select, buzzer) |
| I2C | SCL GPIO7, SDA GPIO15 (shared by touch, expander, sensors) |
| Backlight | PWM on GPIO6 |
| Battery | MX1.25 header, onboard charger, ON/OFF slide switch |
| Battery sense | GPIO4 through a 200K/100K divider (reading x 3) |
| USB | Two USB-C: **USB** (native ESP32-S3) and **UART** (CH343P serial) |
| Glass / visible area / PCB | 75.00 mm / 53.28 mm / 66.00 mm |
| Mounting | 4 x M2 brass standoffs |

### Which USB port does what

| Port | Position (from the back) | Use |
|---|---|---|
| **USB** | lower left | CircuitPython: `CIRCUITPY` drive, REPL, file editing |
| **UART** | lower right | Charging, serial logs, ROM flashing if ever needed |

Both ports charge the battery. The case exposes the **UART** port, so on the wall you charge through UART and update over Wi-Fi. For bench development, use the **USB** port before the lid goes on.

### 12-pin expansion connector

| Pin | Signal | HomeEgg use |
|---|---|---|
| 1 | GND | |
| 2 | VBus (5 V when USB is plugged in) | |
| 3 | GPIO19 (USB D-) | taken by CircuitPython USB |
| 4 | GPIO20 (USB D+) | taken by CircuitPython USB |
| 5 | GND | **sensor GND, MOSFET source** |
| 6 | 3V3 | **sensor VCC** |
| 7 | SCL GPIO7 | |
| 8 | SDA GPIO15 | |
| 9 | TXD GPIO43 | |
| 10 | RXD GPIO44 | |
| 11 | NC | |
| 12 | GPIO0 | **wake input (MOSFET drain)** |

## Wiring

![Wiring diagram](images/wiring.svg)

Only three components are wired by hand: the battery (plug-in), the motion sensor and one transistor.

| From | To |
|---|---|
| Battery JST 1.25 | Board battery header (**check polarity first**, see below) |
| AM312 VCC (+) | Pin 6, 3V3 |
| AM312 GND (-) | Pin 5, GND |
| AM312 OUT | 2N7000 **gate** |
| 2N7000 **drain** | Pin 12, GPIO0 |
| 2N7000 **source** | Pin 5, GND |
| Optional 100 kΩ | Gate to GND (keeps the gate from floating if the sensor is unplugged) |

2N7000 pins, flat face toward you, legs down: **S G D** (left to right). Confirm against your part's datasheet.

### Why the transistor

The AM312 output goes **high** on motion. The obvious free pins (GPIO19/20) belong to the native USB port, which CircuitPython uses. GPIO0 is free on the connector, but it is a boot strapping pin: if it is held low at power-on, the chip starts in download mode instead of running HomeEgg.

The 2N7000 inverts the signal:

- **No motion:** sensor output low, transistor off, GPIO0 held **high** by its internal pull-up. The board boots normally.
- **Motion:** sensor output high, transistor on, GPIO0 pulled **low**. The firmware wakes on GPIO0 going low.

A side effect: someone standing in front of the puck while it powers on could make it boot into download mode. Unplug and replug if the screen stays dark after a battery change.

### Alternative: PN2222 (or S8050) NPN transistor

Common starter kits include NPN transistors instead of the 2N7000. They work the same way, with two extra parts:

| From | To |
|---|---|
| Sensor OUT | **100 kΩ** resistor, then the transistor's **base** (middle leg) |
| Transistor **emitter** (left leg, flat side facing you) | GND |
| Transistor **collector** (right leg) | Pin 12, GPIO0 |
| **10 µF** capacitor | Base to GND (long leg / + on the base side) |

The capacitor matters. At power-up the AM312 briefly drives its output high. Without the capacitor the transistor pulls GPIO0 low while the chip is choosing its boot mode, and the board starts in download mode (dark screen, no CIRCUITPY drive). The capacitor delays the transistor by about 0.2 s, so the board boots first. Wake-up from motion is delayed by the same fraction of a second.

### Confirmed on the bench (December 2026)

- The UART connector's 4-pin cable: **red = 3V3, black = GND, orange = TXD, yellow = RXD** (measured).
- On the 12-pin cable, **black is pin 1** and **grey is pin 12** at the opposite end.
- The HW-740 AM312 board: with the dome up and the side with the small chip and "HW-740" facing you, pins are **+, OUT, -** from left to right. Its output is weak; it cannot pull GPIO0 low against the BOOT pull-up on its own, so the transistor is required.

### Battery polarity

JST 1.25 batteries are not standardised. Before plugging in, check that the battery's **red** wire lines up with the **+** mark next to the board's battery header. If it is reversed, cut and re-terminate with one of the spare pigtails (wires swapped). Reversed polarity can destroy the charger.

## Power

- The board's ON/OFF switch disconnects the battery. Leave it on.
- Charging current is set by the board; a 2000 mAh cell charges in a few hours.
- Battery level comes from the built-in divider on GPIO4. The firmware reads it with the backlight off (less voltage sag) and maps 3.27 V to 0% and 4.20 V to 100% along a typical LiPo curve.
- Expected life is about three months per charge; see the [power budget](spec.md#9-power-budget).

## Notes for builders

- The touch controller's auto-sleep is disabled at boot so taps and swipes always register.
- The on-board buzzer (on the expander) is not used.
- If you use a different PIR with an active-low output, skip the transistor and wire OUT straight to GPIO0.
