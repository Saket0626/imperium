// Simulated controller tests (node:test). Fake send/createTab only: this is not
// browser, extension, native-host or page evidence.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createController, URL, CAPABILITY, ID_LIMIT } from './controller.mjs';

const SESSION = 'abcdef12-2222-4333-8444-555555555555';
const OTHER = '99999999-2222-4333-8444-555555555555';
const id = (n) => `aaaaaaaa-bbbb-4ccc-8ddd-${String(n).padStart(12, '0')}`;
const hello = (extra = {}) => ({ type: 'hello', version: 1, session: SESSION,
  capabilities: [CAPABILITY], reads: false, screen: false, accounts: false, ...extra });
const navigate = (n, extra = {}) => ({ type: 'navigate', session: SESSION, id: id(n), url: URL, ...extra });
const receipt = (n, status = 'extension-reported-opened', extra = {}) =>
  ({ type: 'receipt', session: SESSION, id: id(n), status, ...extra });
const flush = () => new Promise((resolve) => setImmediate(resolve));

function deferred() {
  let resolve, reject;
  const promise = new Promise((a, b) => { resolve = a; reject = b; });
  return { promise, resolve, reject };
}

function harness({ tab = () => Promise.resolve({ id: 7 }), send } = {}) {
  const sent = [], tabs = [], reports = [];
  const controller = createController({
    send: send || ((message) => { sent.push(structuredClone(message)); }),
    createTab: (args) => { tabs.push({ args, status: controller.status() }); return tab(args); },
    report: (op) => reports.push(op),
  });
  return { controller, sent, tabs, reports };
}

function ready(h) {
  assert.deepEqual(h.controller.start(), { ok: true });
  assert.deepEqual(h.controller.receive(hello()), { ok: true });
  assert.equal(h.controller.status().state, 'ready');
}

async function cycle(h, n) {
  assert.deepEqual(h.controller.poll(), { ok: true });
  assert.deepEqual(h.controller.receive(navigate(n)), { ok: true });
  await flush();
  assert.deepEqual(h.controller.receive(receipt(n)), { ok: true });
}

test('happy path sends exact wire messages and records only claims', async () => {
  const h = harness();
  ready(h);
  await cycle(h, 1);
  assert.deepEqual(h.sent, [
    { type: 'hello', version: 1 },
    { type: 'poll', session: SESSION },
    { type: 'result', session: SESSION, id: id(1), status: 'opened', tab_id: 7 },
  ]);
  assert.deepEqual(h.tabs.map((t) => t.args), [{ url: 'https://www.doordash.com/', active: true }]);
  const [op] = h.controller.status().operations;
  assert.deepEqual(op, { id: id(1), url: URL, status: 'reported-opened', tab_id: 7,
    receipt: 'extension-reported-opened', page: 'not-observed', authority: 'public-navigation-only' });
  assert.equal(h.controller.status().state, 'ready');
});

test('id is recorded before createTab is awaited', async () => {
  const h = harness();
  ready(h);
  h.controller.poll();
  h.controller.receive(navigate(1));
  const seen = h.tabs[0].status;
  assert.equal(seen.state, 'awaiting-tab');
  assert.deepEqual(seen.operations.map((o) => [o.id, o.status]), [[id(1), 'tab-pending']]);
});

test('idle returns to ready without creating a tab', () => {
  const h = harness();
  ready(h);
  h.controller.poll();
  assert.deepEqual(h.controller.receive({ type: 'idle', session: SESSION }), { ok: true });
  assert.equal(h.tabs.length, 0);
  assert.equal(h.controller.status().state, 'ready');
});

test('createTab rejection or synchronous throw reports failed once, never retries', async () => {
  for (const tab of [() => Promise.reject(new Error('x')), () => { throw new Error('sync'); }]) {
    const h = harness({ tab });
    ready(h);
    h.controller.poll();
    h.controller.receive(navigate(1));
    await flush();
    assert.deepEqual(h.sent.at(-1), { type: 'result', session: SESSION, id: id(1), status: 'failed', tab_id: null });
    assert.equal(h.tabs.length, 1);
    assert.deepEqual(h.controller.receive(receipt(1, 'extension-reported-failed')), { ok: true });
    h.controller.poll();
    assert.equal(h.controller.receive(navigate(1)).reason, 'duplicate-id');
    assert.equal(h.tabs.length, 1);
  }
});

test('hello reply schema is closed and fails closed', () => {
  const getter = hello();
  Object.defineProperty(getter, 'reads', { get: () => false, enumerable: true });
  const bad = [
    hello({ extra: 1 }), hello({ version: '1' }), hello({ version: 2 }), hello({ version: true }),
    hello({ session: SESSION.toUpperCase() }), hello({ session: 'not-a-uuid' }), hello({ session: 1 }),
    hello({ capabilities: [CAPABILITY, 'read.page'] }), hello({ capabilities: ['navigate.any'] }),
    hello({ capabilities: CAPABILITY }), hello({ reads: true }), hello({ screen: 'false' }),
    hello({ accounts: 0 }), getter, Object.assign(Object.create({ inherited: 1 }), hello()),
    [hello()], null, 'hello', { type: 'hello', version: 1 },
  ];
  for (const message of bad) {
    const h = harness();
    h.controller.start();
    assert.deepEqual(h.controller.receive(message), { ok: false, reason: 'bad-hello' }, JSON.stringify(message));
    assert.equal(h.controller.status().state, 'stopped');
    assert.equal(h.controller.poll().reason, 'not-ready');
    assert.equal(h.sent.length, 1);
  }
});

test('poll replies with wrong session, url, id or shape never create a tab', () => {
  const bad = [
    navigate(1, { session: OTHER }), navigate(1, { url: 'https://www.doordash.com' }),
    navigate(1, { url: 'http://www.doordash.com/' }), navigate(1, { url: 'https://evil.test/' }),
    navigate(1, { url: 'https://www.doordash.com/store/1' }), navigate(1, { id: 'x' }),
    navigate(1, { id: id(1).toUpperCase() }), navigate(1, { extra: true }), navigate(1, { type: 'NAVIGATE' }),
    { type: 'idle', session: OTHER }, { type: 'idle', session: SESSION, url: URL }, { type: 'idle' },
    receipt(1), { type: 'hello', version: 1 },
  ];
  for (const message of bad) {
    const h = harness();
    ready(h);
    h.controller.poll();
    assert.equal(h.controller.receive(message).reason, 'bad-poll-reply', JSON.stringify(message));
    assert.equal(h.tabs.length, 0);
    assert.equal(h.controller.status().state, 'stopped');
  }
});

test('duplicate ids are refused within a session and after restart', async () => {
  const h = harness();
  ready(h);
  await cycle(h, 1);
  h.controller.poll();
  assert.equal(h.controller.receive(navigate(1)).reason, 'duplicate-id');
  ready(h);
  h.controller.poll();
  assert.equal(h.controller.receive(navigate(1)).reason, 'duplicate-id');
  assert.equal(h.tabs.length, 1);
});

test('at most 64 ids per controller lifetime', async () => {
  const h = harness();
  ready(h);
  for (let n = 1; n <= ID_LIMIT; n += 1) await cycle(h, n);
  h.controller.poll();
  assert.equal(h.controller.receive(navigate(ID_LIMIT + 1)).reason, 'id-limit');
  assert.equal(h.tabs.length, ID_LIMIT);
  assert.equal(h.controller.status().seen, ID_LIMIT);
});

test('stop while createTab is pending: no ack, outcome unknown, late completion ignored', async () => {
  const pendingTab = deferred();
  const h = harness({ tab: () => pendingTab.promise });
  ready(h);
  h.controller.poll();
  h.controller.receive(navigate(1));
  h.controller.stop();
  assert.equal(h.controller.status().operations[0].status, 'outcome-unknown');
  ready(h);                           // new session before the old tab settles
  pendingTab.resolve({ id: 9 });
  await flush();
  assert.equal(h.sent.filter((m) => m.type === 'result').length, 0);
  const [op] = h.controller.status().operations;
  assert.deepEqual([op.status, op.tab_id, op.page], ['outcome-unknown', null, 'not-observed']);
  assert.equal(h.controller.status().state, 'ready');
});

test('stop while awaiting receipt records not-received and rejects late receipt', async () => {
  const h = harness();
  ready(h);
  h.controller.poll();
  h.controller.receive(navigate(1));
  await flush();
  h.controller.stop();
  assert.equal(h.controller.status().operations[0].receipt, 'not-received');
  assert.equal(h.controller.receive(receipt(1)).reason, 'stopped');
});

test('out-of-order messages fail closed', async () => {
  const pendingTab = deferred();
  const h = harness({ tab: () => pendingTab.promise });
  ready(h);
  assert.equal(h.controller.receive({ type: 'idle', session: SESSION }).reason, 'unexpected-message');
  ready(h);
  h.controller.poll();
  h.controller.receive(navigate(1));
  assert.equal(h.controller.receive(navigate(2)).reason, 'unexpected-message');
  pendingTab.resolve({ id: 3 });
  await flush();
  assert.equal(h.sent.filter((m) => m.type === 'result').length, 0);
  assert.equal(h.controller.status().operations[0].status, 'outcome-unknown');
  assert.equal(h.tabs.length, 1);
});

test('receipt must match session, pending id and closed status set', async () => {
  for (const message of [receipt(2), { ...receipt(1), session: OTHER }, receipt(1, 'opened'),
    receipt(1, 'success'), receipt(1, 'extension-reported-opened', { tab_id: 7 }), { type: 'receipt' }]) {
    const h = harness();
    ready(h);
    h.controller.poll();
    h.controller.receive(navigate(1));
    await flush();
    assert.equal(h.controller.receive(message).reason, 'bad-receipt', JSON.stringify(message));
    assert.equal(h.controller.status().operations[0].receipt, 'not-received');
  }
});

test('invalid tab reports are never acknowledged as opened', async () => {
  for (const value of [{ id: -1 }, { id: '3' }, {}, { id: 2 ** 31 }, { id: 1.5 }, null, undefined, 5]) {
    const h = harness({ tab: () => Promise.resolve(value) });
    ready(h);
    h.controller.poll();
    h.controller.receive(navigate(1));
    await flush();
    assert.equal(h.sent.filter((m) => m.type === 'result').length, 0, JSON.stringify(value));
    const status = h.controller.status();
    assert.deepEqual([status.state, status.lastError, status.operations[0].status], ['stopped', 'tab-report', 'outcome-unknown']);
  }
});

test('send failures stop the controller without retry', async () => {
  let calls = 0;
  const h = harness({ send: () => { calls += 1; if (calls === 2) throw new Error('down'); } });
  ready(h);
  assert.equal(h.controller.poll().reason, 'send-failed');
  assert.equal(h.controller.status().state, 'stopped');
  assert.equal(calls, 2);
  const async = harness({ send: () => Promise.reject(new Error('later')) });
  async.controller.start();
  await flush();
  assert.equal(async.controller.status().lastError, 'send-failed');
});

test('lifecycle guards, report isolation and snapshot immutability', async () => {
  const h = harness();
  assert.equal(h.controller.receive(hello()).reason, 'stopped');
  assert.equal(h.controller.poll().reason, 'not-ready');
  h.controller.start();
  assert.equal(h.controller.start().reason, 'not-stopped');
  h.controller.receive(hello());
  await cycle(h, 1);
  h.controller.status().operations[0].status = 'forged';
  h.reports[0].status = 'forged';
  assert.equal(h.controller.status().operations[0].status, 'reported-opened');
  const noisy = createController({ send() {}, createTab: () => Promise.resolve({ id: 1 }),
    report() { throw new Error('ui'); } });
  noisy.start(); noisy.receive(hello()); noisy.poll(); noisy.receive(navigate(1));
  await flush();
  assert.equal(noisy.status().state, 'awaiting-receipt');
  assert.throws(() => createController({ send() {} }), TypeError);
  assert.throws(() => createController({ send() {}, createTab() {}, report: 1 }), TypeError);
});

test('controller source uses no ambient browser, network, timer or module access', () => {
  // Comments may name what is absent; scan code only.
  const source = readFileSync(new globalThis.URL('./controller.mjs', import.meta.url), 'utf8')
    .split('\n').map((line) => line.replace(/\/\/.*$/, '')).join('\n');
  for (const forbidden of ['chrome.', 'browser.', 'fetch(', 'setTimeout', 'setInterval', 'XMLHttpRequest',
    'WebSocket', 'require(', 'import ', 'process.', 'globalThis']) {
    assert.ok(!source.includes(forbidden), forbidden);
  }
});

// Reentrancy: callbacks may stop/start the controller; an interrupted step must not resume.
function reentrant({ onReport = () => {}, tab = () => Promise.resolve({ id: 7 }), onSend = () => {} } = {}) {
  const sent = [], tabs = [];
  const box = {};
  box.c = createController({
    send: (message) => { sent.push(structuredClone(message)); return onSend(message, box.c); },
    createTab: (args) => { tabs.push(args); return tab(box.c); },
    report: (op) => onReport(op, box.c),
  });
  return { c: box.c, sent, tabs };
}
const results = (sent) => sent.filter((m) => m.type === 'result');
const toPoll = (c) => { c.start(); c.receive(hello()); c.poll(); };

test('stop from tab-pending report: createTab never called, op not-sent', async () => {
  const h = reentrant({ onReport: (op, c) => { if (op.status === 'tab-pending') c.stop(); } });
  toPoll(h.c);
  assert.equal(h.c.receive(navigate(1)).reason, 'interrupted');
  await flush();
  assert.equal(h.tabs.length, 0);
  assert.equal(results(h.sent).length, 0);
  assert.deepEqual([h.c.status().state, h.c.status().operations[0].status], ['stopped', 'not-sent']);
});

test('stop from reported-opened or reported-failed report: no result, receipt not-received', async () => {
  for (const [status, tab] of [['reported-opened', () => Promise.resolve({ id: 7 })],
    ['reported-failed', () => Promise.reject(new Error('x'))]]) {
    const h = reentrant({ tab, onReport: (op, c) => { if (op.status === status) c.stop(); } });
    toPoll(h.c);
    h.c.receive(navigate(1));
    await flush();
    assert.equal(results(h.sent).length, 0, status);
    const s = h.c.status();
    assert.deepEqual([s.state, s.operations[0].status, s.operations[0].receipt], ['stopped', status, 'not-received']);
  }
});

test('restart from completion report: old completion never publishes into the new session', async () => {
  const h = reentrant({ onReport: (op, c) => { if (op.status === 'reported-opened') { c.stop(); c.start(); } } });
  toPoll(h.c);
  h.c.receive(navigate(1));
  await flush();
  assert.equal(results(h.sent).length, 0);
  assert.deepEqual(h.sent.at(-1), { type: 'hello', version: 1 });
  assert.equal(h.c.status().state, 'awaiting-hello');
});

test('stop from receipt report keeps the received claim and stops cleanly', async () => {
  const h = reentrant({ onReport: (op, c) => { if (op.receipt === 'extension-reported-opened') c.stop(); } });
  toPoll(h.c);
  h.c.receive(navigate(1));
  await flush();
  assert.deepEqual(h.c.receive(receipt(1)), { ok: true });
  const s = h.c.status();
  assert.deepEqual([s.state, s.operations[0].receipt], ['stopped', 'extension-reported-opened']);
});

test('createTab that stops synchronously leaves outcome-unknown and sends nothing', async () => {
  const h = reentrant({ tab: (c) => { c.stop(); return Promise.resolve({ id: 7 }); } });
  toPoll(h.c);
  h.c.receive(navigate(1));
  await flush();
  assert.equal(h.tabs.length, 1);
  assert.equal(results(h.sent).length, 0);
  assert.equal(h.c.status().operations[0].status, 'outcome-unknown');
});

test('send reentrancy: interrupted poll, and an old rejected send cannot stop a restarted generation', async () => {
  const stopper = reentrant({ onSend: (m, c) => { if (m.type === 'poll') c.stop(); } });
  stopper.c.start(); stopper.c.receive(hello());
  assert.equal(stopper.c.poll().reason, 'interrupted');
  assert.equal(stopper.c.status().state, 'stopped');
  let first = true;
  const restart = reentrant({ onSend: (m, c) => {
    if (m.type === 'hello' && first) { first = false; c.stop(); c.start(); return Promise.reject(new Error('old')); }
  } });
  assert.equal(restart.c.start().reason, 'interrupted');
  await flush();
  assert.equal(restart.sent.filter((m) => m.type === 'hello').length, 2);
  assert.deepEqual([restart.c.status().state, restart.c.status().lastError], ['awaiting-hello', null]);
});

test('halt publication is reentrancy safe: stop and start from inside halt reports', async () => {
  let reports = 0;
  const pendingTab = deferred();
  const h = reentrant({ tab: () => pendingTab.promise, onReport: (op, c) => {
    reports += 1;
    if (op.status === 'outcome-unknown') { c.stop(); c.stop(); c.start(); }
  } });
  toPoll(h.c);
  h.c.receive(navigate(1));
  h.c.stop();
  pendingTab.resolve({ id: 7 });
  await flush();
  assert.equal(reports, 2);
  assert.equal(results(h.sent).length, 0);
  assert.equal(h.c.status().state, 'awaiting-hello');
  assert.equal(h.c.status().operations[0].status, 'outcome-unknown');
});
