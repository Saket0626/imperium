// Peer probes for the frozen F2 preflight in selection_delivery.mjs. Fake chrome
// and fake host only; the accepted SelectionPort and gesture where useful. No real
// Chrome, install, account or grant. A hello preflight is point-in-time HOST
// consent, not a lasting read grant; Chrome cannot abort a dispatched injection.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createSelectionDelivery} from './selection_delivery.mjs';
import {createSelectionGesture, SELECTION_MENU} from './selection_gesture.mjs';
import {createSelectionPort} from './selection_port.mjs';

const origin = 'https://canvas.example.test', url = origin + '/courses/11?private=CANARY';
const uuid = n => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`;
const hello = {type:'selection-hello', version:1, session:uuid(900), source_origin:origin, lifetime_seconds:300, authority:'preview-only'};
const ack = id => ({type:'selection-receipt', session:uuid(900), id, status:'preview-pending', preview_id:uuid(901), authority:'preview-only'});
const TEXT = 'Synthetic selection';
const flush = async () => { for (let n = 0; n < 40; n++) await Promise.resolve(); };
const count = (log, kind, type) => log.filter(e => e[0] === kind && (type === undefined || e[1] === type)).length;
function event() {
  const listeners = new Set();
  return {listeners, addListener:f => listeners.add(f), removeListener:f => listeners.delete(f),
    fire(...a) { for (const f of [...listeners]) f(...a); }};
}

// Real port + gesture over fake chrome. host(port, message) scripts the native side.
function stack(host) {
  const s = {log:[], ports:[], timers:new Map(), now:100, ids:0, hold:false, release:null, intake:[], consent:true, hooks:{}};
  let seq = 0;
  const chrome = {
    runtime:{get lastError() { return {message:'PRIVATE'}; },
      connectNative() {
        if (s.connectThrows) throw Error('PRIVATE');
        const port = {onMessage:event(), onDisconnect:event(), closed:0, sent:[],
          postMessage(m) {
            if (s.postThrows || port.closed) throw Error('PRIVATE');
            port.sent.push(m); s.log.push(['post', m.type]); host(s, port, m);
          },
          disconnect() { port.closed++; }};
        s.ports.push(port); s.log.push(['connect']); return port;
      }},
    tabs:{query() { s.log.push(['query']); throw Error(); }, get:async id => { s.log.push(['get', id]); return {id, url}; }},
    scripting:{executeScript:async args => {
      s.log.push(['execute', args.target.tabId]);
      s.hooks.execute?.(); s.hooks.execute = null;
      if (s.hold) await new Promise(r => { s.release = r; });
      return [{frameId:0, documentId:'doc', result:{text:TEXT, href:url}}];
    }}};
  const options = {chrome, allowedOrigin:origin, hasGrant:() => true, clock:() => s.now,
    setTimer(fn, ms) { const n = ++seq; s.timers.set(n, {fn, ms}); return n; }, clearTimer:n => s.timers.delete(n)};
  s.port = createSelectionPort(options);
  s.gesture = createSelectionGesture({allowedOrigin:origin, hasGrant:() => true, newId:() => uuid(++s.ids), port:s.port});
  s.click = () => s.gesture.click({menuItemId:SELECTION_MENU, editable:false, frameId:0, pageUrl:url}, {id:7, url, incognito:false});
  s.fire = ms => { const [n, t] = [...s.timers].find(([, t]) => t.ms === ms); s.timers.delete(n); t.fn(); };
  return s;
}
const reply = message => (s, port) => port.onMessage.fire(message);
// A fake host that checks consent at hello AND at intake, as the Python receiver does.
function consentHost(s, port, m) {
  if (m.type === 'selection-hello') { if (s.consent) port.onMessage.fire(hello); else port.onDisconnect.fire(); return; }
  if (m.type === 'selection') {
    if (s.consent) port.onMessage.fire(ack(m.id));
    else { s.intake.push(['refused', m.packet.text]); port.onDisconnect.fire(); }
  }
}

// Direct delivery with counted injected callbacks.
function direct() {
  const s = {log:[], now:100, clocks:0, sets:0, grants:0, hooks:{}, consent:true, timers:new Map()};
  let seq = 0, d;
  const hook = (name, ...a) => { const h = s.hooks[name]; if (h) { s.hooks[name] = null; h(...a); } };
  const options = {allowedOrigin:origin,
    hasGrant:() => { s.grants++; hook('grant'); return true; },
    clock:() => { s.clocks++; hook('clock'); if (s.clockThrows) throw Error(); return s.now; },
    setTimer(fn, ms) {
      s.sets++; hook('setTimer');
      if (s.setThrows) throw Error();
      const n = ++seq; s.timers.set(n, {fn, ms});
      if (s.fireSync && ms === 5000) { s.fireSync = false; fn(); }
      return n;
    },
    clearTimer:n => s.timers.delete(n),
    send(m) {
      s.log.push(['send', m.type]); hook('send', m);
      if (s.manual) return;
      if (m.type === 'selection-hello') { if (s.consent) d.receive(hello); else d.disconnect(); }
      else if (s.consent && !s.refuseOffer) d.receive(ack(m.id)); else d.disconnect();
    },
    chrome:{tabs:{query() { s.log.push(['query']); throw Error(); },
      get:async id => { s.log.push(['get', id]); hook('get'); return {id, url}; }},
      scripting:{executeScript:async args => {
        s.log.push(['execute', args.target.tabId]); hook('execute');
        if (s.hold) await new Promise(r => { s.release = r; });
        return s.empty ? [] : [{frameId:0, documentId:'doc', result:{text:TEXT, href:url}}];
      }}}};
  s.d = d = createSelectionDelivery(options);
  s.begin = (id, tab = {id:7, url}) => d.begin(tab, id);
  s.fire = ms => { const entry = [...s.timers].find(([, t]) => t.ms === ms); s.timers.delete(entry[0]); entry[1].fn(); };
  s.io = () => [s.clocks, s.sets, s.grants, s.log.length].join('/');
  return s;
}

test('every preflight failure type through the real port reads nothing: zero executeScript, tabs.get or selection frames', async () => {
  const ok = stack(consentHost);
  assert.deepEqual(await ok.click(), ack(uuid(1)));
  assert.deepEqual(ok.log, [['connect'], ['post', 'selection-hello'], ['execute', 7], ['get', 7], ['post', 'selection']]);
  const cases = {
    'host consent inactive': s => { s.consent = false; return consentHost; },
    'authority write': () => reply({...hello, authority:'write'}),
    'foreign source_origin': () => reply({...hello, source_origin:'https://other.example.test'}),
    'lifetime 299': () => reply({...hello, lifetime_seconds:299}),
    'version 2': () => reply({...hello, version:2}),
    'extra key': () => reply({...hello, page:'verified'}),
    'non-uuid session': () => reply({...hello, session:'x'}),
    'receipt instead of hello': () => reply(ack(uuid(1))),
    'hung hello, 5 s timer': () => () => {},
    'postMessage throws': s => { s.postThrows = true; return () => {}; },
    'connectNative throws': s => { s.connectThrows = true; return () => {}; },
  };
  for (const [label, make] of Object.entries(cases)) {
    let host = () => {};
    const s = stack((...a) => host(...a));
    host = make(s);
    const pending = s.click();
    await flush();
    if (label.startsWith('hung')) s.fire(5000);
    assert.equal(await pending, null, label);
    await flush();
    assert.equal(count(s.log, 'execute') + count(s.log, 'get') + count(s.log, 'query'), 0, label);
    assert.equal(count(s.log, 'post', 'selection'), 0, label);
    assert.ok(s.ports.every(p => p.closed === 1), label);
    assert.equal(s.timers.size, 0, label);
    assert.deepEqual(s.gesture.status(), {phase:'idle'}, label);
  }
});

test('RECORDED L1/L2: a host-only revoke after hello still reads and transmits; extension-side stops prevent only the send', async () => {
  // Host consent flips after the accepted hello, with no extension signal.
  const s = stack(consentHost);
  s.hold = true;
  s.hooks.execute = () => { s.consent = false; };
  const pending = s.click();
  await flush();
  s.release();
  assert.equal(await pending, null);
  assert.equal(count(s.log, 'execute'), 1);                       // the page WAS read
  assert.equal(count(s.log, 'post', 'selection'), 1);             // and the text WAS sent
  assert.deepEqual(s.intake, [['refused', TEXT]]);                // only host intake refused it
  // Extension-side cancel/revoke/close/disconnect in the same window: the dispatched
  // injection still ran (it cannot be aborted), but the late result is never sent.
  for (const stop of ['cancel', 'revoke', 'close', 'disconnect']) {
    const t = stack(consentHost);
    t.hold = true;
    const result = t.click();
    await flush();
    assert.equal(count(t.log, 'execute'), 1, stop);
    if (stop === 'disconnect') t.ports[0].onDisconnect.fire(); else t.gesture[stop]();
    assert.equal(await result, null, stop);
    t.release(); await flush();
    assert.equal(count(t.log, 'post', 'selection'), 0, stop);
    assert.equal(count(t.log, 'get'), 0, stop);
    assert.ok(t.ports.every(p => p.closed === 1), stop);
    assert.equal(t.timers.size, 0, stop);
  }
});

test('ids burn at every failure stage, survive cancel, cap at 64, and a concurrent begin consumes nothing', async () => {
  const stages = {
    'invalid tab': s => ({tab:{id:'x', url}}),
    'clock throws': s => { s.clockThrows = true; },
    'setTimer throws': s => { s.setThrows = true; },
    'timer fires synchronously': s => { s.fireSync = true; },
    'hello refused': s => { s.consent = false; },
    'capture empty': s => { s.empty = true; },
    'offer refused': s => { s.refuseOffer = true; },
    'cancelled while hello pending': s => { s.manual = true; return {after:() => s.d.cancel()}; },
  };
  for (const [label, arm] of Object.entries(stages)) {
    const s = direct();
    const plan = arm(s) || {};
    const pending = s.begin(uuid(5), plan.tab);
    plan.after?.();
    assert.equal(await pending, null, label);
    await flush();
    Object.assign(s, {clockThrows:false, setThrows:false, fireSync:false, consent:true, empty:false, refuseOffer:false, manual:false});
    const before = s.io();
    assert.equal(await s.begin(uuid(5)), null, label);
    assert.equal(s.io(), before, label + ': reuse touched a callback');
    assert.deepEqual(await s.begin(uuid(6)), ack(uuid(6)), label + ': fresh id');
  }
  // Lifetime cap: 63 refused preflights plus 1 success = 64 ids.
  const s = direct();
  s.consent = false;
  for (let n = 1; n <= 63; n++) assert.equal(await s.begin(uuid(n)), null);
  s.consent = true;
  assert.deepEqual(await s.begin(uuid(64)), ack(uuid(64)));
  const before = s.io();
  for (const id of [uuid(65), uuid(1), uuid(64)]) assert.equal(await s.begin(id), null);
  assert.equal(s.io(), before);
  assert.equal(count(s.log, 'execute'), 1);
  // A begin refused because another is active does not consume its id.
  const c = direct();
  c.manual = true;
  const first = c.begin(uuid(1));
  assert.equal(await c.begin(uuid(2)), null);
  c.d.cancel();
  assert.equal(await first, null);
  c.manual = false;
  assert.deepEqual(await c.begin(uuid(2)), ack(uuid(2)));
});

test('reentrant begin from every injected callback consumes nothing and never disturbs the outer delivery', async () => {
  for (const point of ['clock', 'setTimer', 'grant', 'send', 'execute', 'get']) {
    const s = direct();
    const inner = [];
    s.hooks[point] = () => { inner.push(s.begin(uuid(1)), s.begin(uuid(2))); };
    assert.deepEqual(await s.begin(uuid(1)), ack(uuid(1)), point);
    assert.equal(inner.length, 2, point + ': hook did not run');
    assert.deepEqual(await Promise.all(inner), [null, null], point);
    assert.equal(count(s.log, 'execute'), 1, point);
    assert.deepEqual(await s.begin(uuid(2)), ack(uuid(2)), point + ': fresh id must still be unused');
    assert.equal(await s.begin(uuid(2)), null, point);
  }
});

test('phase and whole-deadline races: stray frames during capture and every late deadline send nothing more', async () => {
  for (const [label, frame] of [['duplicate hello', hello], ['early receipt', ack(uuid(1))], ['wrong-id receipt', ack(uuid(3))]]) {
    const s = direct();
    s.hold = true;
    const pending = s.begin(uuid(1));
    await flush();
    assert.equal(count(s.log, 'execute'), 1, label);
    assert.equal(s.d.receive(frame), false, label);
    assert.equal(await pending, null, label);
    s.release(); await flush();
    assert.deepEqual(s.log.filter(e => e[0] === 'send'), [['send', 'selection-hello']], label);
    assert.equal(count(s.log, 'execute'), 1, label);              // no second read
  }
  const points = {
    'after hello ack, before continuation': s => { s.manual = true; return () => { s.d.receive(hello); s.fire(5000); }; },
    'during executeScript': s => { s.hold = true; return () => { s.fire(5000); s.release(); }; },
    'after capture, before offer': s => { s.hooks.get = () => s.fire(5000); return () => {}; },
  };
  for (const [label, arm] of Object.entries(points)) {
    const s = direct();
    const act = arm(s);
    const pending = s.begin(uuid(1));
    await flush();
    act();
    assert.equal(await pending, null, label);
    await flush();
    assert.equal(count(s.log, 'send', 'selection'), 0, label);
    assert.equal(s.timers.size, 0, label);
  }
  // Hello accepted at deadline-1; the read advances the clock to the absolute deadline.
  const late = direct();
  late.manual = true;
  const pending = late.begin(uuid(1));
  late.now = 5099;
  assert.equal(late.d.receive(hello), true);
  late.hooks.execute = () => { late.now = 5100; };
  await flush();
  assert.equal(await pending, null);
  assert.equal(count(late.log, 'send', 'selection'), 0);
  // Clock rollback between hello and capture refuses with no read.
  const back = direct();
  back.manual = true;
  const rolled = back.begin(uuid(1));
  back.now = 200;
  assert.equal(back.d.receive(hello), true);
  back.now = 150;
  await flush();
  assert.equal(await rolled, null);
  assert.equal(count(back.log, 'execute'), 0);
});
