# HomeEgg system specification

Version 0.2 (December 2026). This is the contract between the three parts of HomeEgg: the **relay** on the Homebridge box, the **MQTT broker**, and the **puck**. If you change one side, change the other and update this file.

Contents

1. [Goals and non-goals](#1-goals-and-non-goals)
2. [Architecture](#2-architecture)
3. [Homebridge host setup](#homebridge-host-setup)
4. [MQTT contract](#4-mqtt-contract)
5. [SimpliSafe to puck state mapping](#5-simplisafe-to-puck-state-mapping)
6. [Relay behaviour](#6-relay-behaviour)
7. [Puck behaviour](#7-puck-behaviour)
8. [Screens](#8-screens)
9. [Power budget](#9-power-budget)
10. [Updating the puck](#10-updating-the-puck)
11. [Optional: battery in Apple Home](#11-optional-battery-in-apple-home)
12. [Security](#12-security)
13. [Acceptance criteria](#13-acceptance-criteria)
14. [Open questions](#14-open-questions)

---

## 1. Goals and non-goals

**Goals**

- Show the SimpliSafe arming state (OFF, HOME, AWAY) at a door, readable in under a second from a few feet away.
- Show transitions (arming countdown, entry delay, alarm) clearly.
- Fail safe: when the state is unknown or old, show OFFLINE, never OFF.
- Run on battery for months, charge over USB-C.
- Be fully local after SimpliSafe: no other cloud service.
- Everything in Python.

**Non-goals**

- Arming or disarming. HomeEgg is strictly read-only and holds no PIN.
- Replacing the SimpliSafe keypad, app or monitoring.
- Showing sensor-level detail (which door is open). Possible later.

## 2. Architecture

```
SimpliSafe cloud ──(simplipy: REST + websocket)──► homeegg-relay ──► Mosquitto ──► HomeEgg puck
                                                     (Python 3)      (retained)     (CircuitPython)
```

| Component | Runs on | Language | Responsibility |
|---|---|---|---|
| homeegg-relay | Homebridge box or any always-on Linux machine | Python 3.11+ | Sign in to SimpliSafe, follow state changes, publish retained MQTT |
| Mosquitto | Same box | n/a | Hold the latest state; deliver it to the puck on connect |
| Puck | Waveshare ESP32-S3-Touch-LCD-2.1 | CircuitPython 11 | Sleep, wake on motion, show state, report battery |

HomeEgg does not need Homebridge itself. It only borrows the always-on machine that Homebridge already runs on. Homebridge plugins (for example homebridge-simplisafe3) keep working alongside it.

<a id="homebridge-host-setup"></a>
## 3. Homebridge host setup

Tested target: Raspberry Pi OS / Debian 12 with Python 3.11. Commands assume a user with sudo.

### 3.1 MQTT broker

```bash
sudo apt install mosquitto mosquitto-clients
```

Mosquitto 2 only listens on localhost by default. Allow the local network with a password:

```bash
sudo mosquitto_passwd -c /etc/mosquitto/passwd homeegg
sudo tee /etc/mosquitto/conf.d/homeegg.conf >/dev/null <<'EOF'
listener 1883
allow_anonymous false
password_file /etc/mosquitto/passwd
EOF
sudo systemctl restart mosquitto
```

Use the same user and password in `relay/homeegg.env` and in the puck's `settings.toml`.

### 3.2 Relay install

```bash
sudo useradd --system --home /var/lib/homeegg --create-home homeegg
sudo mkdir -p /opt/homeegg /etc/homeegg
sudo cp -r relay /opt/homeegg/
sudo python3 -m venv /opt/homeegg/venv
sudo /opt/homeegg/venv/bin/pip install -r /opt/homeegg/relay/requirements.txt
sudo cp relay/homeegg.env.example /etc/homeegg/homeegg.env
sudo chmod 600 /etc/homeegg/homeegg.env && sudo chown homeegg /etc/homeegg/homeegg.env
sudoedit /etc/homeegg/homeegg.env          # MQTT host, user, password
```

### 3.3 One-time SimpliSafe sign-in

SimpliSafe uses an Auth0 sign-in with SMS or email verification, so the first sign-in is interactive:

```bash
sudo -u homeegg bash -c 'set -a; . /etc/homeegg/homeegg.env; \
  /opt/homeegg/venv/bin/python /opt/homeegg/relay/homeegg_relay.py login'
```

1. The script prints a SimpliSafe sign-in URL. Open it in a desktop browser with developer tools open (Network tab).
2. Sign in and complete verification.
3. The browser tries to open a `com.simplisafe.mobile://...?code=...` address and fails. Copy that address (or just the `code` value) from the Network tab and paste it into the terminal.
4. The relay exchanges it for a refresh token and saves it to `SIMPLISAFE_TOKEN_FILE` with mode 600.

The relay renews the token on its own after that. Repeat `login` only if SimpliSafe revokes it.

### 3.4 Run it

**With Homebridge (recommended):** install the [HomeEgg plugin](../homebridge-homeegg/README.md). It starts the relay with Homebridge, restarts it if it stops, shows its log, and adds pucks to Apple Home. Skip the systemd service below.

**Without Homebridge:** run it as a systemd service:

```bash
sudo cp relay/homeegg-relay.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now homeegg-relay
journalctl -u homeegg-relay -f
```

### 3.5 Relay commands

| Command | What it does |
|---|---|
| `login` | One-time interactive SimpliSafe sign-in; saves the refresh token |
| `run` | Normal service mode |
| `demo [--step N]` | Publishes a fake sequence (OFF, arming, AWAY, entry, ALARM, OFF, HOME, unknown) every N seconds. No SimpliSafe needed. **Stop `run` first.** |
| `watch` | Prints every message on `homeegg/#` |

### 3.6 Relay configuration (`homeegg.env`)

| Key | Default | Meaning |
|---|---|---|
| `MQTT_HOST`, `MQTT_PORT` | `localhost`, `1883` | Broker |
| `MQTT_USER`, `MQTT_PASSWORD` | empty | Broker credentials |
| `HOMEEGG_TOPIC_STATE` | `homeegg/alarm/state` | See section 4 |
| `HOMEEGG_TOPIC_RELAY` | `homeegg/relay/status` | |
| `HOMEEGG_TOPIC_CMD` | `homeegg/puck/cmd` | |
| `HOMEEGG_TOPIC_STATUS` | `homeegg/puck/status` | |
| `SIMPLISAFE_TOKEN_FILE` | `/var/lib/homeegg/simplisafe_token` | Refresh token location |
| `SIMPLISAFE_SYSTEM_ID` | empty | Only needed with more than one system on the account |
| `POLL_SECONDS` | `60` | Poll interval; also the heartbeat that keeps `ts` fresh |

## 4. MQTT contract

All topics are configurable; these are the defaults.

| Topic | Publisher | Retained | QoS | Payload |
|---|---|---|---|---|
| `homeegg/alarm/state` | relay | yes | 1 | Alarm state JSON (4.1) |
| `homeegg/relay/status` | relay (and broker, as last will) | yes | 1 | `online` or `offline` |
| `homeegg/puck/cmd` | you | yes | 1 | `ota` to request update mode; empty to clear |
| `homeegg/puck/status` | puck | yes | 0 | Puck status JSON (4.2) |

### 4.1 Alarm state

```json
{
  "mode": "away",
  "armed": true,
  "pending": false,
  "entry": false,
  "alarm": false,
  "countdown_s": 0,
  "ts": 1781625600,
  "source": "AWAY"
}
```

| Field | Type | Meaning |
|---|---|---|
| `mode` | `off` \| `home` \| `away` \| `unknown` | Arming mode. Any other value is read as `unknown`. |
| `armed` | bool | System is armed (including entry delay and alarm) |
| `pending` | bool | Exit delay is running (arming) |
| `entry` | bool | Entry delay is running |
| `alarm` | bool | Alarm is sounding |
| `countdown_s` | int | Seconds of exit delay left **at time `ts`**; 0 if none |
| `ts` | int | Unix time (UTC seconds) the relay produced this message |
| `source` | string | Raw SimpliSafe state name, for debugging |

The relay republishes at least every `POLL_SECONDS` even when nothing changes, so `ts` doubles as a heartbeat.

### 4.2 Puck status

```json
{
  "battery_pct": 72,
  "battery_v": 3.97,
  "low_battery": false,
  "rssi": -58,
  "wake": "motion",
  "fw": "0.1.0",
  "boots": 418,
  "ts": 1781625612
}
```

`wake` is one of `power_on`, `motion`, `touch`, `heartbeat`. Also included: `motion` (the sensitivity setting) and `motion_shown` / `motion_skipped` (wake counters since the battery was last connected). `low_battery` is true at 15% or less. `battery_pct` is -1 if no battery is detected.

### 4.3 Relay presence

The relay sets a last will of `offline` (retained) on `homeegg/relay/status`, publishes `online` on connect, and publishes `offline` on clean shutdown. If the relay dies, the broker publishes `offline` for it.

## 5. SimpliSafe to puck state mapping

simplipy reports a `SystemStates` value. The relay maps it like this:

| SimpliSafe state | mode | armed | pending | entry | alarm | Puck shows |
|---|---|---|---|---|---|---|
| `OFF` | off | | | | | **OFF** (green, open lock) |
| `HOME` | home | ✓ | | | | **HOME** (red, closed lock) |
| `AWAY` | away | ✓ | | | | **AWAY** (red, closed lock) |
| `HOME_COUNT` | home | | ✓ | | | **ARMING** (amber pulse, countdown) |
| `AWAY_COUNT` | away | | ✓ | | | **ARMING** (amber pulse, countdown) |
| `EXIT_DELAY` | last known | | ✓ | | | **ARMING** |
| `ENTRY_DELAY` | last known | ✓ | | ✓ | | **ENTRY** (red, fast pulse) |
| `ALARM_COUNT` | last known | ✓ | | ✓ | | **ENTRY** |
| `ALARM` | last known | ✓ | | | ✓ | **ALARM** (red, fastest pulse) |
| `TEST`, `ERROR`, `UNKNOWN`, anything else | unknown | | | | | **UNKNOWN** (gray) |

"Last known" is the most recent armed mode the relay saw, or `home`/`away` from the websocket event name, defaulting to `away`.

**Countdown.** When an exit delay starts, the relay records the time and uses the system's configured exit delay for that mode (`exit_delay_away` or `exit_delay_home` from the system settings) to compute `countdown_s`. The puck subtracts the time since `ts`, so the number keeps falling between messages.

**Puck priority** (first match wins): no state or relay offline or stale → OFFLINE; `alarm` → ALARM; `entry` → ENTRY; `pending` → ARMING; mode `off` or not armed → OFF; `home` → HOME; `away` → AWAY; else UNKNOWN.

## 6. Relay behaviour

- **Startup:** read the refresh token, connect to MQTT with the last will set, fetch systems, pick `SIMPLISAFE_SYSTEM_ID` or the only system, publish the current state.
- **Events:** subscribe to the SimpliSafe websocket. Any event for this system triggers a fresh, uncached state fetch and a publish. The websocket reconnects on drop.
- **Polling:** every `POLL_SECONDS`, fetch and publish even if unchanged.
- **Token renewal:** simplipy calls back with new refresh tokens; the relay saves each one atomically (write temp file, chmod 600, rename).
- **Errors:** any session failure (network, SimpliSafe 5xx, expired token) ends the session and restarts it with exponential backoff, capped at 5 minutes. While it is down, `ts` stops moving and the puck turns OFFLINE within `HOMEEGG_STALE_AFTER_S`.
- **MQTT reconnect:** on reconnect the relay republishes `online` and the last state.

## 7. Puck behaviour

### 7.1 Wake cycle

```
deep sleep ──motion (GPIO0 low)──► boot
   ▲                                │ motion sensitivity check (7.3); too brief ─► back to sleep
   │                                │ backlight off, read battery
   │                                │ draw last state from sleep memory (instant)
   │                                │ Wi-Fi (auto) ─► NTP if older than 1 day ─► MQTT
   │                                │ wait ≤2.5 s for retained state ─► redraw
   │                                │ publish status; check cmd
   │                                ▼
   │                          awake loop: 10 s, extended by motion up to 60 s
   │                          pulse animations, swipe for Settings and Debug
   └──── save sleep memory ◄────────┘
            also wakes every 360 min with the screen off to report battery
```

- The cached state appears in roughly the time CircuitPython takes to boot. Wi-Fi and MQTT then confirm or correct it, typically within 2 to 3 seconds.
- Before sleeping, the puck waits until the PIR output is idle (up to 6 s), so it does not wake again immediately.
- Any exception is caught; the puck still saves memory and goes back to sleep, so a bug cannot drain the battery.

### 7.2 Staleness rules

The puck shows OFFLINE when any of these is true:

- No valid state has ever been received.
- `homeegg/relay/status` is `offline`.
- Both clocks are valid and `now - ts > HOMEEGG_STALE_AFTER_S` (default 180 s).

If the puck's clock is not set yet (no NTP since power-on), staleness is not judged.

### 7.3 Motion sensitivity

The AM312 has no sensitivity adjustment, so HomeEgg filters in software. After a motion wake, with the screen still dark, the sensor must keep reporting motion for a set time, or trigger a second time, before the screen turns on:

| Setting | Motion must last | Effect |
|---|---|---|
| High | nothing extra | Screen on as soon as the board boots |
| Medium (default) | 1.5 s | Filters a single brief movement; screen appears a moment later |
| Low | 3 s | Only someone who stays in front of it |

The sensor holds its output for about 2 s after the last movement and the board takes about 1 s to boot, which is why these values work. Both numbers are to be confirmed on the bench. A filtered wake goes back to sleep without lighting the screen or using Wi-Fi, and is counted as `motion_skipped`. Wi-Fi keeps connecting in the background during the check, so the delay before fresh data barely changes.

To physically shorten the range as well, cover part of the sensor lens (a printed hood is a possible add-on).

### 7.4 Pages and touch

Swipe left and right to move between three pages. The coloured ring keeps showing the alarm state on every page.

```
 STATUS  ──swipe left──►  SETTINGS  ──swipe left──►  DEBUG
         ◄──swipe right──           ◄──swipe right──
```

- **Status:** the lock, mode and battery (section 8).
- **Settings:** four rows; tap a row to step through its values. Changes apply right away (brightness) or from the next wake, and are saved to flash (`microcontroller.nvm`) when the puck goes to sleep, so they survive battery changes. A value set here wins over `settings.toml`.

  | Row | Values |
  |---|---|
  | Motion | High, Medium, Low |
  | Brightness | 25, 50, 75, 100% |
  | Screen time | 5, 10, 20, 30 s |
  | Tap to wake | Off, On |

- **Debug:** Wi-Fi network and signal, IP address, MQTT and relay status, age of the last update, alarm view, battery voltage and percentage, wake reason and boot count, motion shown/skipped counts, firmware version and free memory. Refreshes every second.

Any touch keeps the screen on for 20 s. Every wake starts on the Status page. Gestures: a swipe is at least 70 px sideways and mostly horizontal; a tap moves less than 25 px and lasts under 0.6 s.

**Touch to wake** is off by default, because the touch controller's sleep current is not measured yet.

### 7.5 Puck configuration (`settings.toml`)

| Key | Default | Meaning |
|---|---|---|
| `CIRCUITPY_WIFI_SSID`, `CIRCUITPY_WIFI_PASSWORD` | | Wi-Fi |
| `CIRCUITPY_WEB_API_PASSWORD` | | Password for editing files over Wi-Fi |
| `CIRCUITPY_WEB_INSTANCE_NAME` | `homeegg` | Hostname, so `http://homeegg.local` |
| `HOMEEGG_MQTT_HOST`, `HOMEEGG_MQTT_PORT` | | Broker |
| `HOMEEGG_MQTT_USER`, `HOMEEGG_MQTT_PASSWORD` | empty | Broker credentials |
| `HOMEEGG_TOPIC_*` | as section 4 | Must match the relay |
| `HOMEEGG_MOTION_SENSITIVITY` | medium | high, medium or low (7.3) |
| `HOMEEGG_AWAKE_S` | 10 | Screen time per wake |
| `HOMEEGG_STALE_AFTER_S` | 180 | Older data shows OFFLINE |
| `HOMEEGG_BRIGHTNESS` | 75 | 25, 50, 75 or 100 |
| `HOMEEGG_HEARTBEAT_MIN` | 360 | Headless battery report interval; 0 disables |
| `HOMEEGG_TOUCH_WAKE` | 0 | 1 lets a tap wake it |
| `HOMEEGG_UPDATE_WINDOW_MIN` | 10 | How long update mode stays awake |
| `HOMEEGG_DEV_MODE` | 0 | 1 never sleeps |

The four settings on the Settings page (motion, brightness, screen time, tap to wake) can be changed on the puck; those values win over this file. Other values snap to the nearest allowed one.

## 8. Screens

480 x 480 round display. Rendered previews from the real layout code are in [`docs/images/screens`](images/screens).

| View | Ring | Lock | Label | Extra |
|---|---|---|---|---|
| away | red | closed | AWAY | |
| home | red | closed | HOME | |
| off | green | open | OFF | |
| arming | amber, pulses 0.7 s | closed | ARMING | m:ss countdown |
| entry | red, pulses 0.4 s | closed | ENTRY | |
| alarm | red, pulses 0.22 s | closed | ALARM | |
| unknown | gray | closed | UNKNOWN | |
| offline | gray | closed | OFFLINE | "No recent update" |
| update | blue | | UPDATE | address and time left |

Every screen shows a battery bar and percentage at the bottom: gray above 20%, amber 11 to 20%, red at 10% or less. The `low_battery` flag in the status message turns on at 15%.

Colours: red `#E24B4A`, green `#5FB236`, amber `#EF9F27`, gray `#6B6B6B`, blue `#378ADD`.

## 9. Power budget

| State | Current (estimate) | Time per day | mAh per day |
|---|---|---|---|
| Deep sleep (board + PIR + divider) | ~0.25 mA | ~24 h | ~6 |
| Awake, screen on, Wi-Fi | ~200 mA | 20 wakes x 15 s = 5 min | ~17 |
| Heartbeat wakes | ~120 mA | 4 x 6 s | ~1 |
| **Total** | | | **~24 mAh/day** |

About **80 days** on 2000 mAh, so "around three months". The awake current and the board's real sleep current are estimates; measuring them is on the roadmap. The battery-life tab in the parts sheet recalculates as numbers come in.

## 10. Updating the puck

Over USB: plug a computer into the port marked **USB**; the `CIRCUITPY` drive appears; edit files; the board restarts on save.

Over Wi-Fi (case closed, on the wall):

```bash
mosquitto_pub -h <broker> -u homeegg -P <password> -r -t homeegg/puck/cmd -m ota
```

1. Wave at the puck. On its next wake it reads the retained `ota`, clears it, shows a blue **UPDATE** screen with its address, and stays awake for `HOMEEGG_UPDATE_WINDOW_MIN` minutes.
2. Open `http://homeegg.local` (or the IP shown) and sign in with `CIRCUITPY_WEB_API_PASSWORD`. Edit or upload files in the browser.
3. Saving restarts the puck. It returns to normal sleep afterwards.

## 11. Optional: battery in Apple Home

The puck already publishes `homeegg/puck/status`. To show it in Apple Home, add an accessory with the [homebridge-mqttthing](https://github.com/arachnetech/homebridge-mqttthing) plugin, reading `battery_pct` for the battery level and `low_battery` for the low-battery flag from that topic. The exact accessory config will be added here once it is tested.

## 12. Security

- No secrets in the repository. `settings.toml`, `homeegg.env` and the token file are git-ignored; only `.example` files are committed.
- The SimpliSafe refresh token is stored with mode 600, owned by the `homeegg` system user.
- The relay never calls any arm, disarm or settings endpoint.
- The broker requires a password. Keep port 1883 off the internet. MQTT over TLS is not wired up yet; it is on the list if your network is shared.
- The Wi-Fi file editor is only reachable while the puck is awake and requires its password.

## 13. Acceptance criteria

| # | Test | Pass when |
|---|---|---|
| A1 | Arm AWAY in the SimpliSafe app, then walk up to the puck | Red AWAY within 3 s of waking |
| A2 | Arm HOME | Red HOME |
| A3 | Disarm | Green OFF |
| A4 | Arm with exit delay | Amber ARMING with a falling countdown, then AWAY or HOME |
| A5 | Open a sensor while armed (test mode) | ENTRY shown during the entry delay |
| A6 | Stop the relay service | OFFLINE on the next wake |
| A7 | Turn off the broker or Wi-Fi | Cached state shown first, then OFFLINE once stale |
| A8 | No motion for 30 s | Screen off, board in deep sleep |
| A9 | Leave for 6 hours | New battery reading on `homeegg/puck/status` |
| A10 | Publish `ota` | UPDATE screen; files editable at homeegg.local |
| A11 | Battery at 10% or less | Red battery bar; `low_battery: true` (from 15%) |
| A12 | Pull power while showing a state, restore | Boots to OFFLINE, then real state; never a stale green |
| A13 | Measure sleep current | Below 0.5 mA |
| A14 | Wave briefly at the edge of range on Medium | Screen stays dark; `motion_skipped` goes up |
| A15 | Swipe left, left, right | Settings, Debug, Settings |
| A16 | Change a setting, pull the battery, reconnect | Setting kept |

## 14. Open questions

- Does CircuitPython's deep sleep on this board keep the backlight fully off and the touch controller asleep? (Measure.)
- Does waking from GPIO0 behave in every case, given it is a strapping pin? (Bench test; fallback is a different free pin on the expansion header.)
- Real board stack height and USB port height, to finalise the case.
- AM312 lens diameter for the sensor hole (currently 10.5 mm).
