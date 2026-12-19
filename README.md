# HomeEgg

**A small, egg-shaped glance screen that shows whether your SimpliSafe alarm is armed, right where you need to know.**

<p align="center">
  <img src="docs/images/screens/all_screens.png" alt="HomeEgg screens: away, home, off, arming, alarm, offline" width="720">
</p>

HomeEgg sits next to a door and answers one question before you open it: *is the alarm on?* Walk up and the screen wakes. A red ring with a closed lock means the system is armed (and says **HOME** or **AWAY**). A green ring with an open lock means it is off. Then it goes back to sleep and runs for months on a small battery.

It is built from a round 2.1" ESP32-S3 touch display, a tiny motion sensor and a 3D-printed case. A small Python service on your Homebridge box (or any always-on Linux machine) listens to SimpliSafe and passes the state along over MQTT.

> **Status:** prototype in progress. Firmware, relay, case and docs are written; hardware is on order and nothing has been tested on the real board yet. See [Roadmap](#roadmap).

---

## Why

Our SimpliSafe keypad is upstairs. The downstairs door has no way to tell whether the system is armed, so opening it in the morning is a guess, and a wrong guess sets off the siren. The SimpliSafe app answers the question, but only after you find your phone, unlock it and open the app.

HomeEgg puts the answer on the wall, at the door, in under a second.

## What it does

- **Shows the alarm state at a glance:** red and locked for **AWAY** or **HOME**, green and unlocked for **OFF**.
- **Warns about transitions:** an amber pulsing ring with a countdown while the system is arming, and a fast red pulse during an entry delay or an active alarm.
- **Never shows green when in doubt.** If the relay is down, the data is older than three minutes, or nothing has arrived yet, it shows a gray **OFFLINE** screen instead of a stale "OFF".
- **Wakes on motion** and sleeps the rest of the time, with an adjustable **motion sensitivity** so a passing cat or a warm draught doesn't light it up. Expected battery life is around three months per charge (estimate, to be measured).
- **Swipe for more:** swipe left for **Settings** (motion sensitivity, brightness, screen time, tap to wake), and again for **Debug** (Wi-Fi, signal, MQTT, battery, wake counts).
- **Shows its own battery level** on every screen, and reports it over MQTT so it can appear in Home Assistant or Apple Home.
- **Updates over Wi-Fi.** Edit the Python files from a browser, with no cable.
- **Read-only by design.** HomeEgg cannot arm or disarm anything. See [Safety](#safety-and-limitations).

## How it works

```
 SimpliSafe cloud
       │  (websocket events + polling, via simplipy)
       ▼
 ┌──────────────────────────── Homebridge box / Raspberry Pi ───┐
 │  homeegg-relay (Python)  ──publish (retained)──►  Mosquitto  │
 └───────────────────────────────────────────────────────┬──────┘
                                                         │ MQTT over Wi-Fi
                                                         ▼
                                            HomeEgg puck (CircuitPython)
                                            sleeps ─► motion ─► shows state
```

1. **The relay** (`relay/homeegg_relay.py`) signs in to SimpliSafe once with your account, keeps a refresh token, and listens to SimpliSafe's real-time event stream. On every change, and once a minute as a heartbeat, it publishes a small JSON message to a *retained* MQTT topic.
2. **Mosquitto** holds that retained message, so the puck always gets the latest state the moment it connects.
3. **The puck** spends almost all its time in deep sleep. When the motion sensor fires, it wakes, draws the last known state from memory instantly, joins Wi-Fi, fetches the current state, updates the screen and goes back to sleep after about ten seconds.

The puck and relay are Python (CircuitPython on the puck, Python 3 on the relay). A small Homebridge plugin, in JavaScript because Homebridge requires it, starts the relay and puts each puck in Apple Home.

The full contract (topics, payloads, state mapping, timings) is in **[docs/spec.md](docs/spec.md)**. The planned no-computer setup flow with Homebridge is in **[docs/linking.md](docs/linking.md)**.

## The hardware

<p align="center">
  <img src="docs/images/exploded.png" alt="Exploded view of the HomeEgg case" width="460">
</p>

| Part | Notes |
|---|---|
| Waveshare ESP32-S3-Touch-LCD-2.1 | 480 x 480 round IPS, capacitive touch, Wi-Fi, LiPo charger and battery sense built in |
| 2000 mAh 3.7 V LiPo, JST 1.25 | 50 x 33 x 10 mm, plugs straight into the board |
| AM312 mini PIR sensor | Wakes the puck when someone walks up |
| 2N7000 MOSFET | Lets the sensor wake the board on GPIO0 safely |
| 10 x 3 mm magnets, M2 heat-set inserts and screws | Magnetic wall mount, closes the case |
| 3D-printed case (PETG) | Egg shape, 80 x 94 x 28 mm, sensor in the narrow top |

Roughly $75 in parts. Full list with links: **[docs/parts-list.md](docs/parts-list.md)**. Wiring and pinout: **[docs/hardware.md](docs/hardware.md)**. Printing and assembly: **[docs/assembly.md](docs/assembly.md)**.

## Quick start

**1. Set up the relay** on the Homebridge box (details in [docs/spec.md](docs/spec.md#homebridge-host-setup)). With Homebridge, install the [HomeEgg plugin](homebridge-homeegg/README.md) to run it from there and see pucks in Apple Home; otherwise use the systemd service:

```bash
sudo apt install mosquitto mosquitto-clients
sudo mkdir -p /opt/homeegg && sudo cp -r relay /opt/homeegg/
python3 -m venv /opt/homeegg/venv
/opt/homeegg/venv/bin/pip install -r /opt/homeegg/relay/requirements.txt
/opt/homeegg/venv/bin/python /opt/homeegg/relay/homeegg_relay.py login   # one-time SimpliSafe sign-in
sudo systemctl enable --now homeegg-relay
```

**2. Flash the puck** (details in [docs/firmware.md](docs/firmware.md)):

1. Install CircuitPython 11 for *Waveshare ESP32-S3-Touch-LCD-2.1* from circuitpython.org.
2. Copy `firmware/code.py` and `firmware/lib/homeegg/` to the `CIRCUITPY` drive.
3. `circup install -r firmware/requirements.txt`
4. Copy `firmware/settings.toml.example` to `CIRCUITPY/settings.toml` and fill in Wi-Fi and MQTT.

**3. Try it without touching your alarm:**

```bash
python3 relay/homeegg_relay.py demo     # cycles through every state on the puck
python3 relay/homeegg_relay.py watch    # prints everything on homeegg/#
```

## Repository layout

```
firmware/            CircuitPython code for the puck
  code.py            main program (wake, draw, connect, sleep)
  lib/homeegg/       logic, drawing, hardware, network modules
  settings.toml.example
homebridge-homeegg/  Homebridge plugin: runs the relay, pucks in Apple Home
relay/               Python service for the Homebridge box
  homeegg_relay.py   login | run | demo | watch
  homeegg-relay.service, homeegg.env.example
hardware/enclosure/  OpenSCAD source and printable STLs
tests/               desktop tests for the shared logic (pytest)
tools/               preview_screens.py renders the screens above
docs/                spec, linking design, hardware, assembly, firmware, parts list
```

## Development

The state logic is plain Python with no hardware imports, so it runs and is tested on a laptop:

```bash
pip install pytest pillow simplisafe-python paho-mqtt
pytest tests                    # logic + relay mapping
python3 tools/preview_screens.py  # regenerate docs/images/screens
```

On the device, set `HOMEEGG_DEV_MODE = 1` in `settings.toml` to keep it awake, and watch logs on the serial console. Swipe left twice for the Debug page.

<p align="center"><img src="docs/images/screens/pages.png" alt="Status, Settings and Debug pages" width="720"></p>

## Safety and limitations

- **HomeEgg is a convenience indicator, not a security device.** It can be wrong or out of date. Do not rely on it as the only way to know your alarm state.
- It is **read-only**. It never sends commands to SimpliSafe and stores no PIN.
- It uses SimpliSafe's **unofficial** API through the open-source [simplipy](https://github.com/bachya/simplisafe-python) library. SimpliSafe can change or block that API at any time. Use it with your own account, on your own system.
- Your SimpliSafe refresh token lives only on your relay host, in a file readable only by the service user. Nothing is sent anywhere except SimpliSafe and your local MQTT broker.
- Keep your MQTT broker on your local network. Anyone who can publish to it can change what the puck shows.

## Roadmap

- [x] Concept, screen design, parts list
- [x] Enclosure (OpenSCAD) with fit checks against the board drawing
- [x] Relay: SimpliSafe to MQTT, with demo and watch modes
- [x] Puck firmware in CircuitPython, with tests for the shared logic
- [ ] First power-on: screen, touch, battery reading, GPIO0 wake
- [ ] Measure sleep current and confirm battery life
- [ ] Measure the real board stack height and USB port position; adjust the case
- [x] Settings and Debug pages (swipe), motion sensitivity
- [ ] Homebridge linking: set up a puck with no computer ([design](docs/linking.md))
- [x] Homebridge plugin: runs the relay, pucks in Apple Home (battery and motion)
- [ ] Photos of the finished build

## Credits

- [simplipy](https://github.com/bachya/simplisafe-python) by Aaron Bach (MIT), which does the hard work of talking to SimpliSafe.
- [CircuitPython](https://circuitpython.org) and the Adafruit libraries: MiniMQTT, Display Text, NTP.
- [Eclipse Paho](https://github.com/eclipse/paho.mqtt.python) MQTT client and [Mosquitto](https://mosquitto.org).
- Waveshare for the ESP32-S3-Touch-LCD-2.1 board and its documentation.

HomeEgg is not affiliated with or endorsed by SimpliSafe, Waveshare, Apple or Homebridge. All trademarks belong to their owners.

## License

[MIT](LICENSE)
