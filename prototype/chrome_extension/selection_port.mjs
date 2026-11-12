// UNINSTALLED, explicitly invoked source-only port adapter. No ambient Chrome,
// global action listeners, startup connect or permission requests. Navigation's
// worker/port is never imported, inspected or stopped. Receipt = HOST preview.
import {createSelectionDelivery} from './selection_delivery.mjs';
export const SELECTION_HOST = 'com.imperium.companion';

export function createSelectionPort(options = {}) {
  const {chrome, allowedOrigin, hasGrant} = options;
  if (typeof chrome?.runtime?.connectNative !== 'function') throw new Error('selection-port-refused');
  let link = null, closed = false, checking = false, retiring = false;
  const delivery = createSelectionDelivery({...options, send(message) {
    const current = link;
    if (!current || current.retired || !current.port) throw new Error('selection-port-refused');
    return current.port.postMessage(message);
  }});
  function detach(current) {
    try { current.port?.onMessage.removeListener(current.message); } catch {}
    try { current.port?.onDisconnect.removeListener(current.disconnected); } catch {}
  }
  function retire(current) {
    if (link !== current || current.retired) return;
    current.retired = true; retiring = true; link = null;
    delivery.cancel();
    detach(current);
    try { current.port?.disconnect(); } catch {}
    retiring = false;
  }
  return Object.freeze({
    status() {
      return Object.freeze({phase:checking ? 'checking' : closed ? 'closed' : link ? 'active' : 'idle',
        connected:!checking && link !== null && link.port !== null});
    },
    async capture(clickedTab, id) {
      if (closed || link || checking || retiring) return null;
      const current = {port:null, retired:false, message:null, disconnected:null};
      link = current;
      try {
        // Capture callback's tab values before dependencies can change focus.
        const tab = {id:clickedTab?.id,url:clickedTab?.url};
        if (!Number.isSafeInteger(tab.id) || tab.id < 0 || tab.id > 2147483647
            || typeof tab.url !== 'string' || new URL(tab.url).origin !== allowedOrigin
            || typeof id !== 'string' || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(id)) throw Error();
        let granted; checking = true;
        try { granted = hasGrant(allowedOrigin); } finally { checking = false; }
        if (granted !== true || link !== current || closed) { retire(current); return null; }
        const port = chrome.runtime.connectNative(SELECTION_HOST);
        // connectNative can synchronously reenter cancellation in an injected
        // runtime; close its orphan result without touching a replacement.
        if (link !== current || closed) { try { port.disconnect(); } catch {} return null; }
        current.port = port;
        current.message = message => {
          if (link !== current) return;
          if (!delivery.receive(message)) retire(current);
        };
        current.disconnected = () => {
          try { void chrome.runtime.lastError; } catch {} // consume, never log
          if (link === current) { delivery.disconnect(); retire(current); }
        };
        port.onMessage.addListener(current.message);
        if (link !== current) { detach(current); return null; }
        port.onDisconnect.addListener(current.disconnected);
        if (link !== current) { detach(current); return null; }
        const result = await delivery.begin(tab,id);
        if (link !== current || closed) return null;
        retire(current); // EOF preserves an already accepted host preview.
        return result;
      } catch { retire(current); return null; }
    },
    cancel() { if (link) retire(link); },
    revoke() { if (link) retire(link); },
    close() { closed = true; if (link) retire(link); delivery.close(); }
  });
}
