# homebridge-homeegg

The Homebridge side of [HomeEgg](../README.md). It:

- **runs the SimpliSafe relay** (the Python program in `relay/`) as part of Homebridge, restarts it if it stops, and puts its log in the Homebridge log;
- adds every HomeEgg **puck** to Apple Home as a **battery** (level and low battery) and a **motion sensor** (someone walked up to the door);
- adds a **HomeEgg Relay** contact sensor that is *closed* while the relay is online and *open* when it isn't, so Apple Home can notify you if the link to SimpliSafe drops.

HomeEgg is read-only. Nothing here can arm or disarm your system.

## What you need first

On the Homebridge machine (see [docs/spec.md](../docs/spec.md#homebridge-host-setup)):

1. **Mosquitto** with a `homeegg` user and password.
2. **The relay** installed in `/opt/homeegg` with its own Python environment:
   ```
   sudo mkdir -p /opt/homeegg && sudo cp -r ~/HomeEgg/relay /opt/homeegg/
   sudo python3 -m venv /opt/homeegg/venv
   sudo /opt/homeegg/venv/bin/pip install -r /opt/homeegg/relay/requirements.txt
   ```

You do **not** need the `homeegg-relay` systemd service; the plugin replaces it.

## Install

The plugin isn't on npm yet. Install it from the repository, in the Homebridge terminal:

```
cd ~/HomeEgg && git pull
cd /var/lib/homebridge && npm install --install-links ~/HomeEgg/homebridge-homeegg
```

Restart Homebridge. **HomeEgg** now appears under **Plugins**.

To update later, run the same two commands again and restart Homebridge.

## Set up

Open **Plugins > HomeEgg > Settings**:

| Setting | What to put |
|---|---|
| Broker address | `localhost` (Mosquitto on the same box) |
| Username / Password | `homeegg` and the Mosquitto password you created |
| Relay | **Demo** to test the puck with fake states; **Run** for your real alarm |

Save and restart Homebridge.

### Signing in to SimpliSafe (once)

With **Relay** set to **Run**, the first start logs a command like this. Run it in the Homebridge terminal:

```
set -a; . /var/lib/homebridge/homeegg/homeegg.env; set +a; /opt/homeegg/venv/bin/python /opt/homeegg/relay/homeegg_relay.py login
```

It prints a SimpliSafe sign-in link. Open it on a computer with the browser's developer tools open (Network tab), sign in and verify. The browser then tries to open an address starting with `com.simplisafe.mobile://`; copy that address from the Network tab and paste it into the terminal. The relay saves a token in `/var/lib/homebridge/homeegg/` (readable only by Homebridge) and the plugin starts it within a minute. You won't need to do this again unless SimpliSafe signs you out.

## In Apple Home

| Accessory | Shows |
|---|---|
| HomeEgg *XXXX* (one per puck) | Battery level and low-battery warning; motion when someone wakes the puck |
| HomeEgg Relay | Closed = relay online, open = offline |

Rename them in the Home app as you like. A puck that hasn't reported for 13 hours (setting) shows as not responding. On USB power with no battery, the battery shows as "not chargeable" rather than 0%.

## Settings reference

| Key | Default | |
|---|---|---|
| `mqtt.host` / `port` / `username` / `password` | `localhost` / 1883 / `homeegg` / | Broker |
| `relay.mode` | `off` | `off`, `demo` or `run` |
| `relay.demoStep` | 15 | Seconds per demo state |
| `relay.pollSeconds` | 60 | SimpliSafe poll interval and heartbeat |
| `relay.systemId` | | Only for accounts with several systems |
| `relay.python`, `relay.script` | `/opt/homeegg/venv/bin/python`, `/opt/homeegg/relay/homeegg_relay.py` | Where the relay is installed |
| `relay.tokenFile` | `<storage>/homeegg/simplisafe_token` | |
| `topicPrefix` | `homeegg` | Must match the puck and relay |
| `showRelayStatus` | true | The HomeEgg Relay contact sensor |
| `motionResetSeconds` | 30 | How long motion stays detected |
| `staleHours` | 13 | When a silent puck shows as not responding |

## Development

```
npm install
HOMEEGG_TEST_PYTHON=/path/to/python-with-paho npm test
```

The test starts a local MQTT broker, runs the real relay in demo mode, and checks the accessories.
