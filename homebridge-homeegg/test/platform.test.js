'use strict';

// End-to-end test: a local MQTT broker (aedes), the plugin with a stand-in
// Homebridge API (real HAP types), and the real Python relay in demo mode.
// Set HOMEEGG_TEST_PYTHON to a Python that has paho-mqtt installed.

const test = require('node:test');
const assert = require('node:assert');
const net = require('node:net');
const os = require('node:os');
const fs = require('node:fs');
const path = require('node:path');
const { EventEmitter } = require('node:events');
const hap = require('hap-nodejs');
const mqtt = require('mqtt');
const { createBroker } = require('aedes');

const { HomeEggPlatform } = require('../lib/platform');

const REPO = path.resolve(__dirname, '..', '..');
const PYTHON = process.env.HOMEEGG_TEST_PYTHON || 'python3';

class FakeAccessory {
  constructor(name, uuid) {
    this.displayName = name;
    this.UUID = uuid;
    this.context = {};
    this.services = [new hap.Service.AccessoryInformation()];
  }
  getService(type) {
    return this.services.find((s) => s.UUID === type.UUID);
  }
  addService(type, name) {
    const s = new type(name);
    this.services.push(s);
    return s;
  }
}

function fakeApi(storage) {
  const api = new EventEmitter();
  api.hap = hap;
  api.platformAccessory = FakeAccessory;
  api.user = { storagePath: () => storage };
  api.registered = [];
  api.registerPlatformAccessories = (_p, _n, accs) => api.registered.push(...accs);
  api.unregisterPlatformAccessories = () => {};
  return api;
}

const lines = [];
const log = Object.assign((...a) => lines.push(a.join(' ')), {
  info: (m) => lines.push(`I ${m}`),
  warn: (m) => lines.push(`W ${m}`),
  error: (m) => lines.push(`E ${m}`),
  debug: () => {},
});

const until = async (fn, ms = 15_000) => {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    const v = fn();
    if (v) return v;
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error(`timed out; log:\n${lines.join('\n')}`);
};

test('plugin runs the relay, tracks relay status, and exposes pucks', async () => {
  const broker = await createBroker();
  const server = net.createServer(broker.handle);
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const port = server.address().port;
  const storage = fs.mkdtempSync(path.join(os.tmpdir(), 'hb-'));

  const api = fakeApi(storage);
  const platform = new HomeEggPlatform(log, {
    platform: 'HomeEgg',
    mqtt: { host: '127.0.0.1', port, username: 'homeegg', password: "pa'ss" },
    relay: { mode: 'demo', demoStep: 3, python: PYTHON, script: path.join(REPO, 'relay', 'homeegg_relay.py') },
    motionResetSeconds: 1,
  }, api);
  api.emit('didFinishLaunching');

  try {
    // Settings file for the manual SimpliSafe login, private and correctly quoted
    const envFile = path.join(storage, 'homeegg', 'homeegg.env');
    assert.match(fs.readFileSync(envFile, 'utf8'), /MQTT_PASSWORD='pa'\\''ss'/);
    assert.strictEqual(fs.statSync(envFile).mode & 0o777, 0o600);

    // Relay starts and announces itself; the hub sensor closes
    await until(() => platform.relayOnline === true);
    const C = hap.Characteristic;
    const hubState = () => platform.hub.svc.getCharacteristic(C.ContactSensorState).value;
    assert.strictEqual(hubState(), C.ContactSensorState.CONTACT_DETECTED);

    // A puck reports in
    const pub = mqtt.connect(`mqtt://127.0.0.1:${port}`);
    await new Promise((r) => pub.on('connect', r));
    pub.publish('homeegg/puck/status', JSON.stringify({
      id: 'A1B2C3', battery_pct: 72, low_battery: false, wake: 'motion', fw: '0.2.0', ts: 1,
    }));
    const puck = await until(() => platform.pucks.get('A1B2C3'));
    assert.strictEqual(puck.battery.getCharacteristic(C.BatteryLevel).value, 72);
    assert.strictEqual(puck.motion.getCharacteristic(C.MotionDetected).value, true);
    assert.strictEqual(puck.motion.getCharacteristic(C.StatusActive).value, true);
    await until(() => puck.motion.getCharacteristic(C.MotionDetected).value === false, 3000);

    // Retained (old) messages update the battery but never fire motion
    platform.onMessage('homeegg/puck/status', JSON.stringify({ id: 'A1B2C3', battery_pct: 12, low_battery: true, wake: 'motion' }), false);
    assert.strictEqual(puck.battery.getCharacteristic(C.BatteryLevel).value, 12);
    assert.strictEqual(puck.battery.getCharacteristic(C.StatusLowBattery).value, C.StatusLowBattery.BATTERY_LEVEL_LOW);
    assert.strictEqual(puck.motion.getCharacteristic(C.MotionDetected).value, false);

    // No battery (USB power) does not report 0%
    platform.onMessage('homeegg/puck/status', JSON.stringify({ id: 'A1B2C3', battery_pct: -1 }), true);
    assert.strictEqual(puck.battery.getCharacteristic(C.BatteryLevel).value, 12);
    assert.strictEqual(puck.battery.getCharacteristic(C.ChargingState).value, C.ChargingState.NOT_CHARGEABLE);

    // Stale pucks show as not responding
    puck.lastSeen = Date.now() - 14 * 3_600_000;
    puck.checkStale(Date.now());
    assert.strictEqual(puck.motion.getCharacteristic(C.StatusActive).value, false);

    // Relay death: the broker's last will flips the hub sensor open, then the plugin restarts it
    process.kill(platform.relay.child.pid, 'SIGKILL');
    await until(() => platform.relayOnline === false);
    assert.strictEqual(hubState(), C.ContactSensorState.CONTACT_NOT_DETECTED);
    await until(() => platform.relayOnline === true, 20_000);

    pub.end(true);
  } finally {
    await platform.stop();
    server.close();
    broker.close();
  }
  assert.ok(lines.some((l) => l.includes('[relay]')), 'relay log lines are forwarded');
});

test('run mode without a SimpliSafe sign-in explains how to log in', async () => {
  const storage = fs.mkdtempSync(path.join(os.tmpdir(), 'hb-'));
  const api = fakeApi(storage);
  lines.length = 0;
  const platform = new HomeEggPlatform(log, { mqtt: { port: 1 }, relay: { mode: 'run' } }, api);
  platform.connectMqtt = () => {};
  api.emit('didFinishLaunching');
  await platform.stop();
  assert.ok(lines.some((l) => l.includes('not signed in')));
  assert.ok(lines.some((l) => l.includes('homeegg_relay.py login')));
  assert.strictEqual(platform.relay, null);
});
