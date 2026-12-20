# HomeEgg puck: shows the SimpliSafe alarm state on a round screen by a door.
#
# Each time someone walks up, the motion sensor wakes the board. It shows the
# last known state straight away, refreshes it over Wi-Fi/MQTT, keeps the screen
# on for a few seconds, then goes back to deep sleep.
#
# Settings live in settings.toml (copy settings.toml.example).

import gc
import os
import time
import board

from homeegg import hw

hw.set_brightness(0)   # stay dark until our own screen is drawn

from homeegg import __version__, logic
from homeegg import layout as L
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
    "motion":        setting("HOMEEGG_MOTION_SENSITIVITY", "medium"),
    "stale_after_s": setting("HOMEEGG_STALE_AFTER_S", 180),
    "brightness":    setting("HOMEEGG_BRIGHTNESS", 75),
    "heartbeat_min": setting("HOMEEGG_HEARTBEAT_MIN", 360),
    "touch_wake":    setting("HOMEEGG_TOUCH_WAKE", 0),
    "update_min":    setting("HOMEEGG_UPDATE_WINDOW_MIN", 10),
    "dev_mode":      setting("HOMEEGG_DEV_MODE", 0),
}

MAX_AWAKE_S = 60      # motion can keep the status screen on, up to this long
PAGE_IDLE_S = 20      # after the last touch, the screen stays on this long

mem = hw.load_memory()
mem["boots"] = mem.get("boots", 0) + 1
wake = hw.wake_reason()
pir = hw.Pir()

# Settings changed on the device win over settings.toml.
saved = hw.load_settings()
SET = logic.effective_settings(CFG, saved)
settings_dirty = False

# Read the battery before the backlight loads it.
volts = hw.battery_volts()
pct = logic.battery_pct_from_volts(volts)
print("[homeegg] v%s wake=%s boots=%d battery=%.2fV (%d%%)" % (__version__, wake, mem["boots"], volts, pct))


def status_payload(net):
    return {
        "id": hw.device_id(),
        "battery_pct": pct,
        "battery_v": round(volts, 2),
        "low_battery": 0 <= pct <= 15,
        "rssi": net.rssi,
        "wake": wake,
        "fw": __version__,
        "boots": mem["boots"],
        "motion": SET["motion"],
        "motion_shown": mem.get("shown", 0),
        "motion_skipped": mem.get("skipped", 0),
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


def motion_is_real():
    """Apply the motion sensitivity setting before lighting the screen."""
    mc = logic.MotionConfirm(logic.confirm_seconds(SET["motion"]), time.monotonic())
    while mc.update(pir.active, time.monotonic()) is None:
        time.sleep(0.05)          # Wi-Fi keeps connecting in the background meanwhile
    key = "shown" if mc.result else "skipped"
    mem[key] = mem.get(key, 0) + 1
    if not mc.result:
        print("[motion] too brief for sensitivity '%s'; back to sleep" % SET["motion"])
    return mc.result


def debug_lines(net):
    view, _ = current_view()
    state = mem.get("state") or {}
    ts = state.get("ts", 0)
    return logic.debug_lines({
        "ssid": net.ssid, "rssi": net.rssi, "ip": net.ip,
        "mqtt": net.mqtt_ok, "relay": mem.get("relay"),
        "age_s": int(time.time() - ts) if ts and time.time() > logic.CLOCK_VALID else -1,
        "view": view, "volts": volts, "pct": pct,
        "wake": wake, "boots": mem["boots"],
        "shown": mem.get("shown", 0), "skipped": mem.get("skipped", 0), "pir": pir.active,
        "fw": __version__, "mem_k": gc.mem_free() // 1024,
    })


def change_setting(ui, row):
    global settings_dirty
    key = logic.SETTING_KEYS[row]
    SET[key] = logic.next_value(key, SET[key])
    settings_dirty = True
    ui.flash_row(row)
    ui.set_settings(SET)
    if key == "brightness":
        hw.set_brightness(SET["brightness"] / 100)
    print("[settings] %s = %s" % (key, SET[key]))


def awake():
    ui = UI()
    board.DISPLAY.root_group = ui.root
    ui.set_battery(pct)
    view, left = current_view()
    ui.show(view, left)
    ui.set_note("Updating...")
    hw.set_brightness(SET["brightness"] / 100)

    net = Net(CFG, idle=ui.tick)
    wifi_ok = net.connect_wifi()
    connected = wifi_ok and net.connect_mqtt()
    problem = "No Wi-Fi" if not wifi_ok else "No hub"   # hub = MQTT broker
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
        ui.set_note(problem)

    touch = hw.Touch()
    gestures = logic.Gestures()
    was_pressed = False
    last_xy = (0, 0)
    pir_was = pir.active
    motion_events = 0
    last_pir_log = 0
    print("[pir] at start: %s" % ("MOTION" if pir_was else "quiet"))
    ui.set_settings(SET)
    start = time.monotonic()
    until = start + SET["awake_s"]
    last_render = 0
    while CFG["dev_mode"] or time.monotonic() < until:
        now = time.monotonic()
        net.loop()
        if net.take_changed():
            remember(net)
            last_render = 0
        if now - last_render > (0.5 if ui.page == "status" else 0.3):
            view, left = current_view()
            ui.show(view, left)             # the ring shows the alarm on every page
            if not connected:
                ui.set_note(problem)
            if ui.page == "debug":
                ui.set_debug_lines(debug_lines(net))
            last_render = now
        active = pir.active
        if active != pir_was:
            print("[pir] %s" % ("MOTION (pin 12 low)" if active else "quiet (pin 12 high)"))
            pir_was = active
            if active:
                motion_events += 1
        if CFG["dev_mode"] and now - last_pir_log >= 2:
            print("[pir] now: %s  events: %d" % ("MOTION" if active else "quiet", motion_events))
            last_pir_log = now
        if active and ui.page == "status":
            until = min(max(until, now + 3), start + MAX_AWAKE_S)

        pressed, x, y = touch.read()
        if pressed and not was_pressed:
            print("[touch] down at %d,%d" % (x, y))
        elif was_pressed and not pressed:
            print("[touch] up, last seen at %d,%d" % (last_xy[0], last_xy[1]))
        if pressed:
            last_xy = (x, y)
        was_pressed = pressed
        g = gestures.update(pressed, x, y, now)
        if g:
            print("[touch] gesture:", g)
        if pressed or g:
            until = max(until, now + PAGE_IDLE_S)
        if g in ("left", "right"):
            page = logic.next_page(ui.page, g)
            if page != ui.page:
                ui.set_page(page)
                last_render = 0
                print("[ui] page:", page)
        elif g and g[0] == "tap" and ui.page == "settings":
            row = L.row_at(g[1], g[2])
            if row is not None:
                change_setting(ui, row)

        ui.tick()
        time.sleep(0.02)

    net.shutdown()


try:
    if wake == "heartbeat":
        heartbeat()
    elif wake != "motion" or motion_is_real():
        awake()
except Exception as e:  # noqa: BLE001 - always fall through to sleep
    print("[homeegg] error:", e)
    import traceback
    traceback.print_exception(e)
    time.sleep(2)
finally:
    hw.save_memory(mem)
    if settings_dirty:
        hw.save_settings(SET)
    hw.deep_sleep(pir, CFG["heartbeat_min"], bool(SET["touch_wake"]))
