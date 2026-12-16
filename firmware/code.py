# HomeEgg puck: shows the SimpliSafe alarm state on a round screen by a door.
#
# Each time someone walks up, the motion sensor wakes the board. It shows the
# last known state straight away, refreshes it over Wi-Fi/MQTT, keeps the screen
# on for a few seconds, then goes back to deep sleep.
#
# Settings live in settings.toml (copy settings.toml.example).

import os
import time
import board

from homeegg import hw

hw.set_brightness(0)   # stay dark until our own screen is drawn

from homeegg import __version__, logic
from homeegg.ui import UI
from homeegg.net import Net


def setting(name, default):
    value = os.getenv(name)
    if value is None or value == "":
        return default
    return type(default)(value) if not isinstance(default, str) else value


CFG = {
    "wifi_ssid":     setting("CIRCUITPY_WIFI_SSID", ""),
    "wifi_password": setting("CIRCUITPY_WIFI_PASSWORD", ""),
    "mqtt_host":     setting("HOMEEGG_MQTT_HOST", "192.168.1.10"),
    "mqtt_port":     setting("HOMEEGG_MQTT_PORT", 1883),
    "mqtt_user":     setting("HOMEEGG_MQTT_USER", ""),
    "mqtt_password": setting("HOMEEGG_MQTT_PASSWORD", ""),
    "topic_state":   setting("HOMEEGG_TOPIC_STATE", "homeegg/alarm/state"),
    "topic_relay":   setting("HOMEEGG_TOPIC_RELAY", "homeegg/relay/status"),
    "topic_cmd":     setting("HOMEEGG_TOPIC_CMD", "homeegg/puck/cmd"),
    "topic_status":  setting("HOMEEGG_TOPIC_STATUS", "homeegg/puck/status"),
    "awake_s":       setting("HOMEEGG_AWAKE_S", 10),
    "stale_after_s": setting("HOMEEGG_STALE_AFTER_S", 180),
    "brightness":    setting("HOMEEGG_BRIGHTNESS", 80),
    "heartbeat_min": setting("HOMEEGG_HEARTBEAT_MIN", 360),
    "touch_wake":    setting("HOMEEGG_TOUCH_WAKE", 0),
    "update_min":    setting("HOMEEGG_UPDATE_WINDOW_MIN", 10),
    "dev_mode":      setting("HOMEEGG_DEV_MODE", 0),
}

MAX_AWAKE_S = 60      # motion can keep the screen on, up to this long
DEBUG_AWAKE_S = 60    # the debug panel stays up this long
LONG_PRESS_S = 1.5

mem = hw.load_memory()
mem["boots"] = mem.get("boots", 0) + 1
wake = hw.wake_reason()
pir = hw.Pir()

# Read the battery before the backlight loads it.
volts = hw.battery_volts()
pct = logic.battery_pct_from_volts(volts)
print("[homeegg] v%s wake=%s boots=%d battery=%.2fV (%d%%)" % (__version__, wake, mem["boots"], volts, pct))


def status_payload(net):
    return {
        "battery_pct": pct,
        "battery_v": round(volts, 2),
        "low_battery": 0 <= pct <= 15,
        "rssi": net.rssi,
        "wake": wake,
        "fw": __version__,
        "boots": mem["boots"],
        "ts": int(time.time()),
    }


def remember(net):
    if net.state is not None:
        mem["state"] = net.state.to_dict()
    if net.relay_online is not None:
        mem["relay"] = net.relay_online


def current_view():
    state = logic.AlarmState.from_dict(mem.get("state"))
    online = mem.get("relay", True)
    now = time.time()
    return logic.view_for(state, online, now, CFG["stale_after_s"]), logic.countdown_left(state, now)


def heartbeat():
    """Timer wake: report the battery without turning the screen on."""
    net = Net(CFG)
    if net.connect_wifi() and net.connect_mqtt():
        net.sync_time_if_needed(mem)
        net.wait_for_state(1.5)
        remember(net)
        net.publish_status(status_payload(net))
        net.shutdown()


def update_mode(ui, net):
    """Stay awake so new files can be uploaded over Wi-Fi (CircuitPython web workflow)."""
    net.clear_cmd()
    hostname = os.getenv("CIRCUITPY_WEB_INSTANCE_NAME") or "cpy"
    ui.update_mode("%s.local  %s" % (hostname, net.ip))
    print("[update] open http://%s.local or http://%s for the next %d min" % (hostname, net.ip, CFG["update_min"]))
    end = time.monotonic() + CFG["update_min"] * 60
    while time.monotonic() < end:
        net.loop()
        ui.tick()
        time.sleep(0.2)


def debug_text(net):
    view, _ = current_view()
    state = mem.get("state") or {}
    age = int(time.time() - state.get("ts", 0)) if state.get("ts") else -1
    return "\n".join((
        "HomeEgg v%s" % __version__,
        "Wake: %s   Boots: %d" % (wake, mem["boots"]),
        "Wi-Fi: %d dBm" % net.rssi,
        "IP: %s" % net.ip,
        "Battery: %.2f V (%d%%)" % (volts, pct),
        "View: %s" % view,
        "State age: %s" % ("%d s" % age if age >= 0 else "-"),
    ))


def awake():
    ui = UI()
    board.DISPLAY.root_group = ui.root
    ui.set_battery(pct)
    view, left = current_view()
    ui.show(view, left)
    ui.set_note("Updating...")
    hw.set_brightness(CFG["brightness"] / 100)

    net = Net(CFG, idle=ui.tick)
    connected = net.connect_wifi() and net.connect_mqtt()
    if connected:
        net.sync_time_if_needed(mem)
        net.wait_for_state()
        remember(net)
        net.publish_status(status_payload(net))
        if net.ota_requested:
            update_mode(ui, net)

    view, left = current_view()
    ui.show(view, left)
    if not connected:
        ui.set_note("No Wi-Fi")

    touch = hw.Touch()
    start = time.monotonic()
    until = start + CFG["awake_s"]
    pressed_since = None
    last_render = 0
    while CFG["dev_mode"] or time.monotonic() < until:
        now = time.monotonic()
        net.loop()
        if net.take_changed():
            remember(net)
            last_render = 0
        if now - last_render > 0.5:           # keeps the countdown ticking
            if not ui.debug_visible:
                view, left = current_view()
                ui.show(view, left)
                if not connected:
                    ui.set_note("No Wi-Fi")
            last_render = now
        if pir.active and not ui.debug_visible:
            until = min(max(until, now + 3), start + MAX_AWAKE_S)
        # long press toggles the debug panel
        if touch.pressed():
            if pressed_since is None:
                pressed_since = now
            elif now - pressed_since > LONG_PRESS_S:
                show = not ui.debug_visible
                ui.set_debug(show, debug_text(net) if show else None)
                until = now + (DEBUG_AWAKE_S if show else 3)
                pressed_since = now + 10      # one toggle per press
        else:
            pressed_since = None
        ui.tick()
        time.sleep(0.03)

    net.shutdown()


try:
    if wake == "heartbeat":
        heartbeat()
    else:
        awake()
except Exception as e:  # noqa: BLE001 - always fall through to sleep
    print("[homeegg] error:", e)
    import traceback
    traceback.print_exception(e)
    time.sleep(2)
finally:
    hw.save_memory(mem)
    hw.deep_sleep(pir, CFG["heartbeat_min"], bool(CFG["touch_wake"]))
