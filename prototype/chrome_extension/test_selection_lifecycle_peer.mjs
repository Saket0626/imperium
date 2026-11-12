// Peer probes for the UNWIRED selection lifecycle. Fake chrome and injected timers only.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createSelectionLifecycle } from './selection_lifecycle.mjs';

const ORIGIN = 'https://canvas.example.test';
const URL_ = ORIGIN + '/courses/12?private=CANARY#x';
const deferred = () => { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; };
const flush = async () => { for (let n = 0; n < 20; n += 1) await Promise.resolve(); };

function fixture(overrides = {}) {
  const timers = new Map();
  const calls = [];
  const state = { grant: true, url: URL_, text: 'Synthetic syllabus' };
  let seq = 0;
  const chrome = {
    tabs: { query() { throw new Error('gesture tab must be used'); }, get: async (id) => { calls.push(['get', id]); return { id, url: state.url }; } },
    scripting: { executeScript: async (args) => { calls.push(['execute', args.target.tabId]); return [{ frameId: 0, documentId: 'doc', result: { text: state.text, href: URL_ } }]; } },
  };
  const options = {
    chrome, allowedOrigin: ORIGIN, hasGrant: () => state.grant, clock: () => 100,
    setTimer: (fn, delay) => { const id = ++seq; timers.set(id, { fn, delay }); return id; },
    clearTimer: (id) => timers.delete(id),
    ...overrides,
  };
  const lifecycle = createSelectionLifecycle(options);
  const fire = () => { const [id, t] = timers.entries().next().value; timers.delete(id); t.fn(); return t.delay; };
  return { timers, calls, state, chrome, lifecycle, fire, options };
}

test('clicked-tab values are snapshotted once; later mutation or getters cannot redirect capture', async () => {
  const f = fixture();
  const held = deferred();
  f.chrome.scripting.executeScript = async (args) => { f.calls.push(['execute', args.target.tabId]); await held.promise; return [{ frameId: 0, documentId: 'doc', result: { text: 'x', href: URL_ } }]; };
  const tab = { id: 7, url: URL_ };
  const pending = f.lifecycle.begin(tab);
  tab.id = 8; tab.url = 'https://other.example.test/';
  held.resolve();
  const preview = await pending;
  assert.equal(preview.preview.source.tab_id, 7);
  assert.deepEqual(f.calls, [['execute', 7], ['get', 7]]);

  let reads = 0;
  const shifting = { get id() { reads += 1; return reads === 1 ? 7 : 9; }, get url() { reads += 1; return URL_; } };
  const g = fixture();
  const result = await g.lifecycle.begin(shifting);
  assert.equal(reads, 2);                          // each property read exactly once
  assert.equal(result.preview.source.tab_id, 7);
  assert.deepEqual(g.calls.map((c) => c[1]), [7, 7]);
});

test('begin during a preview discards the old preview, its token and its timer', async () => {
  const f = fixture();
  const first = await f.lifecycle.begin({ id: 7, url: URL_ });
  const firstTimer = [...f.timers.values()][0].fn;
  f.state.text = 'Second selection';
  const second = await f.lifecycle.begin({ id: 7, url: URL_ });
  assert.equal(f.timers.size, 1);
  firstTimer();                                    // stale expiry callback is inert
  assert.equal(f.lifecycle.status().phase, 'preview');
  assert.throws(() => f.lifecycle.confirm(first.generation), { message: 'selection-lifecycle-refused' });
  assert.equal(f.lifecycle.status().preview.text, 'Second selection');   // wrong token did not consume
  assert.equal(f.lifecycle.confirm(second.generation).text, 'Second selection');
});

test('revocation noticed by status() mid-capture discards the late result with no unhandled rejection', async () => {
  const unhandled = [];
  const listener = (reason) => unhandled.push(reason);
  process.on('unhandledRejection', listener);
  try {
    for (const outcome of ['resolve', 'reject']) {
      const f = fixture();
      const held = deferred();
      f.chrome.scripting.executeScript = () => held.promise;
      const pending = f.lifecycle.begin({ id: 7, url: URL_ });
      await flush();
      f.state.grant = false;
      assert.equal(f.lifecycle.status().phase, 'revoked');
      assert.equal(await pending, null);
      if (outcome === 'resolve') held.resolve([{ frameId: 0, documentId: 'doc', result: { text: 'LATE-SECRET', href: URL_ } }]);
      else held.reject(new Error('LATE-SECRET'));
      await flush();
      await new Promise((resolve) => setImmediate(resolve));
      assert.equal(f.lifecycle.status().preview, null);
      assert.ok(!JSON.stringify(f.lifecycle.status()).includes('LATE-SECRET'));
      assert.equal(f.calls.some((c) => c[0] === 'get'), false);
      assert.equal(f.timers.size, 0);
    }
  } finally {
    process.off('unhandledRejection', listener);
  }
  assert.deepEqual(unhandled, []);
});

test('status() inside the grant callback is redacted and cannot recurse or amplify', async () => {
  let lifecycle;
  let calls = 0;
  const inside = [];
  const f = fixture({ hasGrant: () => { calls += 1; inside.push(lifecycle.status()); return true; } });
  lifecycle = f.lifecycle;
  const result = await lifecycle.begin({ id: 7, url: URL_ });
  assert.equal(result.phase, 'preview');
  assert.ok(inside.length > 0);
  for (const seen of inside) {
    assert.deepEqual(Object.keys(seen), ['generation', 'phase', 'preview']);
    assert.equal(seen.phase, 'checking');
    assert.equal(seen.preview, null);                // never exposes text during a callback
  }
  assert.equal(calls, inside.length);               // one status per grant call: no recursion
  assert.ok(calls < 20, String(calls));             // was 600 on the pre-final module
});

test('throwing clearTimer never blocks cleanup; invalid confirm tokens never consume the preview', async () => {
  const f = fixture({ clearTimer: () => { throw new Error('CANARY'); } });
  const preview = await f.lifecycle.begin({ id: 7, url: URL_ });
  for (const token of [String(preview.generation), preview.generation + 1, preview.generation - 1, NaN, 1n, null, undefined, preview.generation + 0.5]) {
    assert.throws(() => f.lifecycle.confirm(token), { message: 'selection-lifecycle-refused' }, String(token));
    assert.equal(f.lifecycle.status().phase, 'preview');
  }
  const stale = [...f.timers.values()][0].fn;
  assert.equal(f.lifecycle.confirm(preview.generation).text, 'Synthetic syllabus');
  stale();                                         // timer whose clear threw is still inert
  assert.equal(f.lifecycle.status().phase, 'confirmed');
  const g = fixture({ clearTimer: () => { throw new Error('CANARY'); } });
  await g.lifecycle.begin({ id: 7, url: URL_ });
  g.lifecycle.cancel();
  assert.deepEqual(g.lifecycle.status(), { generation: g.lifecycle.status().generation, phase: 'cancelled', preview: null });
});

test('capture deadline firing after the provider resolved but before continuation wins', async () => {
  const f = fixture();
  const held = deferred();
  f.chrome.scripting.executeScript = () => held.promise;
  const pending = f.lifecycle.begin({ id: 7, url: URL_ });
  await flush();
  held.resolve([{ frameId: 0, documentId: 'doc', result: { text: 'RACE-SECRET', href: URL_ } }]);
  assert.equal(f.fire(), 3000);                    // expiry runs synchronously before microtasks
  assert.equal(await pending, null);
  await flush();
  assert.equal(f.lifecycle.status().phase, 'capture-expired');
  assert.ok(!JSON.stringify(f.lifecycle.status()).includes('RACE-SECRET'));
  assert.equal(f.timers.size, 0);
});

test('throttled timers never fire: inclusive absolute 3 s and 60 s deadlines still apply', async () => {
  for (const [elapsed, expect] of [[2999, 'preview'], [3000, null]]) {
    const clock = { now: 1000 };
    const f = fixture({ clock: () => clock.now, setTimer: () => 1, clearTimer: () => {} });
    const held = deferred();
    f.chrome.scripting.executeScript = async () => { await held.promise; return [{ frameId: 0, documentId: 'doc', result: { text: 'x', href: URL_ } }]; };
    const pending = f.lifecycle.begin({ id: 7, url: URL_ });
    await flush();
    clock.now += elapsed;
    held.resolve();
    const result = await pending;
    assert.equal(result === null ? null : result.phase, expect, 'capture +' + elapsed);
    if (expect === null) assert.equal(f.lifecycle.status().phase, 'capture-expired');
  }
  for (const [elapsed, ok] of [[59999, true], [60000, false]]) {
    const clock = { now: 1000 };
    const f = fixture({ clock: () => clock.now, setTimer: () => 1, clearTimer: () => {} });
    const preview = await f.lifecycle.begin({ id: 7, url: URL_ });
    clock.now += elapsed;
    if (ok) assert.equal(f.lifecycle.confirm(preview.generation).text, 'Synthetic syllabus');
    else {
      assert.throws(() => f.lifecycle.confirm(preview.generation), { message: 'selection-lifecycle-refused' });
      assert.equal(f.lifecycle.status().phase, 'preview-expired');
      assert.equal(f.lifecycle.status().preview, null);
    }
  }
  const back = { now: 5000 };
  const g = fixture({ clock: () => back.now, setTimer: () => 1, clearTimer: () => {} });
  const preview = await g.lifecycle.begin({ id: 7, url: URL_ });
  back.now = 4999;                                   // clock rollback refuses rather than extending
  assert.throws(() => g.lifecycle.confirm(preview.generation), { message: 'selection-lifecycle-refused' });
  assert.equal(g.lifecycle.status().preview, null);
});
