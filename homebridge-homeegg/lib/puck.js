'use strict';

// One HomeEgg puck in HomeKit: a battery and a motion sensor.

class PuckAccessory {
  constructor(platform, accessory, id) {
    this.platform = platform;
    this.accessory = accessory;
    this.id = id;
    this.lastSeen = accessory.context.lastSeen || 0;
    this.motionTimer = null;

    const { Service, Characteristic } = platform.api.hap;
    this.C = Characteristic;

    accessory.getService(Service.AccessoryInformation)
      .setCharacteristic(Characteristic.Manufacturer, 'HomeEgg')
      .setCharacteristic(Characteristic.Model, 'Door puck')
      .setCharacteristic(Characteristic.SerialNumber, id);

    this.battery = accessory.getService(Service.Battery) || accessory.addService(Service.Battery, 'Battery');
    this.motion = accessory.getService(Service.MotionSensor) || accessory.addService(Service.MotionSensor, 'Motion');

    this.battery.getCharacteristic(Characteristic.ChargingState)
      .updateValue(Characteristic.ChargingState.NOT_CHARGING);
    this.motion.getCharacteristic(Characteristic.MotionDetected).updateValue(false);
    this.checkStale(Date.now());
  }

  /** A message from homeegg/puck/status. live = false for retained (old) messages. */
  update(status, live) {
    const C = this.C;
    this.lastSeen = Date.now();
    this.accessory.context.lastSeen = this.lastSeen;

    const pct = Number(status.battery_pct);
    if (Number.isFinite(pct) && pct >= 0) {
      this.battery.getCharacteristic(C.BatteryLevel).updateValue(Math.max(0, Math.min(100, Math.round(pct))));
      this.battery.getCharacteristic(C.ChargingState).updateValue(C.ChargingState.NOT_CHARGING);
    } else {
      // No battery detected: the puck is running on USB power.
      this.battery.getCharacteristic(C.ChargingState).updateValue(C.ChargingState.NOT_CHARGEABLE);
    }
    this.battery.getCharacteristic(C.StatusLowBattery).updateValue(
      status.low_battery ? C.StatusLowBattery.BATTERY_LEVEL_LOW : C.StatusLowBattery.BATTERY_LEVEL_NORMAL,
    );
    if (status.fw) {
      this.accessory.getService(this.platform.api.hap.Service.AccessoryInformation)
        .getCharacteristic(C.FirmwareRevision).updateValue(String(status.fw));
    }

    if (live && status.wake === 'motion') this.triggerMotion();
    this.checkStale(this.lastSeen);
  }

  triggerMotion() {
    const C = this.C;
    this.motion.getCharacteristic(C.MotionDetected).updateValue(true);
    if (this.motionTimer) clearTimeout(this.motionTimer);
    this.motionTimer = setTimeout(() => {
      this.motionTimer = null;
      this.motion.getCharacteristic(C.MotionDetected).updateValue(false);
    }, this.platform.config.motionResetSeconds * 1000);
  }

  /** Marks the motion sensor inactive if the puck hasn't reported for a long time. */
  checkStale(now) {
    const C = this.C;
    const fresh = this.lastSeen > 0 && now - this.lastSeen < this.platform.config.staleHours * 3_600_000;
    this.motion.getCharacteristic(C.StatusActive).updateValue(fresh);
    this.motion.getCharacteristic(C.StatusFault).updateValue(
      fresh ? C.StatusFault.NO_FAULT : C.StatusFault.GENERAL_FAULT,
    );
    return fresh;
  }

  destroy() {
    if (this.motionTimer) clearTimeout(this.motionTimer);
  }
}

module.exports = { PuckAccessory };
