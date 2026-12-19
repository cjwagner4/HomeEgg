'use strict';

const fs = require('node:fs');
const path = require('node:path');
const mqtt = require('mqtt');

const { RelayProcess } = require('./relay');
const { PuckAccessory } = require('./puck');

const PLUGIN_NAME = 'homebridge-homeegg';
const PLATFORM_NAME = 'HomeEgg';

function normalize(raw, storagePath) {
  const c = raw || {};
  const mq = c.mqtt || {};
  const relay = c.relay || {};
  const dataDir = path.join(storagePath, 'homeegg');
  return {
    name: c.name || 'HomeEgg',
    prefix: (c.topicPrefix || 'homeegg').replace(/\/+$/, ''),
    mqtt: {
      host: mq.host || 'localhost',
      port: Number(mq.port) || 1883,
      username: mq.username || 'homeegg',
      password: mq.password || '',
    },
    relay: {
      mode: ['run', 'demo', 'off'].includes(relay.mode) ? relay.mode : 'off',
      python: relay.python || '/opt/homeegg/venv/bin/python',
      script: relay.script || '/opt/homeegg/relay/homeegg_relay.py',
      tokenFile: relay.tokenFile || path.join(dataDir, 'simplisafe_token'),
      systemId: relay.systemId ? String(relay.systemId) : '',
      pollSeconds: Number(relay.pollSeconds) || 60,
      demoStep: Number(relay.demoStep) || 15,
    },
    dataDir,
    showRelayStatus: c.showRelayStatus !== false,
    motionResetSeconds: Number(c.motionResetSeconds) || 30,
    staleHours: Number(c.staleHours) || 13,
  };
}

function shellQuote(v) {
  return `'${String(v).replace(/'/g, `'\\''`)}'`;
}

class HomeEggPlatform {
  constructor(log, config, api) {
    this.log = log;
    this.api = api;
    this.config = normalize(config, api.user.storagePath());
    this.cached = new Map();   // UUID -> PlatformAccessory restored from cache
    this.pucks = new Map();    // puck id -> PuckAccessory
    this.hub = null;           // relay status accessory
    this.client = null;
    this.relay = null;
    this.relayOnline = null;
    this.timers = [];

    api.on('didFinishLaunching', () => this.start());
    api.on('shutdown', () => this.stop());
  }

  configureAccessory(accessory) {
    this.cached.set(accessory.UUID, accessory);
  }

  topics() {
    const p = this.config.prefix;
    return {
      state: `${p}/alarm/state`,
      relay: `${p}/relay/status`,
      cmd: `${p}/puck/cmd`,
      status: `${p}/puck/status`,
      statusById: `${p}/puck/+/status`,
    };
  }

  relayEnv() {
    const t = this.topics();
    const c = this.config;
    const env = {
      MQTT_HOST: c.mqtt.host,
      MQTT_PORT: String(c.mqtt.port),
      MQTT_USER: c.mqtt.username,
      MQTT_PASSWORD: c.mqtt.password,
      HOMEEGG_TOPIC_STATE: t.state,
      HOMEEGG_TOPIC_RELAY: t.relay,
      HOMEEGG_TOPIC_CMD: t.cmd,
      HOMEEGG_TOPIC_STATUS: t.status,
      SIMPLISAFE_TOKEN_FILE: c.relay.tokenFile,
      POLL_SECONDS: String(c.relay.pollSeconds),
    };
    if (c.relay.systemId) env.SIMPLISAFE_SYSTEM_ID = c.relay.systemId;
    return env;
  }

  /** The same settings as a file, so the one-time SimpliSafe login can be run by hand. */
  writeEnvFile() {
    const dir = this.config.dataDir;
    try {
      fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
      const body = Object.entries(this.relayEnv()).map(([k, v]) => `${k}=${shellQuote(v)}`).join('\n') + '\n';
      const file = path.join(dir, 'homeegg.env');
      fs.writeFileSync(file, body, { mode: 0o600 });
      fs.chmodSync(file, 0o600);
      return file;
    } catch (e) {
      this.log.warn(`Could not write ${dir}/homeegg.env: ${e.message}`);
      return null;
    }
  }

  loginCommand(envFile) {
    const r = this.config.relay;
    return `set -a; . ${envFile}; set +a; ${r.python} ${r.script} login`;
  }

  start() {
    const envFile = this.writeEnvFile();
    this.startRelay(envFile);
    this.connectMqtt();
    if (this.config.showRelayStatus) this.setupHub();
    else this.removeCached((a) => a.context.kind === 'hub');

    for (const acc of this.cached.values()) {
      if (acc.context.kind === 'puck' && !this.pucks.has(acc.context.id)) {
        this.pucks.set(acc.context.id, new PuckAccessory(this, acc, acc.context.id));
      }
    }
    this.timers.push(setInterval(() => {
      const now = Date.now();
      for (const p of this.pucks.values()) p.checkStale(now);
    }, 60_000));
  }

  startRelay(envFile) {
    const r = this.config.relay;
    if (r.mode === 'off') {
      this.log.info('Relay is off in the plugin settings (set it to Demo or Run to start it from Homebridge).');
      return;
    }
    if (r.mode === 'run' && !fs.existsSync(r.tokenFile)) {
      this.log.warn('SimpliSafe is not signed in yet. In the Homebridge terminal, run:');
      this.log.warn(`  ${envFile ? this.loginCommand(envFile) : '(could not write the settings file)'}`);
      this.log.warn('The relay starts by itself within a minute of signing in.');
      const wait = setInterval(() => {
        if (fs.existsSync(r.tokenFile)) {
          clearInterval(wait);
          this.log.info('SimpliSafe sign-in found.');
          this.relay = new RelayProcess(this.log, { ...r, env: this.relayEnv() }).start();
        }
      }, 30_000);
      this.timers.push(wait);
      return;
    }
    this.relay = new RelayProcess(this.log, { ...r, env: this.relayEnv() }).start();
  }

  connectMqtt() {
    const m = this.config.mqtt;
    const t = this.topics();
    const url = `mqtt://${m.host}:${m.port}`;
    this.client = mqtt.connect(url, {
      username: m.username || undefined,
      password: m.password || undefined,
      clientId: `homebridge-homeegg-${Math.random().toString(16).slice(2, 8)}`,
      reconnectPeriod: 5_000,
      connectTimeout: 10_000,
    });
    let warned = false;
    this.client.on('connect', () => {
      warned = false;
      this.log.info(`Connected to the MQTT broker at ${m.host}:${m.port}`);
      this.client.subscribe([t.state, t.relay, t.status, t.statusById], { qos: 0 });
    });
    this.client.on('error', (e) => {
      if (!warned) this.log.warn(`MQTT: ${e.message} (check the broker address and password in the plugin settings)`);
      warned = true;
    });
    this.client.on('message', (topic, payload, packet) => this.onMessage(topic, payload.toString(), !packet.retain));
  }

  onMessage(topic, text, live) {
    const t = this.topics();
    if (topic === t.relay) {
      this.setRelayOnline(text.trim() === 'online');
      return;
    }
    if (topic === t.state) {
      try {
        const s = JSON.parse(text);
        this.log.debug(`Alarm state: ${s.mode}${s.pending ? ' (arming)' : ''}${s.entry ? ' (entry)' : ''}${s.alarm ? ' (ALARM)' : ''}`);
      } catch { /* ignore */ }
      return;
    }
    const prefix = `${this.config.prefix}/puck/`;
    if (topic.startsWith(prefix) && topic.endsWith('/status')) {
      let status;
      try {
        status = JSON.parse(text);
      } catch {
        this.log.warn(`Ignoring a puck status that isn't JSON on ${topic}`);
        return;
      }
      if (!status || typeof status !== 'object') return;
      const middle = topic.slice(prefix.length, -'/status'.length);
      const id = String(middle || status.id || 'puck').replace(/[^A-Za-z0-9_-]/g, '') || 'puck';
      this.puck(id).update(status, live);
    }
  }

  puck(id) {
    let p = this.pucks.get(id);
    if (p) return p;
    const uuid = this.api.hap.uuid.generate(`homeegg-puck-${id}`);
    let acc = this.cached.get(uuid);
    if (!acc) {
      const name = id === 'puck' ? 'HomeEgg' : `HomeEgg ${id.slice(-4)}`;
      acc = new this.api.platformAccessory(name, uuid);
      acc.context.kind = 'puck';
      acc.context.id = id;
      this.api.registerPlatformAccessories(PLUGIN_NAME, PLATFORM_NAME, [acc]);
      this.cached.set(uuid, acc);
      this.log.info(`New puck found: ${name} (${id})`);
    }
    p = new PuckAccessory(this, acc, id);
    this.pucks.set(id, p);
    return p;
  }

  setupHub() {
    const { Service, Characteristic } = this.api.hap;
    const uuid = this.api.hap.uuid.generate('homeegg-hub');
    let acc = this.cached.get(uuid);
    if (!acc) {
      acc = new this.api.platformAccessory('HomeEgg Relay', uuid);
      acc.context.kind = 'hub';
      this.api.registerPlatformAccessories(PLUGIN_NAME, PLATFORM_NAME, [acc]);
      this.cached.set(uuid, acc);
    }
    acc.getService(Service.AccessoryInformation)
      .setCharacteristic(Characteristic.Manufacturer, 'HomeEgg')
      .setCharacteristic(Characteristic.Model, 'SimpliSafe relay')
      .setCharacteristic(Characteristic.SerialNumber, 'relay');
    // Contact sensor: "closed" while the relay is online, "open" when it is not,
    // so Apple Home can notify you if the link to SimpliSafe goes down.
    const svc = acc.getService(Service.ContactSensor) || acc.addService(Service.ContactSensor, 'Relay online');
    this.hub = { acc, svc };
    this.setRelayOnline(this.relayOnline === true);
  }

  setRelayOnline(online) {
    if (this.relayOnline !== online) this.log.info(`Relay is ${online ? 'online' : 'offline'}`);
    this.relayOnline = online;
    if (!this.hub) return;
    const C = this.api.hap.Characteristic;
    this.hub.svc.getCharacteristic(C.ContactSensorState).updateValue(
      online ? C.ContactSensorState.CONTACT_DETECTED : C.ContactSensorState.CONTACT_NOT_DETECTED,
    );
  }

  removeCached(match) {
    const gone = [...this.cached.values()].filter(match);
    if (!gone.length) return;
    this.api.unregisterPlatformAccessories(PLUGIN_NAME, PLATFORM_NAME, gone);
    for (const a of gone) this.cached.delete(a.UUID);
  }

  async stop() {
    for (const t of this.timers) clearInterval(t);
    this.timers = [];
    for (const p of this.pucks.values()) p.destroy();
    if (this.client) this.client.end(true);
    if (this.relay) await this.relay.stop();
  }
}

module.exports = { HomeEggPlatform, PLUGIN_NAME, PLATFORM_NAME, normalize };
