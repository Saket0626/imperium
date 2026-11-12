// UNWIRED CANDIDATE: no manifest permission, listener, storage or native wire.
// begin binds the actual gesture tab. takeForHostPreview transfers ephemeral
// source claims only; it is NOT human consent. Persistent admission requires the
// separate protected host chat preview/Use. confirm is a legacy local handoff,
// never storage or action authority.
import {createSelectionCapture} from './selection_capture.mjs';

const fail = () => new Error('selection-lifecycle-refused');
export function createSelectionLifecycle({chrome, allowedOrigin, hasGrant, clock, setTimer, clearTimer} = {}) {
  if (typeof setTimer !== 'function' || typeof clearTimer !== 'function'
      || typeof hasGrant !== 'function' || typeof clock !== 'function') throw fail();
  const capture = createSelectionCapture({chrome, allowedOrigin,
    hasGrant: () => granted(generation), clock: () => now(generation)});
  let generation = 0, phase = 'idle', preview = null, timer = null, release = null;
  let deadline = null, lastNow = -1, checking = false;
  const current = ticket => phase !== 'closed' && ticket === generation;
  function granted(ticket) {
    if (!current(ticket) || checking) return false;
    let value; checking = true;
    try { value = hasGrant(allowedOrigin); } finally { checking = false; }
    return value === true && current(ticket);
  }
  const snapshot = () => Object.freeze({generation, phase, preview});
  function now(ticket) {
    if (checking) throw fail();
    let value; checking = true;
    try { value = clock(); } finally { checking = false; }
    if (!current(ticket) || !Number.isSafeInteger(value) || value < 0
        || value < lastNow || value > Number.MAX_SAFE_INTEGER - 60000) throw fail();
    lastNow = value; return value;
  }
  function disarm() {
    const old = timer; timer = null;
    if (old) { old.active = false; if (old.ready) { try { clearTimer(old.handle); } catch {} } }
  }
  function stop(next) {
    const ticket = ++generation; phase = next; preview = null; deadline = null;
    const settle = release; release = null;
    capture.cancel(); disarm(); settle?.(null);
    return ticket;
  }
  function arm(ticket, milliseconds, callback) {
    disarm();
    if (!current(ticket)) throw fail();
    const lease = {active: true, ready: false, handle: undefined}; timer = lease;
    try {
      lease.handle = setTimer(() => {
        if (!lease.active || !current(ticket)) return;
        lease.active = false; timer = null; callback();
      }, milliseconds);
      lease.ready = true;
      // A synchronous injected timer may have invalidated this lease already.
      if (!lease.active || !current(ticket)) { try { clearTimer(lease.handle); } catch {} }
    } catch {
      if (timer === lease) timer = null;
      lease.active = false;
      throw fail();
    }
  }
  function take(ticket, next) {
    if (phase !== 'preview' || !Number.isSafeInteger(ticket) || ticket !== generation) throw fail();
    disarm();
    let ok = false;
    try {
      if (now(ticket) >= deadline) { stop('preview-expired'); throw fail(); }
      ok = granted(ticket);
    } catch { if (current(ticket)) stop('refused'); }
    if (!current(ticket) || phase !== 'preview') throw fail();
    if (!ok) { stop('revoked'); throw fail(); }
    const packet = preview;
    stop(next);
    return packet;
  }
  return Object.freeze({
    status() {
      if (checking) return Object.freeze({generation, phase: 'checking', preview: null});
      if (phase === 'capturing' || phase === 'preview') {
        let ok = false; const ticket = generation;
        try {
          if (now(ticket) >= deadline) {
            if (current(ticket)) stop(phase === 'preview' ? 'preview-expired' : 'capture-expired');
          } else ok = granted(ticket);
        } catch { if (current(ticket)) stop('refused'); }
        if (current(ticket) && !ok) stop('revoked');
      }
      return snapshot();
    },
    cancel() { if (phase !== 'closed') stop('cancelled'); },
    revoke() { if (phase !== 'closed') stop('revoked'); },
    close() { if (phase !== 'closed') { stop('closed'); capture.close(); } },
    async begin(clickedTab) {
      if (phase === 'closed' || phase === 'capturing') throw fail();
      const ticket = stop('capturing');
      if (!current(ticket) || phase !== 'capturing') return null;
      let tab;
      try {
        // Copy event values before the first await; never query a newly focused tab.
        deadline = now(ticket) + 3000;
        tab = {id: clickedTab?.id, url: clickedTab?.url};
        if (!Number.isInteger(tab.id) || typeof tab.url !== 'string' || !granted(ticket)) throw fail();
        const interrupted = new Promise(resolve => { release = resolve; });
        arm(ticket, 3000, () => stop('capture-expired'));
        if (!current(ticket)) return null;
        const packet = await Promise.race([capture.capture(tab), interrupted]);
        if (!current(ticket)) return null;
        release = null; disarm();
        if (now(ticket) >= deadline) { stop('capture-expired'); return null; }
        if (!packet || !granted(ticket)) { if (current(ticket)) stop('revoked'); return null; }
        // Arm expiry before exposing text, so timer setup failure cannot publish.
        deadline = now(ticket) + 60000;
        arm(ticket, 60000, () => stop('preview-expired'));
        if (!current(ticket) || !granted(ticket)) { if (current(ticket)) stop('revoked'); return null; }
        preview = packet; phase = 'preview';
        return snapshot();
      } catch {
        if (!current(ticket)) return null;
        stop('refused'); throw fail();
      }
    },
    confirm(ticket) { return take(ticket, 'confirmed'); },
    takeForHostPreview(ticket) { return take(ticket, 'transferred'); }
  });
}
