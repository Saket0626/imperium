// Fake chrome/events/timers only. Not Chrome, MV3 lifetime, native host or page evidence.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createWorker, HOST, POLL_MS } from './worker.mjs';

const SESSION = 'abcdef12-2222-4333-8444-555555555555';
const id = (n) => `aaaaaaaa-bbbb-4ccc-8ddd-${String(n).padStart(12, '0')}`;
const HELLO = { type: 'hello', version: 1, session: SESSION, capabilities: ['navigate.doordash-home'],
  reads: false, screen: false, accounts: false };
const IDLE = { type: 'idle', session: SESSION };
const nav = (n) => ({ type: 'navigate', session: SESSION, id: id(n), url: 'https://www.doordash.com/' });
const receipt = (n) => ({ type: 'receipt', session: SESSION, id: id(n), status: 'extension-reported-opened' });
const flush = () => new Promise((resolve) => setImmediate(resolve));

function event() {
  const listeners = [];
  return { listeners, addListener: (fn) => listeners.push(fn), fire: (...args) => listeners.forEach((fn) => fn(...args)) };
}

function fakeChrome({ connectThrows = false, tab = () => Promise.resolve({ id: 42 }) } = {}) {
  const ports = [], tabs = [], badges = [];
  const chrome = {
    action: { onClicked: event(), setBadgeText: ({ text }) => { badges.push(text); return Promise.resolve(); } },
    runtime: {
      lastError: undefined,
      connectNative(name) {
        if (connectThrows) throw new Error('blocked');
        const port = { name, posted: [], disconnected: false, onMessage: event(), onDisconnect: event(),
          postMessage(message) { if (port.disconnected) throw new Error('Attempting to use a disconnected port'); port.posted.push(structuredClone(message)); },
          disconnect() { port.disconnected = true; } };
        ports.push(port);
        return port;
      },
    },
    tabs: { create(args) { tabs.push(structuredClone(args)); return tab(); } },
  };
  return { chrome, ports, tabs, badges };
}

function timers() {
  const pending = [];
  return {
    pending,
    schedule: (fn, ms) => { const handle = { fn, ms, cancelled: false, ran: false }; pending.push(handle); return handle; },
    cancel: (handle) => { handle.cancelled = true; },
    live: () => pending.filter((h) => !h.cancelled && !h.ran),
    tick() { const due = pending.filter((h) => !h.cancelled && !h.ran); due.forEach((h) => { h.ran = true; h.fn(); }); return due.length; },
  };
}

function setup(options) {
  const fake = fakeChrome(options), clock = timers();
  const worker = createWorker({ chrome: fake.chrome, schedule: clock.schedule, cancel: clock.cancel });
  worker.install();
  const click = () => fake.chrome.action.onClicked.fire({ id: 1 });
  const port = () => fake.ports.at(-1);
  const reply = (message, which = port()) => which.onMessage.fire(structuredClone(message));
  return { ...fake, clock, worker, click, port, reply };
}

async function toReady(h) {
  h.click();
  h.reply(HELLO);
  assert.equal(h.worker.status().controller.state, 'ready');
}

test('install registers one click listener and never connects by itself', async () => {
  const h = setup();
  assert.equal(h.chrome.action.onClicked.listeners.length, 1);
  assert.equal(h.ports.length, 0);
  assert.throws(() => h.worker.install(), /worker-installed/);
  await flush();
  assert.equal(h.ports.length, 0);
  assert.equal(h.clock.pending.length, 0);
});

test('click connects to the fixed host and sends hello; ready schedules exactly one bounded poll', async () => {
  const h = setup();
  h.click();
  assert.equal(h.port().name, HOST);
  assert.deepEqual(h.port().posted, [{ type: 'hello', version: 1 }]);
  assert.equal(h.badges.at(-1), '…');
  h.reply(HELLO);
  assert.equal(h.badges.at(-1), 'ON');
  assert.equal(h.clock.live().length, 1);
  assert.equal(h.clock.live()[0].ms, POLL_MS);
  assert.equal(POLL_MS, 1000);
});

test('idle polls never create tabs and keep at most one timer', async () => {
  const h = setup();
  await toReady(h);
  for (let i = 0; i < 3; i += 1) {
    assert.equal(h.clock.tick(), 1);
    assert.deepEqual(h.port().posted.at(-1), { type: 'poll', session: SESSION });
    assert.equal(h.clock.live().length, 0);
    h.reply(IDLE);
    assert.equal(h.clock.live().length, 1);
  }
  assert.equal(h.tabs.length, 0);
});

test('host navigate opens only the fixed tab once, reports result, then resumes polling after receipt', async () => {
  const h = setup();
  await toReady(h);
  h.clock.tick();
  h.reply(nav(1));
  assert.deepEqual(h.tabs, [{ url: 'https://www.doordash.com/', active: true }]);
  assert.equal(h.clock.live().length, 0);
  await flush();
  assert.deepEqual(h.port().posted.at(-1), { type: 'result', session: SESSION, id: id(1), status: 'opened', tab_id: 42 });
  h.reply(receipt(1));
  assert.equal(h.clock.live().length, 1);
  const [op] = h.worker.status().controller.operations;
  assert.deepEqual([op.receipt, op.page], ['extension-reported-opened', 'not-observed']);
});

test('no tab without a solicited host navigate: unsolicited or malformed messages tear down', async () => {
  for (const message of [nav(1), { ...nav(1), url: 'https://evil.test/' }, { type: 'navigate' }, 'x']) {
    const h = setup();
    await toReady(h);
    h.reply(message);          // not awaiting a poll reply, or malformed
    assert.equal(h.tabs.length, 0, JSON.stringify(message));
    assert.deepEqual([h.worker.status().connected, h.port().disconnected, h.badges.at(-1)], [false, true, 'ERR']);
    assert.equal(h.clock.live().length, 0);
  }
});

test('second click disconnects, cancels the timer and ignores late messages and timer callbacks', async () => {
  const h = setup();
  await toReady(h);
  const old = h.port();
  const [timer] = h.clock.live();
  h.click();
  assert.deepEqual([old.disconnected, timer.cancelled, h.badges.at(-1), h.worker.status().connected], [true, true, '', false]);
  timer.fn();                // a timer that fires anyway does nothing
  h.reply(nav(1), old);      // late message from the old port is ignored
  assert.equal(h.tabs.length, 0);
  assert.equal(old.posted.filter((m) => m.type === 'poll').length, 0);
});

test('disconnect while tabs.create is pending: late tab never reported, outcome unknown, no retry', async () => {
  let resolveTab;
  const h = setup({ tab: () => new Promise((resolve) => { resolveTab = resolve; }) });
  await toReady(h);
  h.clock.tick();
  h.reply(nav(1));
  h.port().onDisconnect.fire();
  resolveTab({ id: 9 });
  await flush();
  assert.equal(h.port().posted.filter((m) => m.type === 'result').length, 0);
  assert.equal(h.worker.status().controller.operations[0].status, 'outcome-unknown');
  assert.equal(h.ports.length, 1);
  assert.equal(h.badges.at(-1), 'ERR');
});

test('unregistered host: disconnect before hello shows setup badge and never retries', async () => {
  const h = setup();
  h.click();
  h.chrome.runtime.lastError = { message: 'Specified native messaging host not found.' };
  h.port().onDisconnect.fire();
  await flush();
  assert.equal(h.clock.tick(), 0);
  assert.deepEqual([h.ports.length, h.badges.at(-1), h.worker.status().connected], [1, 'SET', false]);
});

test('connectNative throwing shows error and creates nothing', async () => {
  const h = setup({ connectThrows: true });
  h.click();
  await flush();
  assert.deepEqual([h.ports.length, h.badges.at(-1), h.worker.status().connected, h.clock.pending.length], [0, 'ERR', false, 0]);
});

test('manual reconnect uses a fresh port; a replayed id is still refused without a tab', async () => {
  const h = setup();
  await toReady(h);
  h.clock.tick(); h.reply(nav(1)); await flush(); h.reply(receipt(1));
  h.click();                 // disconnect
  await toReady(h);          // manual reconnect
  assert.equal(h.ports.length, 2);
  h.clock.tick();
  h.reply(nav(1));
  assert.equal(h.tabs.length, 1);
  assert.equal(h.worker.status().connected, false);
});

test('send failure on a dead port tears down without retry', async () => {
  const h = setup();
  await toReady(h);
  h.port().disconnected = true;   // port died without an onDisconnect event yet
  h.clock.tick();
  assert.deepEqual([h.worker.status().connected, h.badges.at(-1), h.clock.live().length], [false, 'ERR', 0]);
  assert.equal(h.ports.length, 1);
});

test('controller halt from an invalid tab report tears the connection down', async () => {
  const h = setup({ tab: () => Promise.resolve({ id: -1 }) });
  await toReady(h);
  h.clock.tick();
  h.reply(nav(1));
  await flush();
  assert.deepEqual([h.worker.status().connected, h.port().disconnected, h.badges.at(-1)], [false, true, 'ERR']);
  assert.equal(h.port().posted.filter((m) => m.type === 'result').length, 0);
});

test('manifest requests only nativeMessaging with an action and a module worker', () => {
  const manifest = JSON.parse(readFileSync(new globalThis.URL('./manifest.json', import.meta.url), 'utf8'));
  assert.equal(manifest.manifest_version, 3);
  assert.deepEqual(manifest.permissions, ['nativeMessaging']);
  assert.deepEqual(manifest.background, { service_worker: 'worker.mjs', type: 'module' });
  assert.ok(manifest.action && !('default_popup' in manifest.action));
  for (const key of ['host_permissions', 'optional_permissions', 'optional_host_permissions', 'content_scripts',
    'externally_connectable', 'web_accessible_resources', 'key', 'update_url', 'oauth2']) {
    assert.ok(!(key in manifest), key);
  }
});

test('worker source has no logging, page access, storage or external messaging', () => {
  const source = readFileSync(new globalThis.URL('./worker.mjs', import.meta.url), 'utf8')
    .split('\n').map((line) => line.replace(/\/\/.*$/, '')).join('\n');
  for (const forbidden of ['console.', 'fetch(', 'scripting', 'tabs.update', 'tabs.query', 'executeScript',
    'onMessageExternal', 'onConnectExternal', 'storage', 'onInstalled', 'onStartup', 'XMLHttpRequest', 'WebSocket']) {
    assert.ok(!source.includes(forbidden), forbidden);
  }
});
