"""Wi-Fi, clock sync and MQTT for the puck."""

import json
import time
import rtc
import socketpool
import wifi
import adafruit_ntp
import adafruit_minimqtt.adafruit_minimqtt as MQTT

from homeegg import logic


class Net:
    def __init__(self, cfg, idle=None):
        self.cfg = cfg
        self._idle = idle
        self.pool = None
        self.mqtt = None
        self.state = None            # last AlarmState received this wake
        self.relay_online = None     # None = no news yet
        self.ota_requested = False
        self.changed = False

    def _wait(self):
        if self._idle:
            self._idle()
        time.sleep(0.02)

    # ---- Wi-Fi ----
    def connect_wifi(self, timeout_s=8):
        # With CIRCUITPY_WIFI_SSID in settings.toml, CircuitPython connects at boot.
        if not wifi.radio.connected:
            try:
                wifi.radio.connect(self.cfg["wifi_ssid"], self.cfg["wifi_password"], timeout=timeout_s)
            except (ConnectionError, OSError) as e:
                print("[wifi] connect failed:", e)
                return False
        self.pool = socketpool.SocketPool(wifi.radio)
        print("[wifi] connected, %d dBm" % (wifi.radio.ap_info.rssi if wifi.radio.ap_info else 0))
        return True

    @property
    def rssi(self):
        try:
            return wifi.radio.ap_info.rssi
        except AttributeError:
            return 0

    @property
    def ssid(self):
        try:
            return wifi.radio.ap_info.ssid
        except AttributeError:
            return "-"

    @property
    def mqtt_ok(self):
        return self.mqtt is not None

    @property
    def ip(self):
        return str(wifi.radio.ipv4_address) if wifi.radio.connected else "-"

    # ---- clock ----
    def sync_time_if_needed(self, mem):
        """The clock keeps running through deep sleep, so a daily sync is enough."""
        now = time.time()
        if now >= logic.CLOCK_VALID and now - mem.get("ntp", 0) < 86400:
            return
        try:
            ntp = adafruit_ntp.NTP(self.pool, tz_offset=0, socket_timeout=3)
            rtc.RTC().datetime = ntp.datetime
            mem["ntp"] = time.time()
            print("[time] synced")
        except (OSError, ArithmeticError) as e:
            print("[time] sync failed:", e)

    # ---- MQTT ----
    def connect_mqtt(self):
        c = self.cfg
        self.mqtt = MQTT.MQTT(
            broker=c["mqtt_host"], port=c["mqtt_port"],
            username=c["mqtt_user"] or None, password=c["mqtt_password"] or None,
            socket_pool=self.pool, client_id="homeegg-puck",
            keep_alive=30, socket_timeout=0.1, recv_timeout=5,
        )
        self.mqtt.on_message = self._on_message
        try:
            self.mqtt.connect()
            self.mqtt.subscribe([(c["topic_state"], 0), (c["topic_relay"], 0), (c["topic_cmd"], 0)])
            return True
        except (MQTT.MMQTTException, OSError) as e:
            print("[mqtt] connect failed:", e)
            self.mqtt = None
            return False

    def _on_message(self, _client, topic, message):
        c = self.cfg
        if topic == c["topic_state"]:
            s = logic.AlarmState.from_json(message)
            if s is None:
                print("[mqtt] bad state message ignored")
                return
            self.state = s
            self.changed = True
        elif topic == c["topic_relay"]:
            self.relay_online = message == "online"
            self.changed = True
        elif topic == c["topic_cmd"]:
            self.ota_requested = message == "ota"

    def wait_for_state(self, timeout_s=2.5):
        """Retained messages arrive right after subscribing."""
        t0 = time.monotonic()
        got_at = None
        while time.monotonic() - t0 < timeout_s:
            self.loop()
            if self.state is not None and got_at is None:
                got_at = time.monotonic()
            if got_at is not None and (self.relay_online is not None or time.monotonic() - got_at > 0.3):
                break
            self._wait()

    def loop(self):
        if self.mqtt is None:
            return
        try:
            self.mqtt.loop(timeout=0.1)
        except (MQTT.MMQTTException, OSError) as e:
            print("[mqtt] loop error:", e)
            self.mqtt = None

    def take_changed(self):
        r = self.changed
        self.changed = False
        return r

    def publish_status(self, status):
        if self.mqtt is None:
            return
        try:
            self.mqtt.publish(self.cfg["topic_status"], json.dumps(status), retain=True)
        except (MQTT.MMQTTException, OSError) as e:
            print("[mqtt] publish failed:", e)

    def clear_cmd(self):
        """An empty retained message deletes the retained "ota" command."""
        if self.mqtt is not None:
            try:
                self.mqtt.publish(self.cfg["topic_cmd"], "", retain=True)
            except (MQTT.MMQTTException, OSError):
                pass
        self.ota_requested = False

    def shutdown(self):
        if self.mqtt is not None:
            try:
                self.mqtt.disconnect()
            except (MQTT.MMQTTException, OSError):
                pass
            self.mqtt = None
