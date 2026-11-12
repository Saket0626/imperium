// Navigation-only extension controller for the PROPOSED native bridge wire.
// Dependency-injected: no chrome.*, network, filesystem, OS or timers. It never
// observes a page; a tab result is the extension's own report, and a receipt is
// a host claim. A command id is recorded before createTab is awaited and is
// never executed twice, including after errors, stop or reconnect.
//
// Reentrancy: report/send/createTab may call stop/start/poll/receive. Every
// state change happens BEFORE a callback runs, and the captured generation is
// rechecked AFTER each callback; an interrupted step never resumes.

export const VERSION = 1;
export const URL = 'https://www.doordash.com/';
export const CAPABILITY = 'navigate.doordash-home';
export const ID_LIMIT = 64;
const MAX_TAB_ID = 2147483647;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const RECEIPTS = new Set(['queued', 'dispatched', 'not-sent', 'outcome-unknown',
  'extension-reported-opened', 'extension-reported-failed']);

// Exact plain-object schema: own string data properties only, no accessors.
function closed(message, keys) {
  if (message === null || typeof message !== 'object' || Array.isArray(message)) return false;
  const proto = Object.getPrototypeOf(message);
  if (proto !== Object.prototype && proto !== null) return false;
  const own = Reflect.ownKeys(message);
  if (own.length !== keys.length) return false;
  for (const key of own) {
    if (typeof key !== 'string' || !keys.includes(key)) return false;
    const descriptor = Object.getOwnPropertyDescriptor(message, key);
    if (!descriptor || !('value' in descriptor)) return false;
  }
  return true;
}

const isUuid = (value) => typeof value === 'string' && UUID.test(value);

function helloReply(message) {
  if (!closed(message, ['type', 'version', 'session', 'capabilities', 'reads', 'screen', 'accounts'])) return false;
  const caps = message.capabilities;
  return message.type === 'hello' && message.version === VERSION && isUuid(message.session)
    && Array.isArray(caps) && Object.getPrototypeOf(caps) === Array.prototype
    && Reflect.ownKeys(caps).length === 2 && caps.length === 1 && caps[0] === CAPABILITY
    && message.reads === false && message.screen === false && message.accounts === false;
}

export function createController({ send, createTab, report } = {}) {
  if (typeof send !== 'function' || typeof createTab !== 'function'
      || (report !== undefined && typeof report !== 'function')) {
    throw new TypeError('controller-dependencies');
  }
  let state = 'stopped';
  let session = null;
  let generation = 0;
  let pending = null;          // id awaiting tab completion or receipt
  let tabInvoked = false;      // whether createTab was called for `pending`
  let lastError = null;
  const operations = new Map(); // id -> record; every id ever seen (lifetime bound)

  const snapshot = (op) => ({ ...op });
  const publish = (op) => {
    if (!report) return;
    try { report(snapshot(op)); } catch { /* reporting never changes protocol state */ }
  };

  // All mutation first, callbacks last: a reentrant stop() sees `stopped` and
  // returns; a reentrant start() begins a fresh generation that halt never touches.
  function halt(reason) {
    const op = pending === null ? null : operations.get(pending);
    generation += 1;
    pending = null;
    session = null;
    state = 'stopped';
    lastError = reason;
    if (op) {
      if (op.status === 'tab-pending') op.status = tabInvoked ? 'outcome-unknown' : 'not-sent';
      else if (op.receipt === null) op.receipt = 'not-received';
    }
    tabInvoked = false;
    if (op) publish(op);
    return { ok: false, reason };
  }

  function transmit(message, next) {
    const at = generation;
    state = next;
    try {
      const result = send(message);
      // Attach a rejection handler even if send synchronously stopped/restarted us.
      Promise.resolve(result).then(undefined, () => {
        if (at === generation) halt('send-failed');
      });
    } catch {
      return at === generation ? halt('send-failed') : { ok: false, reason: 'interrupted' };
    }
    return at === generation ? { ok: true } : { ok: false, reason: 'interrupted' };
  }

  function complete(id, at, result, tabId) {
    if (at !== generation || state !== 'awaiting-tab' || pending !== id) return;
    const op = operations.get(id);
    op.status = 'reported-' + result;
    op.tab_id = tabId;
    state = 'awaiting-receipt';
    publish(op);
    if (at !== generation || state !== 'awaiting-receipt' || pending !== id) return;
    transmit({ type: 'result', session, id, status: result, tab_id: tabId }, 'awaiting-receipt');
  }

  function navigate(id) {
    if (operations.has(id)) return halt('duplicate-id');
    if (operations.size >= ID_LIMIT) return halt('id-limit');
    const at = generation;
    const op = { id, url: URL, status: 'tab-pending', tab_id: null, receipt: null,
                 page: 'not-observed', authority: 'public-navigation-only' };
    operations.set(id, op);   // recorded before createTab is awaited
    pending = id;
    tabInvoked = false;
    state = 'awaiting-tab';
    publish(op);
    if (at !== generation) return { ok: false, reason: 'interrupted' };
    tabInvoked = true;
    let promise;
    try {
      promise = Promise.resolve(createTab({ url: URL, active: true }));
    } catch {
      promise = Promise.reject(new Error('createTab'));
    }
    promise.then((tab) => {
      if (at !== generation || state !== 'awaiting-tab' || pending !== id) return;
      let tabId;
      try { tabId = tab !== null && typeof tab === 'object' ? tab.id : undefined; }
      catch { if (at === generation) halt('tab-report'); return; }
      if (at !== generation || state !== 'awaiting-tab' || pending !== id) return;
      if (!Number.isSafeInteger(tabId) || tabId < 0 || tabId > MAX_TAB_ID) {
        halt('tab-report');                                   // may have opened: unknown
        return;
      }
      complete(id, at, 'opened', tabId);
    }, () => complete(id, at, 'failed', null));
    return at === generation ? { ok: true } : { ok: false, reason: 'interrupted' };
  }

  return {
    start() {
      if (state !== 'stopped') return { ok: false, reason: 'not-stopped' };
      generation += 1;
      lastError = null;
      return transmit({ type: 'hello', version: VERSION }, 'awaiting-hello');
    },

    poll() {
      if (state !== 'ready') return { ok: false, reason: 'not-ready' };
      return transmit({ type: 'poll', session }, 'awaiting-poll');
    },

    receive(message) {
      if (state === 'stopped') return { ok: false, reason: 'stopped' };
      if (state === 'awaiting-hello') {
        if (!helloReply(message)) return halt('bad-hello');
        session = message.session;
        state = 'ready';
        return { ok: true };
      }
      if (state === 'awaiting-poll') {
        if (closed(message, ['type', 'session']) && message.type === 'idle' && message.session === session) {
          state = 'ready';
          return { ok: true };
        }
        if (closed(message, ['type', 'session', 'id', 'url']) && message.type === 'navigate'
            && message.session === session && isUuid(message.id) && message.url === URL) {
          return navigate(message.id);
        }
        return halt('bad-poll-reply');
      }
      if (state === 'awaiting-receipt') {
        if (closed(message, ['type', 'session', 'id', 'status']) && message.type === 'receipt'
            && message.session === session && message.id === pending
            && typeof message.status === 'string' && RECEIPTS.has(message.status)) {
          const op = operations.get(pending);
          op.receipt = message.status;
          pending = null;
          state = 'ready';
          publish(op);
          return { ok: true };
        }
        return halt('bad-receipt');
      }
      // ready or awaiting-tab: nothing is expected from the host.
      return halt('unexpected-message');
    },

    stop() {
      if (state !== 'stopped') halt(null);
      return { ok: true };
    },

    status() {
      return {
        state, session, lastError, seen: operations.size, limit: ID_LIMIT,
        operations: [...operations.values()].map(snapshot),
        claims: 'tab results are extension self-reports; receipts are host claims; no page observed',
      };
    },
  };
}
