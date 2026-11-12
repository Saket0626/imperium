// Peer probes: frozen injected gesture dispatcher composed with the ACCEPTED
// SelectionPort and navigation worker over fake chrome. No real Chrome, menu
// registration, install, account or grant. hasGrant is an injected local check,
// not Chrome activeTab and not HOST consent.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createSelectionGesture, SELECTION_MENU} from './selection_gesture.mjs';
import {createSelectionPort} from './selection_port.mjs';
import {createWorker} from './worker.mjs';

const origin = 'https://canvas.example.test', url = origin + '/courses/11?private=CANARY';
const uuid = n => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`;
const hello = {type:'selection-hello', version:1, session:uuid(900), source_origin:origin, lifetime_seconds:300, authority:'preview-only'};
const ack = id => ({type:'selection-receipt', session:uuid(900), id, status:'preview-pending', preview_id:uuid(901), authority:'preview-only'});
const flush = async () => { for (let n = 0; n < 40; n++) await Promise.resolve(); };
function event() {
  const listeners = new Set();
  return {listeners, addListener:f => listeners.add(f), removeListener:f => listeners.delete(f),
    fire(...args) { for (const f of [...listeners]) f(...args); }};
}

function fixture({auto = true, hold = false} = {}) {
  const log = [], ports = [], timers = new Map(), state = {grant:true, now:100, ids:0, held:null};
  let seq = 0;
  const chrome = {
    action:{onClicked:event(), setBadgeText:async () => {}},
    runtime:{get lastError() { return {message:'PRIVATE native'}; },
      connectNative(host) {
        const port = {host, onMessage:event(), onDisconnect:event(), sent:[], closed:0,
          postMessage(message) {
            if (port.closed) throw Error('PRIVATE closed');
            port.sent.push(message); log.push(['post', message.type]);
            if (!auto) return;
            if (message.type === 'selection-hello') port.onMessage.fire(hello);
            else if (message.type === 'selection') port.onMessage.fire(ack(message.id));
          },
          disconnect() { port.closed++; }};
        ports.push(port); log.push(['connect']); return port;
      }},
    tabs:{create:async () => ({id:50}), query() { log.push(['query']); throw Error('focus query'); },
      get:async id => { log.push(['get', id]); return {id, url}; }},
    scripting:{executeScript:async args => {
      log.push(['execute', args.target.tabId, JSON.stringify(args.target.frameIds)]);
      if (hold) await new Promise(resolve => { state.held = resolve; });
      return [{frameId:0, documentId:'doc', result:{text:'Synthetic selection', href:url}}];
    }}};
  // Gesture and every accepted layer share one swappable injected grant.
  const portOptions = {chrome, allowedOrigin:origin, hasGrant:(...a) => f.grant(...a), clock:() => state.now,
    setTimer(fn, delay) { const id = ++seq; timers.set(id, {fn, delay}); return id; },
    clearTimer:id => timers.delete(id)};
  const port = createSelectionPort(portOptions);
  const f = {log, ports, timers, state, chrome, port, portOptions, grant:() => state.grant};
  f.gestureOptions = {allowedOrigin:origin, hasGrant:(...a) => f.grant(...a), newId:() => uuid(++state.ids), port};
  f.gesture = createSelectionGesture(f.gestureOptions);
  f.info = () => ({menuItemId:SELECTION_MENU, editable:false, frameId:0, pageUrl:url});
  f.tab = () => ({id:7, url, incognito:false});
  f.source = () => ports.filter(p => p.sent.some(m => String(m.type).startsWith('selection')));
  return f;
}

test('real composition: one explicit click reads frame 0 of the event tab once and returns only a preview receipt', async () => {
  const f = fixture();
  assert.equal(f.ports.length, 0);                                  // construction connects nothing
  const receipt = await f.gesture.click(f.info(), f.tab());
  assert.deepEqual(receipt, ack(uuid(1)));
  assert.ok(Object.isFrozen(receipt));
  assert.deepEqual(f.log, [['connect'], ['post', 'selection-hello'], ['execute', 7, '[0]'], ['get', 7],
    ['post', 'selection']]);           // no tabs.query
  const [source] = f.ports;
  assert.equal(source.closed, 1);
  assert.equal(source.onMessage.listeners.size + source.onDisconnect.listeners.size, 0);
  assert.equal(source.sent[1].packet.source.url, origin + '/courses/11');   // query stripped
  assert.equal(f.timers.size, 0);
  assert.deepEqual(f.gesture.status(), {phase:'idle'});
  assert.deepEqual(f.port.status(), {phase:'idle', connected:false});
  assert.ok(!JSON.stringify([receipt, f.gesture.status()]).includes('Synthetic'));
});

test('navigation worker isolation: toolbar toggles and selection cancel never cross-retire', async () => {
  const f = fixture({auto:false});
  const worker = createWorker({chrome:f.chrome, schedule:f.portOptions.setTimer, cancel:f.portOptions.clearTimer});
  worker.install();
  f.chrome.action.onClicked.fire();
  const nav = f.ports[0];
  nav.onMessage.fire({type:'hello', version:1, session:uuid(88), capabilities:['navigate.doordash-home'], reads:false, screen:false, accounts:false});
  assert.equal(worker.status().controller.state, 'ready');
  assert.equal(f.log.filter(e => e[0] === 'execute').length, 0);    // toolbar click reads nothing
  const pending = f.gesture.click(f.info(), f.tab());
  await flush();
  const source = f.ports[1];
  f.chrome.action.onClicked.fire();                                 // toolbar disconnect mid-capture
  assert.equal(nav.closed, 1);
  assert.equal(source.closed, 0);
  assert.equal(f.gesture.status().phase, 'active');
  source.onMessage.fire(hello); await flush();
  source.onMessage.fire(ack(uuid(1)));
  assert.deepEqual(await pending, ack(uuid(1)));
  f.chrome.action.onClicked.fire();                                 // reconnect navigation
  const nav2 = f.ports[2];
  assert.equal(f.gesture.click(f.info(), f.tab()) instanceof Promise, true);
  await flush();
  f.gesture.cancel(); f.gesture.revoke();
  assert.equal(nav2.closed, 0);
  assert.equal(worker.status().connected, true);
  assert.equal(f.ports[3].closed, 1);                               // only the selection port retired
  for (const p of [nav, nav2]) assert.ok(!p.sent.some(m => String(m.type).startsWith('selection')));
});

test('reentrant cancellation at each real-stack callback leaves no port, timer or read, and the next click works', async () => {
  const stages = ['gesture-grant', 'port-grant', 'connect', 'execute'];
  for (const stage of stages) {
    const f = fixture({hold:stage === 'execute'});
    let grants = 0;
    f.grant = () => {
      grants++;
      if ((stage === 'gesture-grant' && grants === 2) || (stage === 'port-grant' && grants === 3)) f.gesture.cancel();
      return f.state.grant;
    };
    const connect = f.chrome.runtime.connectNative;
    if (stage === 'connect') f.chrome.runtime.connectNative = host => { const p = connect(host); f.gesture.cancel(); return p; };
    const result = f.gesture.click(f.info(), f.tab());
    if (stage === 'execute') { await flush(); f.gesture.cancel(); f.state.held(); }
    assert.equal(await result, null, stage);
    await flush();
    assert.ok(f.ports.every(p => p.closed === 1), stage);            // any orphan was closed
    assert.equal(f.timers.size, 0, stage);
    assert.equal(f.log.filter(e => e[0] === 'post' && e[1] === 'selection').length, 0, stage);  // no text sent
    if (stage !== 'execute') assert.equal(f.log.filter(e => e[0] === 'execute').length, 0, stage);
    assert.deepEqual(f.gesture.status(), {phase:'idle'}, stage);
    f.grant = () => f.state.grant;
    f.chrome.runtime.connectNative = connect;
    if (stage === 'execute') f.chrome.scripting.executeScript = async () => [{frameId:0, documentId:'doc', result:{text:'x', href:url}}];
    assert.equal((await f.gesture.click(f.info(), f.tab()))?.status, 'preview-pending', stage + ' recovery');
  }
});

test('terminal close mid-capture closes the accepted port, discards late results and refuses every later click', async t => {
  const f = fixture({hold:true});
  const pending = f.gesture.click(f.info(), f.tab());
  await flush();
  f.gesture.close();
  assert.equal(await pending, null);
  f.state.held(); await flush();
  assert.deepEqual(f.port.status(), {phase:'closed', connected:false});
  assert.ok(f.ports.every(p => p.closed === 1));
  assert.equal(f.timers.size, 0);
  assert.deepEqual(f.log.filter(e => e[0] === 'post'), [['post','selection-hello']]);
  const before = f.ports.length;
  assert.equal(await f.gesture.click(f.info(), f.tab()), null);
  f.gesture.close(); f.gesture.cancel();
  assert.equal(f.ports.length, before);
  assert.deepEqual(f.gesture.status(), {phase:'closed'});

  // Reentrant terminal close requested from inside cancel cleanup.
  const g = fixture();
  let closes = 0, cancels = 0;
  const wrapped = {capture:g.port.capture, cancel() { cancels++; g.port.cancel(); h.close(); h.close(); },
    close() { closes++; g.port.close(); }};
  const h = createSelectionGesture({...g.gestureOptions, port:wrapped});
  h.cancel();
  assert.equal(cancels, 1);
  assert.deepEqual(h.status(), {phase:'closed'});
  assert.equal(await h.click(g.info(), g.tab()), null);
  assert.equal(g.ports.length, 0);
  // Primary repaired §33 F1: terminal cleanup must reach the owned port.
  t.diagnostic(`nested-close port.close calls=${closes}`);
  assert.equal(closes, 1);
  assert.equal(g.port.status().phase, 'closed');
});

test('proxy traps and reentry during the snapshot cannot double-capture or redirect the read', async () => {
  const f = fixture();
  const reads = new Map();
  let reentered = null;
  const trap = (target, label, hook) => new Proxy(target, {
    getOwnPropertyDescriptor(t, key) {
      reads.set(label + '.' + String(key), (reads.get(label + '.' + String(key)) || 0) + 1);
      if (hook && key === 'url') hook();
      return Reflect.getOwnPropertyDescriptor(t, key);
    },
    get() { throw Error('get trap must not run'); }});
  const info = trap(f.info(), 'info');
  const tab = trap(f.tab(), 'tab', () => { reentered = f.gesture.click(f.info(), {id:9, url, incognito:false}); });
  const receipt = await f.gesture.click(info, tab);
  assert.deepEqual(receipt, ack(uuid(1)));
  assert.equal(await reentered, null);                               // one active click only
  for (const [key, count] of reads) assert.equal(count, 1, key);
  assert.equal(reads.has('info.selectionText'), false);
  assert.deepEqual(f.log.filter(e => e[0] === 'execute'), [['execute', 7, '[0]']]);

  // A trap that cancels and immediately starts a replacement click: exactly one capture, for the replacement.
  const g = fixture();
  let replacement = null;
  const cancelling = trap(g.tab(), 'tab2', () => { g.gesture.cancel(); replacement = g.gesture.click(g.info(), {id:12, url, incognito:false}); });
  assert.equal(await g.gesture.click(g.info(), cancelling), null);
  assert.equal((await replacement)?.status, 'preview-pending');
  assert.deepEqual(g.log.filter(e => e[0] === 'execute'), [['execute', 12, '[0]']]);
});

test('canonical configuration and exact event metadata refuse before any read or connect', async () => {
  for (const bad of [origin + '/', origin + ':443', origin + ':8443', 'http://canvas.example.test',
    'https://u@canvas.example.test', 'https://Canvas.example.test', origin + '/path', ' ' + origin, 'not a url'])
    assert.throws(() => createSelectionGesture({allowedOrigin:bad, hasGrant:() => true, newId:() => uuid(1), port:fixture().port}), undefined, bad);
  const f = fixture();
  const infos = [{frameUrl:origin + '/frame'}, {frameUrl:null}, {frameId:'0'}, {editable:0}, {menuItemId:SELECTION_MENU + ' '},
    {pageUrl:url + '#x'}, {pageUrl:undefined}];
  const tabs = [{incognito:true}, {incognito:undefined}, {id:2147483648}, {id:1.5}, {url:origin + ':8443/x'},
    {url:url + '\n'}, {url:origin + '/' + 'a'.repeat(4096)}];
  for (const change of infos) assert.equal(await f.gesture.click({...f.info(), ...change}, f.tab()), null, JSON.stringify(change));
  for (const change of tabs) {
    const tab = {...f.tab(), ...change};
    assert.equal(await f.gesture.click({...f.info(), pageUrl:tab.url}, tab), null, JSON.stringify(change).slice(0, 80));
  }
  assert.equal(await f.gesture.click(f.info(), undefined), null);
  assert.equal(await f.gesture.click(null, f.tab()), null);
  assert.equal(f.ports.length + f.log.length + f.state.ids, 0);      // no id, read, query or connect
  assert.equal((await f.gesture.click({...f.info(), frameUrl:url}, f.tab()))?.status, 'preview-pending');
});

test('host preflight refusal and reused id both prevent page reads', async () => {
  // A refused host hello must prevent injection.
  const f = fixture({auto:false});
  const pending = f.gesture.click(f.info(), f.tab());
  await flush();
  const source = f.ports[0];
  assert.deepEqual(f.log, [['connect'], ['post', 'selection-hello']]);
  source.onDisconnect.fire();                                        // host refusal / consent revoked
  assert.equal(await pending, null);
  assert.equal(source.sent.length, 1);                               // text never left the extension
  // Reused capture ids are refused before a second page read.
  const g = fixture();
  g.gestureOptions.newId = () => uuid(5);
  const again = createSelectionGesture(g.gestureOptions);
  assert.equal((await again.click(g.info(), g.tab()))?.status, 'preview-pending');
  assert.equal(await again.click(g.info(), g.tab()), null);
  assert.equal(g.log.filter(e => e[0] === 'execute').length, 1);
  assert.equal(g.log.filter(e => e[0] === 'post' && e[1] === 'selection').length, 1);
  // Only the injected local grant prevents the read itself.
  const h = fixture(); h.state.grant = false;
  assert.equal(await h.gesture.click(h.info(), h.tab()), null);
  assert.equal(h.log.length, 0);
});
