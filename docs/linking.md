# Linking a puck to Homebridge (design)

**Status: proposal, not built yet.** Today a puck is set up by editing `settings.toml` over USB and the relay by editing a config file. This document designs a setup flow that needs neither: unbox, charge, follow the screen, tap Approve in Homebridge.

<p align="center"><img src="images/linking/puck_link_screens.png" alt="Puck setup screens: Wi-Fi, finding hub, link code, linked" width="900"></p>

## Goals

- Set up a new puck with no computer, no USB and no config files.
- Make it obvious which puck you are approving, and impossible for a stranger's device on the network to get linked without you approving it.
- Support more than one puck (front door, garage door) on one Homebridge box.
- Give each puck its own MQTT login that can be revoked without touching the others.
- Keep `settings.toml` working for people who prefer files ("manual mode").

## The pieces

```
Homebridge box
├── HomeEgg Hub (Python)        today's relay, plus:
│   ├── SimpliSafe → MQTT         unchanged
│   ├── mDNS: _homeegg._tcp       so pucks can find it
│   ├── HTTP API on :8582         link requests, puck list
│   └── setup page                SimpliSafe sign-in, approve pucks
├── Mosquitto 2                   with the dynamic-security plugin; the Hub
│                                 creates and deletes one login per puck
└── Homebridge                    shows the Hub (see "Homebridge integration")
```

The relay grows into the **Hub**. It is still one Python service; nothing new to install on the puck side.

## The flow

```mermaid
sequenceDiagram
    actor You
    participant P as Puck
    participant H as HomeEgg Hub (Homebridge box)
    participant M as Mosquitto
    Note over P: First power-on, nothing saved
    P->>P: Start Wi-Fi hotspot HomeEgg-4F2A
    You->>P: Join hotspot on phone, pick home Wi-Fi, enter password
    P->>P: Join home Wi-Fi, save it in flash
    P->>H: mDNS lookup _homeegg._tcp
    H-->>P: hub name, API port
    P->>P: Pick random code 482 913, show it
    P->>H: POST /api/link {device_id, name, fw, code}
    H-->>You: "New HomeEgg 4F2A, code 482 913. Approve?"
    loop every 2 s, up to 5 min
        P->>H: GET /api/link/{request_id}
    end
    You->>H: Approve (code matches the screen)
    H->>M: create login + role for puck 4F2A
    H-->>P: approved {mqtt host, port, user, password, topics}
    P->>P: Save in flash, show LINKED
    P->>M: Connect with its own login (normal operation from here)
```

### Step 1: Wi-Fi

On first power-on (or after a reset) the puck has no Wi-Fi saved. It shows **SET UP Wi-Fi** with a hotspot name and an 8-digit password (and a QR code to join, drawn with `adafruit_miniqr`). Your phone joins the hotspot and a captive page opens (`adafruit_httpserver`): pick your network from a scan, type the password. The puck tries it, shows the result on both screens, and saves it to flash.

- The puck stays awake during setup and gives up after 10 minutes; waving at it later resumes.
- Only 2.4 GHz networks are shown (the ESP32-S3 has no 5 GHz radio).

### Step 2: Find the Hub

The Hub advertises `_homeegg._tcp` on the local network (python-zeroconf) with a TXT record holding its name, API port and version. The puck looks it up with CircuitPython's `mdns` module.

- One Hub found: use it. Several: list them on screen, tap to choose.
- None after 30 s: show **HUB NOT FOUND** with "Is HomeEgg Hub running on Homebridge?" and retry on tap.

### Step 3: Link code

The puck picks a random 6-digit code, shows it large, and sends a link request with its device ID (from the MAC address), a name, its firmware version and the code. The Hub shows the request: *"New HomeEgg 4F2A wants to link. Code 482 913."* with **Approve** and **Reject**.

This is the same idea as Bluetooth pairing: you approve only if the code on the Homebridge page matches the code on the puck in front of you. A device you don't own would show a code that isn't on your puck.

Requests expire after 5 minutes. A rejected or expired request returns the puck to the code screen with a new code after a tap.

### Step 4: Credentials

On approval the Hub uses Mosquitto's dynamic-security plugin (managed over MQTT on `$CONTROL/dynamic-security/v1`, so the Hub needs no root access) to create:

- a client `puck-4F2A` with a random 24-character password;
- a role allowing exactly what one puck needs (below).

The next poll returns the broker address, port, username, password and topic names. The puck saves them in flash (`microcontroller.nvm`) and shows **LINKED**. From then on it works exactly like today.

### Puck access (per puck)

| Topic | Access |
|---|---|
| `homeegg/alarm/state` | subscribe |
| `homeegg/relay/status` | subscribe |
| `homeegg/puck/<id>/cmd` | subscribe, publish (to clear it) |
| `homeegg/puck/<id>/status` | publish |

Status and command topics move under the puck's ID so several pucks don't overwrite each other. This is the one change to the [MQTT contract](spec.md#4-mqtt-contract) (v0.2).

## Unlinking and reset

| Where | How | Effect |
|---|---|---|
| Hub | **Remove** next to the puck | Deletes its MQTT login. On next wake the puck's login is refused; it shows **LINK LOST, tap to relink** and goes to step 2. |
| Puck | Hold the Debug page for 5 s, tap to confirm | Forgets the link (Wi-Fi kept), back to step 2. |
| Puck | Hold the Debug page for 10 s, tap to confirm | Factory reset: forgets link, Wi-Fi and settings, back to step 1. |

## Hub API

All on the local network, port 8582.

| Method | Path | Who | Purpose |
|---|---|---|---|
| GET | `/api/info` | anyone | Hub name, version, SimpliSafe and MQTT health |
| POST | `/api/link` | puck | `{device_id, name, fw, code}` → `{request_id, expires_in}` |
| GET | `/api/link/{request_id}` | puck | `pending`, `rejected`, `expired`, or `approved` with credentials (returned once, then the request is deleted) |
| GET | `/api/pucks` | you | Linked pucks with battery, signal, last seen |
| POST | `/api/link/{request_id}/approve` and `/reject` | you | Decide a request |
| DELETE | `/api/pucks/{device_id}` | you | Unlink, revoke login |

"You" endpoints need the Hub's admin password (set on first visit to the setup page), or a token held by the Homebridge plugin if we choose option B below. Link requests are rate-limited (5 open at once, 1 per device).

## Homebridge integration

Homebridge plugins must be written in JavaScript/TypeScript, so there is one real choice:

**Option A: all Python.** The Hub serves its own setup page at `http://<homebridge>:8582` (approve pucks, SimpliSafe sign-in, puck list). To see pucks in Apple Home, the page generates a ready-to-paste accessory block for the existing [homebridge-mqttthing](https://github.com/arachnetech/homebridge-mqttthing) plugin (battery level, low battery, and the puck's motion sensor).
*Good:* no JavaScript, fewer moving parts. *Less good:* a second web page to bookmark, and a copy-paste step per puck.

**Option B: thin Homebridge plugin.** A small `homebridge-homeegg` plugin (about 200 lines of TypeScript) adds a **HomeEgg** page inside the Homebridge UI that talks to the Python Hub's API, and publishes each linked puck to Apple Home automatically. All the logic stays in the Python Hub; the plugin is display and glue.
*Good:* everything happens in Homebridge, pucks appear in Apple Home with no copy-paste. *Less good:* one small non-Python component to maintain and publish to npm.

Either way, each puck can show up in Apple Home as a **battery** and a **motion sensor** (the puck sees people at the door, so it can trigger automations, such as turning on a hall light).

## Security notes

- Everything stays on the local network. Nothing new talks to the internet.
- The link exchange and MQTT both run without TLS on the LAN for now, so someone already on your network could read a puck's MQTT password. That is the same exposure as today. TLS for MQTT and the Hub API is a follow-up; the dynamic-security setup makes rotating passwords easy once it is in.
- Approval requires a person to compare the code. The Hub never auto-approves.
- Puck passwords are random and unique; removing one puck never affects another.
- Wi-Fi password and MQTT login live in the ESP32's flash. Anyone holding the puck could extract them, as with any smart-home device. Remove a lost puck from the Hub.

## Manual mode

If `settings.toml` contains `HOMEEGG_MQTT_HOST`, the puck skips linking and uses those values, as it does today. Handy for development and for people who don't want the Hub's extra features.

## Build plan

1. Hub: mDNS advert, link API, setup page, dynamic-security client management, per-puck topics. Tests with a local Mosquitto.
2. Puck: Wi-Fi hotspot setup, mDNS lookup, link screens, credentials in flash, LINK LOST handling, reset gestures.
3. Homebridge: option A (accessory snippet generator) or option B (plugin).
4. Docs: replace the manual steps in the README quick start.

## Open questions

- Option A or B for the Homebridge side.
- Hub port 8582 is a placeholder; check for clashes with Homebridge (UI uses 8581).
- Does CircuitPython 11 on this board run the hotspot and our captive page alongside its own web workflow without conflict? (Bench test; fallback is to disable web workflow during setup.)
