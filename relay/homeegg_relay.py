#!/usr/bin/env python3
"""HomeEgg relay: publishes the SimpliSafe alarm state to MQTT for the puck.

Runs on the always-on Homebridge box, next to the Mosquitto broker.

    python3 homeegg_relay.py login    # one time: sign in to SimpliSafe, save a token
    python3 homeegg_relay.py run      # the service (systemd runs this)
    python3 homeegg_relay.py demo     # fake states for bench-testing the puck
    python3 homeegg_relay.py watch    # print what's on the MQTT topics

Settings come from environment variables (see homeegg.env.example).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import signal
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("homeegg")


# --------------------------------------------------------------------------- config

@dataclass
class Config:
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_user: str = ""
    mqtt_password: str = ""
    topic_state: str = "homeegg/alarm/state"
    topic_relay: str = "homeegg/relay/status"
    topic_cmd: str = "homeegg/puck/cmd"
    topic_status: str = "homeegg/puck/status"
    token_file: Path = field(default_factory=lambda: Path.home() / ".config/homeegg/simplisafe_token")
    system_id: int | None = None
    poll_seconds: int = 60
    exit_delay_away_default: int = 60

    @classmethod
    def from_env(cls, env=os.environ) -> "Config":
        c = cls()
        c.mqtt_host = env.get("MQTT_HOST", c.mqtt_host)
        c.mqtt_port = int(env.get("MQTT_PORT", c.mqtt_port))
        c.mqtt_user = env.get("MQTT_USER", c.mqtt_user)
        c.mqtt_password = env.get("MQTT_PASSWORD", c.mqtt_password)
        c.topic_state = env.get("HOMEEGG_TOPIC_STATE", c.topic_state)
        c.topic_relay = env.get("HOMEEGG_TOPIC_RELAY", c.topic_relay)
        c.topic_cmd = env.get("HOMEEGG_TOPIC_CMD", c.topic_cmd)
        c.topic_status = env.get("HOMEEGG_TOPIC_STATUS", c.topic_status)
        if env.get("SIMPLISAFE_TOKEN_FILE"):
            c.token_file = Path(env["SIMPLISAFE_TOKEN_FILE"]).expanduser()
        if env.get("SIMPLISAFE_SYSTEM_ID"):
            c.system_id = int(env["SIMPLISAFE_SYSTEM_ID"])
        c.poll_seconds = int(env.get("POLL_SECONDS", c.poll_seconds))
        return c


# --------------------------------------------------------------------------- state mapping
# Kept free of SimpliSafe imports so it can be tested on its own (tests/test_relay.py).

# SimpliSafe state name -> what the puck needs to know.
#   mode:    off / home / away / unknown
#   armed:   the system is armed
#   pending: exit delay counting down
#   entry:   entry delay (a door opened while armed)
#   alarm:   alarm going off
_STATE_MAP = {
    "OFF":         {"mode": "off",  "armed": False},
    "HOME":        {"mode": "home", "armed": True},
    "AWAY":        {"mode": "away", "armed": True},
    "HOME_COUNT":  {"mode": "home", "pending": True},
    "AWAY_COUNT":  {"mode": "away", "pending": True},
    "EXIT_DELAY":  {"mode": None,   "pending": True},          # mode from the last hint
    "ENTRY_DELAY": {"mode": None,   "armed": True, "entry": True},
    "ALARM_COUNT": {"mode": None,   "armed": True, "entry": True},
    "ALARM":       {"mode": None,   "armed": True, "alarm": True},
}


class StateTracker:
    """Turns SimpliSafe states into puck messages, and keeps the countdown honest."""

    def __init__(self, exit_delay_away: int = 60, exit_delay_home: int = 0):
        self.exit_delay = {"away": exit_delay_away, "home": exit_delay_home}
        self.hint_mode = "away"          # best guess for states that don't say home/away
        self.pending_since: float | None = None
        self.last_state: str | None = None

    def hint_from_event(self, event_type: str | None) -> None:
        et = (event_type or "").lower()
        if "home" in et:
            self.hint_mode = "home"
        elif "away" in et:
            self.hint_mode = "away"

    def payload(self, state_name: str, now: float) -> dict:
        m = _STATE_MAP.get(state_name, {"mode": "unknown"})
        mode = m["mode"] if m["mode"] is not None else self.hint_mode
        if mode in ("home", "away") and m.get("armed"):
            self.hint_mode = mode
        pending = bool(m.get("pending"))

        if pending:
            if self.pending_since is None or self.last_state != state_name:
                self.pending_since = now
            delay = self.exit_delay.get(mode, 0)
            countdown = max(0, int(round(delay - (now - self.pending_since))))
        else:
            self.pending_since = None
            countdown = 0
        self.last_state = state_name

        return {
            "mode": mode,
            "armed": bool(m.get("armed")),
            "pending": pending,
            "entry": bool(m.get("entry")),
            "alarm": bool(m.get("alarm")),
            "countdown_s": countdown,
            "ts": int(now),
            "source": state_name.lower(),
        }


# --------------------------------------------------------------------------- MQTT

class Publisher:
    def __init__(self, cfg: Config, client_id: str = "homeegg-relay"):
        import paho.mqtt.client as mqtt

        self.cfg = cfg
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        if cfg.mqtt_user:
            self.client.username_pw_set(cfg.mqtt_user, cfg.mqtt_password)
        # If the relay dies, the broker tells the puck so it shows OFFLINE.
        self.client.will_set(cfg.topic_relay, "offline", qos=1, retain=True)
        self.client.on_connect = self._on_connect
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self._last: dict | None = None

    def _on_connect(self, client, _userdata, _flags, reason_code, _props):
        if reason_code == 0:
            log.info("MQTT connected to %s:%s", self.cfg.mqtt_host, self.cfg.mqtt_port)
            client.publish(self.cfg.topic_relay, "online", qos=1, retain=True)
            if self._last is not None:
                client.publish(self.cfg.topic_state, json.dumps(self._last), qos=1, retain=True)
        else:
            log.error("MQTT connect refused: %s", reason_code)

    def start(self):
        self.client.connect_async(self.cfg.mqtt_host, self.cfg.mqtt_port, keepalive=30)
        self.client.loop_start()

    def publish_state(self, payload: dict):
        changed = self._last is None or {k: v for k, v in payload.items() if k != "ts"} != \
            {k: v for k, v in self._last.items() if k != "ts"}
        self._last = payload
        self.client.publish(self.cfg.topic_state, json.dumps(payload), qos=1, retain=True)
        if changed:
            log.info("state -> %s", payload)

    def stop(self):
        self.client.publish(self.cfg.topic_relay, "offline", qos=1, retain=True).wait_for_publish(2)
        self.client.loop_stop()
        self.client.disconnect()


# --------------------------------------------------------------------------- SimpliSafe

def read_token(cfg: Config) -> str:
    try:
        return cfg.token_file.read_text().strip()
    except FileNotFoundError:
        sys.exit(f"No SimpliSafe token at {cfg.token_file}. Run: python3 homeegg_relay.py login")


def save_token(cfg: Config, token: str) -> None:
    cfg.token_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = cfg.token_file.with_suffix(".tmp")
    tmp.write_text(token)
    os.chmod(tmp, 0o600)
    tmp.replace(cfg.token_file)
    log.info("SimpliSafe token saved")


async def cmd_login(cfg: Config) -> None:
    from aiohttp import ClientSession
    from simplipy import API
    from simplipy.util.auth import get_auth0_code_challenge, get_auth0_code_verifier, get_auth_url

    verifier = get_auth0_code_verifier()
    url = get_auth_url(get_auth0_code_challenge(verifier))
    print(
        "\n1. Open this link in a browser on a computer and sign in to SimpliSafe:\n\n"
        f"   {url}\n\n"
        "2. After you sign in, the browser tries to open a link starting with\n"
        "   com.simplisafe.mobile:// and shows an error. That's expected.\n"
        "   Copy that full link (or just the value after 'code=').\n"
        "   In Chrome, it's in the developer tools Network tab if the page shows nothing.\n"
    )
    raw = input("3. Paste it here: ").strip()
    code = raw.split("code=", 1)[1].split("&", 1)[0] if "code=" in raw else raw
    async with ClientSession() as session:
        api = await API.async_from_auth(code, verifier, session=session)
        save_token(cfg, api.refresh_token)
        systems = await api.async_get_systems()
        for sid, system in systems.items():
            print(f"   Found system {sid}: {system.address}  state={system.state.name}")
    print("\nDone. Start the service with: python3 homeegg_relay.py run")


def _pick_system(systems: dict, wanted: int | None):
    if wanted is not None:
        if wanted not in systems:
            sys.exit(f"SimpliSafe system {wanted} not found; have {list(systems)}")
        return systems[wanted]
    if len(systems) > 1:
        log.warning("Several systems found %s; using the first. Set SIMPLISAFE_SYSTEM_ID.", list(systems))
    return next(iter(systems.values()))


async def cmd_run(cfg: Config) -> None:
    from aiohttp import ClientSession
    from simplipy import API

    pub = Publisher(cfg)
    pub.start()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    backoff = 5
    try:
        while not stop.is_set():
            try:
                async with ClientSession() as session:
                    await _run_session(cfg, pub, session, API, stop)
                backoff = 5
            except Exception as e:  # noqa: BLE001 - keep the service alive
                log.error("SimpliSafe session failed: %s; retrying in %ss", e, backoff)
                try:
                    await asyncio.wait_for(stop.wait(), timeout=backoff)
                except asyncio.TimeoutError:
                    pass
                backoff = min(backoff * 2, 300)
    finally:
        pub.stop()


async def _run_session(cfg, pub, session, API, stop):
    api = await API.async_from_refresh_token(read_token(cfg), session=session)
    api.add_refresh_token_callback(lambda t: save_token(cfg, t))
    systems = await api.async_get_systems()
    system = _pick_system(systems, cfg.system_id)
    log.info("Using SimpliSafe system %s", system.system_id)

    tracker = StateTracker(
        exit_delay_away=getattr(system, "exit_delay_away", None) or cfg.exit_delay_away_default,
        exit_delay_home=getattr(system, "exit_delay_home", None) or 0,
    )
    lock = asyncio.Lock()

    async def refresh(cached: bool) -> None:
        async with lock:
            await system.async_update(include_settings=False, include_devices=False, cached=cached)
            pub.publish_state(tracker.payload(system.state.name, time.time()))

    def on_event(event) -> None:
        if event.system_id != system.system_id:
            return
        log.info("event: %s", event.event_type)
        tracker.hint_from_event(event.event_type)
        asyncio.create_task(refresh(cached=False))

    api.websocket.add_event_callback(on_event)

    async def websocket_forever():
        delay = 5
        while True:
            try:
                await api.websocket.async_connect()
                log.info("SimpliSafe websocket connected")
                delay = 5
                await api.websocket.async_listen()
            except Exception as e:  # noqa: BLE001
                log.warning("websocket dropped: %s; reconnecting in %ss", e, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 120)

    ws_task = asyncio.create_task(websocket_forever())
    try:
        # The poll doubles as a heartbeat: a fresh "ts" lets the puck tell live data from stale.
        while not stop.is_set():
            await refresh(cached=True)
            try:
                await asyncio.wait_for(stop.wait(), timeout=cfg.poll_seconds)
            except asyncio.TimeoutError:
                pass
    finally:
        ws_task.cancel()
        try:
            await api.websocket.async_disconnect()
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------------- bench tools

DEMO_SEQUENCE = ["OFF", "AWAY_COUNT", "AWAY", "ENTRY_DELAY", "ALARM", "OFF", "HOME", "UNKNOWN"]


def cmd_demo(cfg: Config, step_seconds: int) -> None:
    """Cycle through fake states so the puck can be tested without the alarm."""
    pub = Publisher(cfg, client_id="homeegg-relay-demo")
    pub.start()
    tracker = StateTracker(exit_delay_away=45)
    try:
        while True:
            for name in DEMO_SEQUENCE:
                end = time.time() + step_seconds
                while time.time() < end:
                    pub.publish_state(tracker.payload(name, time.time()))
                    time.sleep(min(5, step_seconds))
    except KeyboardInterrupt:
        pass
    finally:
        pub.stop()


def cmd_watch(cfg: Config) -> None:
    import paho.mqtt.client as mqtt

    def on_message(_c, _u, msg):
        print(f"{time.strftime('%H:%M:%S')}  {msg.topic}  {msg.payload.decode(errors='replace')}")

    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="homeegg-watch")
    if cfg.mqtt_user:
        c.username_pw_set(cfg.mqtt_user, cfg.mqtt_password)
    c.on_message = on_message
    c.connect(cfg.mqtt_host, cfg.mqtt_port)
    c.subscribe("homeegg/#")
    c.loop_forever()


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["login", "run", "demo", "watch"])
    p.add_argument("--step", type=int, default=15, help="seconds per state in demo mode")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    cfg = Config.from_env()

    if args.command == "login":
        asyncio.run(cmd_login(cfg))
    elif args.command == "run":
        asyncio.run(cmd_run(cfg))
    elif args.command == "demo":
        cmd_demo(cfg, args.step)
    elif args.command == "watch":
        cmd_watch(cfg)


if __name__ == "__main__":
    main()
