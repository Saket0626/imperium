// UNWIRED source-only native client. No Chrome, timers, storage or ambient I/O.
// A receipt means volatile HOST preview only. The host chat still requires Use
// before persistent admission. Lost acknowledgments are unknown, never retried.
import {normalizeSelection} from './selected_text.mjs';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const fail = () => new Error('selection-sender-refused');
function closed(value, keys) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw fail();
  if (![Object.prototype, null].includes(Object.getPrototypeOf(value))) throw fail();
  const own = Reflect.ownKeys(value);
  if (own.length !== keys.length) throw fail();
  const copy = {};
  for (const key of own) {
    if (typeof key !== 'string' || !keys.includes(key)) throw fail();
    const descriptor = Object.getOwnPropertyDescriptor(value, key);
    if (!descriptor || !('value' in descriptor)) throw fail();
    copy[key] = descriptor.value;
  }
  return copy;
}
const uuid = value => typeof value === 'string' && UUID.test(value);

export function createSelectionSender({send, allowedOrigin, hasGrant} = {}) {
  if (typeof send !== 'function' || typeof hasGrant !== 'function') throw fail();
  try {
    const parsed = new URL(allowedOrigin);
    if (parsed.protocol !== 'https:' || parsed.origin !== allowedOrigin) throw fail();
  } catch { throw fail(); }
  let phase = 'stopped', session = null, pending = null, generation = 0;
  let checking = false, sequence = 0, receipt = null;
  const attempts = new Set(); // Never reset on start/stop/reconnect.
  function halt() {
    ++generation; ++sequence; phase = 'stopped'; session = null;
    pending = null; receipt = null;
    return false;
  }
  function granted(ticket) {
    if (checking || ticket !== generation) return false;
    let result; checking = true;
    try { result = hasGrant(allowedOrigin); } catch { result = false; }
    finally { checking = false; }
    return result === true && ticket === generation;
  }
  function transmit(message, next) {
    const ticket = generation, serial = ++sequence;
    phase = next;
    try {
      Promise.resolve(send(Object.freeze(message))).catch(() => {
        if (ticket === generation && serial === sequence) halt();
      });
    } catch { if (ticket === generation) halt(); return false; }
    return ticket === generation;
  }
  return Object.freeze({
    status() {
      // No text/session/id exposure while an injected permission callback runs.
      return Object.freeze(checking ? {phase: 'checking'} :
        {phase, attempts: attempts.size, receipt});
    },
    stop: halt,
    start() {
      if (checking || phase !== 'stopped') return false;
      const ticket = ++generation;
      if (!granted(ticket)) return ticket === generation ? halt() : false;
      return transmit({type: 'selection-hello', version: 1}, 'awaiting-hello');
    },
    offer(id, packet) {
      if (checking || phase !== 'ready') return false;
      const ticket = generation;
      try {
        if (!uuid(id) || attempts.has(id) || attempts.size >= 64) throw fail();
        // Consume before reflective validation and permission callbacks.
        attempts.add(id);
        const p = closed(packet, ['version', 'kind', 'text', 'source', 'authority', 'page']);
        const s = closed(p.source, ['url', 'tab_id', 'document_id', 'received_at_ms']);
        if (p.version !== 1 || p.kind !== 'browser-selection'
            || p.authority !== 'read-only-source' || p.page !== 'unverified') throw fail();
        const copy = normalizeSelection({text: p.text}, {tabId: s.tab_id,
          documentId: s.document_id, url: s.url, receivedAtMs: s.received_at_ms});
        if (copy.source.url !== s.url || new URL(s.url).origin !== allowedOrigin) throw fail();
        if (ticket !== generation || phase !== 'ready') return false;
        if (!granted(ticket)) return ticket === generation ? halt() : false;
        pending = id; receipt = null;
        return transmit({type: 'selection', session, id, packet: copy}, 'awaiting-receipt');
      } catch { return ticket === generation ? halt() : false; }
    },
    receive(value) {
      if (checking || phase === 'stopped') return false;
      const ticket = generation, expected = phase;
      try {
        const reply = closed(value, expected === 'awaiting-hello' ?
          ['type', 'version', 'session', 'source_origin', 'lifetime_seconds', 'authority'] :
          ['type', 'session', 'id', 'status', 'preview_id', 'authority']);
        if (ticket !== generation || phase !== expected) return false;
        if (!granted(ticket)) return ticket === generation ? halt() : false;
        if (expected === 'awaiting-hello') {
          if (reply.type !== 'selection-hello' || reply.version !== 1 || !uuid(reply.session)
              || reply.source_origin !== allowedOrigin || reply.lifetime_seconds !== 300
              || reply.authority !== 'preview-only') throw fail();
          session = reply.session;
        } else {
          if (expected !== 'awaiting-receipt' || reply.type !== 'selection-receipt'
              || reply.session !== session || reply.id !== pending
              || reply.status !== 'preview-pending' || !uuid(reply.preview_id)
              || reply.authority !== 'preview-only') throw fail();
          receipt = Object.freeze({...reply}); pending = null;
        }
        ++sequence; phase = 'ready'; return true;
      } catch { return ticket === generation ? halt() : false; }
    }
  });
}
