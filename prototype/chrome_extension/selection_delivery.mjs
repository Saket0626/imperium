// UNINSTALLED orchestration only. Injected capture and native send; no listeners,
// permission requests or port creation. HOST chat Use is the sole storage step.
import {createSelectionLifecycle} from './selection_lifecycle.mjs';
import {createSelectionSender} from './selection_sender.mjs';

export function createSelectionDelivery(options = {}) {
  const {clock, setTimer, clearTimer} = options;
  const lifecycle = createSelectionLifecycle(options);
  const sender = createSelectionSender(options);
  let active = null, closed = false, checking = false, lastTime = -1;
  const attempts = new Set(); // Object lifetime, including refused/canceled preflights.
  function current(op) { return active === op && !op.finishing && !closed; }
  function finish(op, receipt = null) {
    if (active !== op || op.finishing) return;
    op.finishing = true; op.phase = 'finished';
    const wait = op.wait; op.wait = null;
    lifecycle.cancel(); sender.stop();
    const timer = op.timer; op.timer = null;
    if (timer) {
      timer.active = false;
      if (timer.ready) { try { clearTimer(timer.handle); } catch {} }
    }
    active = null; wait?.(false); op.resolve(receipt);
  }
  function valid(op) {
    if (!current(op) || checking) return false;
    let value; checking = true;
    try { value = clock(); } catch { value = NaN; }
    finally { checking = false; }
    if (!current(op)) return false;
    if (!Number.isSafeInteger(value) || value < 0 || value < lastTime
        || value >= op.deadline) { finish(op); return false; }
    lastTime = value; return true;
  }
  function exchange(op, phase, action) {
    return new Promise(resolve => {
      if (!valid(op)) { resolve(false); return; }
      op.phase = phase; op.wait = resolve;
      let accepted = false;
      try { accepted = action(); } catch {}
      if (!accepted && current(op)) finish(op);
    });
  }
  async function run(op, tab, id) {
    try {
      // Current HOST permission must produce a closed, validated hello before
      // any browser injection. It is a preflight, not a lasting read grant.
      if (!await exchange(op, 'hello', () => sender.start()) || !valid(op)) return;
      op.phase = 'capturing';
      const captured = await lifecycle.begin(tab);
      if (!valid(op) || !captured) { finish(op); return; }
      // Explicitly ephemeral, not a forged human confirmation.
      const packet = lifecycle.takeForHostPreview(captured.generation);
      if (!valid(op)) return;
      if (!await exchange(op, 'receipt', () => sender.offer(id, packet)) || !valid(op)) return;
      finish(op, sender.status().receipt);
    } catch { finish(op); }
  }
  return Object.freeze({
    status() { return Object.freeze({phase: checking ? 'checking' : closed ? 'closed' : active?.phase ?? 'idle'}); },
    begin(clickedTab, id) {
      if (active || closed || checking) return Promise.resolve(null);
      if (typeof id !== 'string' || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(id)
          || attempts.has(id) || attempts.size >= 64) return Promise.resolve(null);
      // Consume before reflective tab access, clocks, timers, permission
      // callbacks or native sends. Neither cancellation nor reconnect resets it.
      attempts.add(id);
      let resolve;
      const promise = new Promise(done => { resolve = done; });
      const op = {resolve, phase:'capturing', deadline:Infinity, wait:null, timer:null, finishing:false};
      active = op;
      let tab;
      try {
        if (typeof id !== 'string' || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(id)) throw Error();
        // Snapshot the gesture before even injected timer/clock callbacks run.
        tab = {id:clickedTab?.id, url:clickedTab?.url};
      } catch { finish(op); return promise; }
      if (!valid(op) || lastTime > Number.MAX_SAFE_INTEGER - 5000) { finish(op); return promise; }
      op.deadline = lastTime + 5000;
      const timer = {active:true,ready:false,handle:null}; op.timer = timer;
      try {
        timer.handle = setTimer(() => { if (timer.active) finish(op); },5000);
        timer.ready = true;
        if (!timer.active || !current(op)) { try { clearTimer(timer.handle); } catch {} }
      } catch { finish(op); }
      if (current(op)) void run(op, tab, id);
      return promise;
    },
    receive(message) {
      const op = active;
      if (!op || !valid(op)) return false;
      if (op.phase !== 'hello' && op.phase !== 'receipt') { finish(op); return false; }
      if (!sender.receive(message) || !valid(op)) { finish(op); return false; }
      const resolve = op.wait; op.wait = null;
      // Set state before releasing a continuation; duplicate messages refuse.
      op.phase = 'continuing'; resolve?.(true); return true;
    },
    cancel() { if (active) finish(active); },
    revoke() { if (active) finish(active); },
    disconnect() { if (active) finish(active); },
    close() { if (active) finish(active); closed = true; lifecycle.close(); sender.stop(); }
  });
}
