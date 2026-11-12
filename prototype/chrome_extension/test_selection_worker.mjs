// Injected selection worker over fake chrome with the ACCEPTED port/gesture/delivery
// chain and the accepted navigation worker. No real Chrome, install, account or grant.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createSelectionWorker} from './selection_worker.mjs';
import {SELECTION_MENU} from './selection_gesture.mjs';
import {createWorker} from './worker.mjs';

const origin = 'https://canvas.example.test', url = origin + '/courses/11?private=CANARY';
const uuid = n => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`;
const hello = {type:'selection-hello', version:1, session:uuid(900), source_origin:origin, lifetime_seconds:300, authority:'preview-only'};
const ack = id => ({type:'selection-receipt', session:uuid(900), id, status:'preview-pending', preview_id:uuid(901), authority:'preview-only'});
const TEXT = 'Synthetic selection';
const PROPERTIES = {title:'Preview selected text in Imperium', contexts:['selection'], documentUrlPatterns:[origin + ':443/*']};
const flush = async () => { for (let n = 0; n < 40; n++) await Promise.resolve(); };
const count = (log, kind, type) => log.filter(e => e[0] === kind && (type === undefined || e[1] === type)).length;
function event() {
  const listeners = new Set();
  return {listeners, addListener:f => listeners.add(f), removeListener:f => listeners.delete(f),
    fire(...a) { return [...listeners].map(f => f(...a)); }};
}
const info = (change = {}) => ({menuItemId:SELECTION_MENU, editable:false, frameId:0, pageUrl:url, ...change});
const tab = (change = {}) => ({id:7, url, incognito:false, ...change});

function fake() {
  const s = {log:[], ports:[], timers:new Map(), now:100, ids:0, grant:true, consent:true, manualHost:false,
    hold:false, release:null, intake:[], lastError:undefined, lastErrorReads:0, items:new Map(), menuCalls:[],
    queue:[], menuMode:'async', createFails:false, updateThrows:false, createThrows:false, duplicateCallbacks:false};
  let seq = 0;
  const deliver = (callback, error) => {
    const run = () => {
      s.lastError = error ? {message:'PRIVATE ' + error} : undefined;
      try { callback(); } finally { s.lastError = undefined; }
    };
    const runs = s.duplicateCallbacks ? [run, run] : [run];
    if (s.menuMode === 'sync') runs.forEach(r => r()); else s.queue.push(...runs);
  };
  const host = (port, m) => {
    if (s.manualHost) return;
    if (m.type === 'selection-hello') { if (s.consent) port.onMessage.fire(hello); else port.onDisconnect.fire(); }
    else if (m.type === 'selection') {
      if (s.consent) port.onMessage.fire(ack(m.id));
      else { s.intake.push(m.packet.text); port.onDisconnect.fire(); }
    }
  };
  s.chrome = {
    action:{onClicked:event(), setBadgeText:async () => {}},
    contextMenus:{onClicked:event(),
      update(id, properties, callback) {
        s.menuCalls.push(['update', id, properties]);
        if (s.updateThrows) throw Error('PRIVATE update');
        const exists = s.items.has(id);
        if (exists) s.items.set(id, {id, ...properties});
        deliver(callback, exists ? null : 'missing');
      },
      create(properties, callback) {
        s.menuCalls.push(['create', properties]);
        if (s.createThrows) throw Error('PRIVATE create');
        const bad = s.createFails || s.items.has(properties.id);
        if (!bad) s.items.set(properties.id, properties);
        deliver(callback, bad ? 'duplicate' : null);
        return properties.id;
      },
      remove() { throw Error('remove forbidden'); },
      removeAll() { throw Error('removeAll forbidden'); }},
    runtime:{onInstalled:event(), onStartup:event(),
      get lastError() { s.lastErrorReads++; return s.lastError; },
      connectNative(name) {
        const port = {name, onMessage:event(), onDisconnect:event(), closed:0, sent:[],
          postMessage(m) { if (port.closed) throw Error('PRIVATE'); port.sent.push(m); s.log.push(['post', m.type]); host(port, m); },
          disconnect() { port.closed++; }};
        s.ports.push(port); s.log.push(['connect']); return port;
      }},
    tabs:{create:async () => ({id:50}), query() { s.log.push(['query']); throw Error('focus query'); },
      get:async id => { s.log.push(['get', id]); return {id, url}; }},
    scripting:{executeScript:async args => {
      s.log.push(['execute', args.target.tabId]);
      if (s.hold) await new Promise(r => { s.release = r; });
      return [{frameId:0, documentId:'doc', result:{text:TEXT, href:url}}];
    }}};
  s.options = {chrome:s.chrome, allowedOrigin:origin, hasGrant:() => s.grant, newId:() => uuid(++s.ids), clock:() => s.now,
    setTimer(fn, ms) { const n = ++seq; s.timers.set(n, {fn, ms}); return n; }, clearTimer:n => s.timers.delete(n)};
  s.make = () => createSelectionWorker(s.options);
  s.drain = () => { while (s.queue.length) s.queue.shift()(); };
  // Explicit arguments only: an undefined tab must stay undefined, not default.
  s.click = (...args) => s.chrome.contextMenus.onClicked.fire(...(args.length ? args : [info(), tab()]));
  s.reads = () => count(s.log, 'execute') + count(s.log, 'get') + count(s.log, 'query');
  s.source = () => s.ports.filter(p => p.sent.some(m => String(m.type).startsWith('selection')));
  return s;
}

test('construction and install never read or connect; install registers once, synchronously, without the action', () => {
  const s = fake();
  const worker = s.make();
  assert.equal(s.menuCalls.length + s.ports.length + s.log.length, 0);
  assert.equal(s.chrome.contextMenus.onClicked.listeners.size + s.chrome.runtime.onInstalled.listeners.size, 0);
  assert.equal(worker.install(), true);
  assert.equal(s.chrome.contextMenus.onClicked.listeners.size, 1);
  assert.equal(s.chrome.runtime.onInstalled.listeners.size, 1);
  assert.equal(s.chrome.runtime.onStartup.listeners.size, 0);
  assert.equal(s.chrome.action.onClicked.listeners.size, 0);
  assert.deepEqual(s.menuCalls, [['update', SELECTION_MENU, PROPERTIES]]);   // synchronous, own id only
  assert.ok(!JSON.stringify(s.menuCalls).includes('%s'));
  assert.equal(worker.install(), false);
  assert.equal(s.chrome.contextMenus.onClicked.listeners.size, 1);
  assert.equal(s.menuCalls.length, 1);
  s.chrome.runtime.onStartup.fire();
  s.drain();
  assert.equal(s.ports.length + s.log.length, 0);
  assert.deepEqual(worker.status(), {installed:true, closed:false, menu:'ready', gesture:'idle', dispatches:0, last:null});
});

test('missing menu item is created once; an existing item is only updated; lastError stays opaque; never removeAll', () => {
  const s = fake();
  const first = s.make();
  first.install(); s.drain();
  assert.deepEqual(s.menuCalls, [['update', SELECTION_MENU, PROPERTIES], ['create', {id:SELECTION_MENU, ...PROPERTIES}]]);
  assert.equal(first.status().menu, 'ready');
  assert.ok(s.lastErrorReads >= 2);
  // A regular worker restart: a new worker object over the persisted item updates only.
  first.close();
  s.menuCalls.length = 0;
  const restarted = s.make();
  restarted.install(); s.drain();
  assert.deepEqual(s.menuCalls, [['update', SELECTION_MENU, PROPERTIES]]);
  assert.equal(restarted.status().menu, 'ready');
  // Create failure is reported only as an opaque phase.
  const t = fake(); t.createFails = true;
  const failing = t.make(); failing.install(); t.drain();
  assert.equal(failing.status().menu, 'error');
  assert.ok(!JSON.stringify(failing.status()).includes('PRIVATE'));
  // Synchronously throwing callback APIs fall through to create, then to error.
  const u = fake(); u.updateThrows = true; u.createThrows = true;
  const throwing = u.make();
  assert.equal(throwing.install(), true);
  assert.deepEqual(u.menuCalls.map(c => c[0]), ['update', 'create']);
  assert.equal(throwing.status().menu, 'error');
  assert.equal(u.chrome.contextMenus.onClicked.listeners.size, 1);  // a click can still dispatch
});

test('setup is single-flight: onInstalled during pending setup reruns exactly once with no duplicate create', () => {
  const s = fake();
  const worker = s.make();
  worker.install();
  for (let n = 0; n < 3; n++) s.chrome.runtime.onInstalled.fire({reason:'update'});
  assert.equal(s.menuCalls.length, 1);
  s.drain();
  assert.deepEqual(s.menuCalls.map(c => c[0]), ['update', 'create', 'update']);
  assert.equal([...s.items.keys()].length, 1);
  assert.equal(worker.status().menu, 'ready');
  assert.equal(s.ports.length, 0);
});

test('a menu click that wakes the worker while setup is pending dispatches through the actual chain, hello before read', async () => {
  const s = fake();
  const worker = s.make();
  worker.install();
  assert.equal(worker.status().menu, 'pending');
  assert.deepEqual(s.click(), [undefined]);                         // listener returns nothing
  await flush();
  assert.deepEqual(s.log, [['connect'], ['post', 'selection-hello'], ['execute', 7], ['get', 7], ['post', 'selection']]);
  assert.equal(s.ports[0].closed, 1);
  assert.equal(s.timers.size, 0);
  assert.equal(worker.status().menu, 'pending');                    // visibility is not authority
  assert.equal(worker.status().dispatches, 1);
  assert.equal(worker.status().last, 'preview');
  assert.ok(!JSON.stringify(worker.status()).includes('Synthetic'));
  s.drain();
  assert.equal(worker.status().menu, 'ready');
});

test('foreign or invalid clicks, local grant refusal and host refusal never read; no unhandled rejection', async () => {
  const unhandled = [];
  const listener = reason => unhandled.push(reason);
  process.on('unhandledRejection', listener);
  try {
    const s = fake();
    const worker = s.make();
    worker.install(); s.drain();
    const accessor = tab(); Object.defineProperty(accessor, 'url', {get() { throw Error('PRIVATE'); }});
    const cases = [[info({menuItemId:'other-extension-item'}), tab()], [info({frameId:1}), tab()], [info({editable:true}), tab()],
      [info(), undefined], [info(), tab({incognito:true})], [info({pageUrl:'http://canvas.example.test/'}), tab({url:'http://canvas.example.test/'})],
      [info(), accessor], [null, tab()], [info({pageUrl:origin + '/other'}), tab()]];
    for (const [i, t] of cases) assert.deepEqual(s.click(i, t), [undefined]);
    await flush();
    assert.equal(s.ports.length, 0);
    s.grant = false;
    s.click(); await flush();
    assert.equal(s.ports.length, 0);
    s.grant = true; s.consent = false;
    s.click(); await flush();
    assert.equal(s.reads(), 0);                                     // HOST hello gates the read
    assert.equal(count(s.log, 'post', 'selection'), 0);
    assert.equal(worker.status().dispatches, cases.length + 2);
    assert.equal(worker.status().last, 'refused');
    await new Promise(r => setImmediate(r));
  } finally {
    process.off('unhandledRejection', listener);
  }
  assert.deepEqual(unhandled, []);
});

test('no queue, retry or automatic reconnect: one active click, disconnect ends it, lifecycle events never connect', async () => {
  const s = fake();
  s.manualHost = true;
  const worker = s.make();
  worker.install(); s.drain();
  s.click(); s.click(info(), tab({id:8}));                          // a valid second click while active
  await flush();
  assert.equal(s.ports.length, 1);
  s.ports[0].onDisconnect.fire();
  await flush();
  s.chrome.runtime.onInstalled.fire({reason:'update'}); s.chrome.runtime.onStartup.fire(); s.drain();
  await flush();
  assert.equal(s.ports.length, 1);
  assert.equal(s.reads(), 0);
  assert.equal(worker.status().last, 'refused');
  s.manualHost = false;
  s.click(); await flush();                                          // only an explicit new click connects again
  assert.equal(s.ports.length, 2);
  assert.equal(worker.status().last, 'preview');
});

test('close during an in-flight capture retires only its own source and listeners; navigation keeps running', async () => {
  const s = fake();
  const nav = createWorker({chrome:s.chrome, schedule:s.options.setTimer, cancel:s.options.clearTimer});
  nav.install();
  s.chrome.action.onClicked.fire();
  const navPort = s.ports[0];
  navPort.onMessage.fire({type:'hello', version:1, session:uuid(88), capabilities:['navigate.doordash-home'], reads:false, screen:false, accounts:false});
  assert.equal(nav.status().controller.state, 'ready');
  const worker = s.make();
  worker.install(); s.drain();
  const stale = [...s.chrome.contextMenus.onClicked.listeners][0];
  s.hold = true;
  s.click(); await flush();
  const source = s.ports[1];
  worker.close();
  assert.equal(source.closed, 1);
  assert.equal(navPort.closed, 0);
  assert.equal(nav.status().connected, true);
  assert.equal(s.chrome.action.onClicked.listeners.size, 1);
  assert.equal(s.chrome.contextMenus.onClicked.listeners.size + s.chrome.runtime.onInstalled.listeners.size, 0);
  s.release(); await flush();
  stale(info(), tab()); await flush();                               // a retained stale listener reference
  assert.equal(s.ports.length, 2);
  assert.equal(count(s.log, 'post', 'selection'), 0);
  assert.equal(worker.status().closed, true);
  assert.equal(worker.status().gesture, 'closed');
  assert.ok(!navPort.sent.some(m => String(m.type).startsWith('selection')));
});

test('late, duplicate and reentrant menu callbacks cannot revive a closed worker or duplicate create', () => {
  const s = fake();
  const worker = s.make();
  worker.install();
  worker.close();
  const reads = s.lastErrorReads;
  s.drain();
  assert.deepEqual(s.menuCalls.map(c => c[0]), ['update']);           // no create after close
  assert.ok(s.lastErrorReads > reads);                                // still consumed
  assert.equal(worker.status().menu, 'closed');
  assert.equal(worker.install(), false);
  const d = fake(); d.duplicateCallbacks = true;
  const dup = d.make(); dup.install(); d.drain();
  assert.deepEqual(d.menuCalls.map(c => c[0]), ['update', 'create']);
  assert.equal(dup.status().menu, 'ready');
  const r = fake(); r.menuMode = 'sync';
  let reentrant;
  const update = r.chrome.contextMenus.update;
  r.chrome.contextMenus.update = (id, properties, callback) => update(id, properties, () => { reentrant.close(); callback(); });
  reentrant = r.make();
  reentrant.install();
  assert.deepEqual(r.menuCalls.map(c => c[0]), ['update']);
  assert.equal(reentrant.status().menu, 'closed');
  assert.equal(r.chrome.contextMenus.onClicked.listeners.size, 0);
});

test('a replacement worker after close ignores the old worker\'s late setup and owns a fresh port', async () => {
  const s = fake();
  const old = s.make();
  old.install();
  const oldListener = [...s.chrome.contextMenus.onClicked.listeners][0];
  old.close();
  const replacement = s.make();
  replacement.install();
  s.drain();
  assert.deepEqual(s.menuCalls.map(c => c[0]), ['update', 'update', 'create']);
  assert.equal(replacement.status().menu, 'ready');
  assert.equal(old.status().menu, 'closed');
  oldListener(info(), tab()); await flush();
  assert.equal(s.ports.length, 0);
  s.click(); await flush();
  assert.equal(s.ports.length, 1);
  assert.equal(replacement.status().last, 'preview');
  assert.equal(old.status().dispatches, 0);
});

test('one port/delivery per worker: id reuse across physical reconnects is refused before hello', async () => {
  const s = fake();
  s.options.newId = () => uuid(5);
  const worker = s.make();
  worker.install(); s.drain();
  s.click(); await flush();
  assert.equal(worker.status().last, 'preview');
  s.click(); await flush();
  assert.equal(worker.status().last, 'refused');
  assert.equal(s.ports.length, 2);                                   // a new physical link was opened ...
  assert.deepEqual(s.ports[1].sent, []);                             // ... but nothing was sent on it
  assert.equal(count(s.log, 'execute'), 1);
});

test('constructor refusals register nothing and touch no API', () => {
  const variants = {
    'no contextMenus': s => { delete s.chrome.contextMenus; },
    'no onInstalled': s => { delete s.chrome.runtime.onInstalled; },
    'no connectNative': s => { delete s.chrome.runtime.connectNative; },
    'non-default port': s => { s.options.allowedOrigin = origin + ':8443'; },
    'http origin': s => { s.options.allowedOrigin = 'http://canvas.example.test'; },
    'trailing slash': s => { s.options.allowedOrigin = origin + '/'; },
    'no newId': s => { delete s.options.newId; },
  };
  for (const [label, change] of Object.entries(variants)) {
    const s = fake();
    const menus = s.chrome.contextMenus, installed = s.chrome.runtime.onInstalled;
    change(s);
    assert.throws(() => s.make(), {message:'selection-worker-refused'}, label);
    assert.equal(s.menuCalls.length + s.ports.length + s.log.length, 0, label);
    assert.equal(menus.onClicked.listeners.size + installed.listeners.size, 0, label);
  }
});
