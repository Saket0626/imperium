// UNINSTALLED injected selection worker. No ambient Chrome, top-level
// registration, manifest, storage or permission requests. One accepted
// SelectionPort/delivery per worker object; the navigation action and its native
// port are never touched. Menu visibility/status is NOT read authority: only an
// exact clicked info+tab, the current gesture, the injected local hasGrant (this
// dispatch only; NOT host consent or Chrome permission) and the HOST hello
// preflight gate an actual read. Receipt = HOST preview only.
import {createSelectionGesture} from './selection_gesture.mjs';
import {createSelectionPort} from './selection_port.mjs';

const fail = () => new Error('selection-worker-refused');
const fn = value => typeof value === 'function';
const event = value => fn(value?.addListener) && fn(value?.removeListener);

export function createSelectionWorker(options = {}) {
  const {chrome, allowedOrigin, hasGrant, newId, clock, setTimer, clearTimer} = options;
  if (!fn(chrome?.contextMenus?.create) || !fn(chrome?.contextMenus?.update)
      || !event(chrome?.contextMenus?.onClicked) || !event(chrome?.runtime?.onInstalled)) throw fail();
  let port, gesture;
  try { port = createSelectionPort({chrome, allowedOrigin, hasGrant, clock, setTimer, clearTimer}); }
  catch { throw fail(); }
  try { gesture = createSelectionGesture({allowedOrigin, hasGrant, newId, port}); }
  catch { try { port.close(); } catch {} throw fail(); }
  const descriptor = gesture.menu();
  let installed = false, closed = false, menu = 'idle', setup = null, again = false, epoch = 0;
  let dispatches = 0, last = null;

  // Read and clear lastError inside a callback; never expose its message.
  function failed() {
    try { return Boolean(chrome.runtime.lastError); } catch { return true; }
  }
  // Callback-API step guarded against duplicate, late and post-close callbacks.
  function call(op, api, args, next) {
    let done = false;
    const callback = () => {
      const error = failed();
      if (done) return;
      done = true;
      if (setup !== op || closed || op.epoch !== epoch) return;
      next(error);
    };
    try { api.call(chrome.contextMenus, ...args, callback); }
    catch { if (!done) { done = true; if (setup === op && !closed) next(true); } }
  }
  function settle(op, phase) {
    if (setup !== op || closed) return;
    setup = null; menu = phase;
    if (again) { again = false; start(); }
  }
  function start() {
    if (closed) return;
    if (setup) { again = true; return; }
    const op = {epoch};
    setup = op; menu = 'pending';
    const {id, title, contexts, documentUrlPatterns} = descriptor;
    const properties = {title, contexts:[...contexts], documentUrlPatterns:[...documentUrlPatterns]};
    // Update our own id, with one bounded create fallback on update error.
    // lastError does not identify a missing item here. Never removeAll.
    call(op, chrome.contextMenus.update, [id, properties], error => {
      if (!error) { settle(op, 'ready'); return; }
      call(op, chrome.contextMenus.create, [{id, ...properties}], created => settle(op, created ? 'error' : 'ready'));
    });
  }
  const clicked = (info, tab) => {
    if (closed) return;
    let pending;
    try { pending = gesture.click(info, tab); } catch { return; }
    Promise.resolve(pending).then(receipt => {
      if (closed) return;
      dispatches++; last = receipt ? 'preview' : 'refused';
    }, () => {});
  };
  const onInstalled = () => { if (!closed) start(); };

  return Object.freeze({
    install() {
      if (installed || closed) return false;
      installed = true;
      // Synchronous registration so a menu click can wake a restarted worker.
      chrome.contextMenus.onClicked.addListener(clicked);
      chrome.runtime.onInstalled.addListener(onInstalled);
      start();
      return true;
    },
    status() {
      return Object.freeze({installed, closed, menu, gesture:gesture.status().phase, dispatches, last});
    },
    cancel() { gesture.cancel(); },
    revoke() { gesture.revoke(); },
    close() {
      if (closed) return;
      closed = true; epoch++; setup = null; again = false; menu = 'closed';
      if (installed) {
        try { chrome.contextMenus.onClicked.removeListener(clicked); } catch {}
        try { chrome.runtime.onInstalled.removeListener(onInstalled); } catch {}
      }
      gesture.close();
    }
  });
}
