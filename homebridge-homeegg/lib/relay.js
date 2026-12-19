'use strict';

// Starts the Python relay (relay/homeegg_relay.py) as a child of Homebridge,
// forwards its log lines, and restarts it with backoff if it stops.

const { spawn } = require('node:child_process');
const readline = require('node:readline');

const MIN_BACKOFF_MS = 5_000;
const MAX_BACKOFF_MS = 5 * 60_000;
const HEALTHY_AFTER_MS = 10 * 60_000;

class RelayProcess {
  /**
   * @param {object} log Homebridge logger
   * @param {object} opts { python, script, mode: 'run'|'demo', demoStep, env }
   */
  constructor(log, opts) {
    this.log = log;
    this.opts = opts;
    this.child = null;
    this.stopping = false;
    this.backoff = MIN_BACKOFF_MS;
    this.timer = null;
    this.startedAt = 0;
  }

  args() {
    const a = ['-u', this.opts.script, this.opts.mode === 'demo' ? 'demo' : 'run'];
    if (this.opts.mode === 'demo') a.push('--step', String(this.opts.demoStep || 15));
    return a;
  }

  start() {
    this.stopping = false;
    this._spawn();
    return this;
  }

  _spawn() {
    this.timer = null;
    const { python } = this.opts;
    this.log.info(`[relay] starting (${this.opts.mode} mode)`);
    this.startedAt = Date.now();
    let child;
    try {
      child = spawn(python, this.args(), {
        env: { ...process.env, ...this.opts.env },
        stdio: ['ignore', 'pipe', 'pipe'],
      });
    } catch (e) {
      this.log.error(`[relay] could not start ${python}: ${e.message}`);
      this._scheduleRestart();
      return;
    }
    this.child = child;
    for (const stream of [child.stdout, child.stderr]) {
      readline.createInterface({ input: stream }).on('line', (line) => this._logLine(line));
    }
    child.on('error', (e) => {
      this.log.error(`[relay] could not start ${python}: ${e.message}. Is the relay installed (see the plugin README)?`);
    });
    child.on('exit', (code, signal) => {
      this.child = null;
      if (this.stopping) return;
      this.log.warn(`[relay] stopped (${signal || `exit code ${code}`})`);
      if (Date.now() - this.startedAt > HEALTHY_AFTER_MS) this.backoff = MIN_BACKOFF_MS;
      this._scheduleRestart();
    });
  }

  _logLine(line) {
    // Python log format: "2026-12-19 15:40:01,123 INFO message"
    const text = line.replace(/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+ /, '');
    if (!text.trim()) return;
    if (/^(ERROR|CRITICAL)\b/.test(text) || text.startsWith('Traceback')) this.log.error(`[relay] ${text}`);
    else if (/^WARNING\b/.test(text)) this.log.warn(`[relay] ${text}`);
    else this.log.info(`[relay] ${text.replace(/^INFO /, '')}`);
  }

  _scheduleRestart() {
    if (this.stopping || this.timer) return;
    const wait = this.backoff;
    this.backoff = Math.min(this.backoff * 2, MAX_BACKOFF_MS);
    this.log.info(`[relay] restarting in ${Math.round(wait / 1000)} s`);
    this.timer = setTimeout(() => this._spawn(), wait);
  }

  get running() {
    return this.child !== null;
  }

  stop() {
    this.stopping = true;
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    const child = this.child;
    if (!child) return Promise.resolve();
    return new Promise((resolve) => {
      const kill = setTimeout(() => child.kill('SIGKILL'), 5_000);
      child.once('exit', () => {
        clearTimeout(kill);
        resolve();
      });
      child.kill('SIGTERM');
    });
  }
}

module.exports = { RelayProcess };
