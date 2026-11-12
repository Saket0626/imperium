// CANDIDATE ONLY: not wired into a manifest, worker, native wire or broker.
// A future explicit gesture + scoped read grant is required in addition to
// Chrome activeTab/scripting. No request for either permission happens here.
import {normalizeSelection} from './selected_text.mjs';

// Serialized by Chrome into its ISOLATED world: no closures or external code.
// Only an explicit text selection is returned, never document.body/innerHTML.
// Bounds limit payloads, not hostile-page CPU/memory or OS access.
export function readSelectedText() {
  try {
    const selection = window.getSelection();
    if (!selection || selection.rangeCount !== 1 || selection.isCollapsed) return null;
    const blocked = 'input,textarea,select,[contenteditable]';
    const element = node => node?.nodeType === 1 ? node : node?.parentElement;
    if (document.activeElement?.closest(blocked) || element(selection.anchorNode)?.closest(blocked)
        || element(selection.focusNode)?.closest(blocked)) return null;
    // Endpoints alone miss an editable node in the middle of a selection.
    // Inspect only element metadata, never form values or HTML; fail closed on
    // a broad/complex range rather than returning a partial text snapshot.
    const range = selection.getRangeAt(0);
    const ancestor = range.commonAncestorContainer;
    const scope = ancestor?.nodeType === 3 ? ancestor.parentElement : ancestor;
    const controls = scope?.querySelectorAll(blocked);
    if (!controls || controls.length > 128) return null;
    for (const node of controls) if (range.intersectsNode(node)) return null;
    const text = selection.toString();
    if (typeof text !== 'string' || text.length > 8192 || !text.trim() || text.includes('\0')) return null;
    for (const value of text) {
      const code = value.codePointAt(0);
      if (code >= 0xd800 && code <= 0xdfff) return null;
    }
    if (new TextEncoder().encode(text).length > 8192) return null;
    return {text, href: window.location.href};
  } catch {
    return null;
  }
}

const fail = () => new Error('selection-capture-refused');
function originOf(value) {
  if (typeof value !== 'string' || value.length > 4096 || /[\x00-\x20\x7f]/u.test(value)) throw fail();
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.username || url.password) throw fail();
  return url.origin;
}

export function createSelectionCapture({chrome, allowedOrigin, hasGrant, clock} = {}) {
  try {
    if (originOf(allowedOrigin) !== allowedOrigin || typeof hasGrant !== 'function' || typeof clock !== 'function'
        || typeof chrome?.tabs?.query !== 'function' || typeof chrome?.tabs?.get !== 'function'
        || typeof chrome?.scripting?.executeScript !== 'function') throw fail();
  } catch {
    throw new Error('selection-capture-dependencies');
  }
  let generation = 0, busy = false, closed = false;
  const current = ticket => !closed && ticket === generation;
  const allowed = ticket => current(ticket) && hasGrant(allowedOrigin) === true && current(ticket);
  return Object.freeze({
    status: () => Object.freeze({busy, closed, generation}),
    cancel() { generation++; busy = false; },
    close() { closed = true; generation++; busy = false; },
    async capture(clickedTab) {
      if (closed || busy) throw fail();
      const ticket = ++generation;
      busy = true;
      let started = false;
      try {
        if (!allowed(ticket)) throw fail();
        started = true;
        // An action adapter must supply the tab from its actual gesture event.
        // Legacy query mode remains only for the isolated pre-integration API.
        const tabs = clickedTab === undefined
          ? await chrome.tabs.query({active: true, currentWindow: true})
          : [{id: clickedTab?.id, url: clickedTab?.url}];
        if (!allowed(ticket)) return null;
        if (!Array.isArray(tabs) || tabs.length !== 1) throw fail();
        const tabId = tabs[0]?.id, url = tabs[0]?.url;
        if (!Number.isInteger(tabId) || tabId < 0 || tabId > 2147483647 || originOf(url) !== allowedOrigin) throw fail();
        if (!allowed(ticket)) return null;
        const results = await chrome.scripting.executeScript({
          target: {tabId, frameIds: [0]}, world: 'ISOLATED', func: readSelectedText
        });
        if (!allowed(ticket)) return null;
        if (!Array.isArray(results) || results.length !== 1) throw fail();
        const frameId = results[0]?.frameId, documentId = results[0]?.documentId;
        const result = results[0]?.result;
        if (frameId !== 0 || !result || result.href !== url) throw fail();
        const text = result.text;
        if (!allowed(ticket)) return null;
        const after = await chrome.tabs.get(tabId);
        if (!allowed(ticket)) return null;
        if (after?.id !== tabId || after?.url !== url) throw fail();
        const receivedAtMs = clock();
        if (!allowed(ticket)) return null;
        const packet = normalizeSelection({text}, {tabId, documentId, url, receivedAtMs});
        if (!allowed(ticket)) return null;
        return packet;
      } catch {
        if (!current(ticket)) return null;
        if (started) {
          let stillAllowed = false;
          try { stillAllowed = allowed(ticket); } catch {}
          if (!stillAllowed) return null;
        }
        throw fail();
      } finally {
        if (current(ticket)) busy = false;
      }
    }
  });
}
