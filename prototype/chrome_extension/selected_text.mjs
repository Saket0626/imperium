// Pure normalizer for a user-selected browser text snapshot. Candidate component:
// no chrome.*, I/O, network, storage, clock, timers, DOM or model access. The
// output is a read-only source claim; the page itself is never verified here.
// Every refusal is the same opaque Error, with no input or cause attached.

const TEXT_BYTES = 8192;
const DOCUMENT_BYTES = 128;
const URL_BYTES = 4096;
const RESULT_BYTES = 12000;
const MAX_TAB_ID = 2147483647;
const encoder = new TextEncoder();

class Refused extends Error {}

function refuse() {
  throw new Refused();
}

function bytes(value) {
  return encoder.encode(value).length;
}

// Lone UTF-16 surrogates would be silently replaced by TextEncoder; refuse them.
function wellFormed(value) {
  for (let index = 0; index < value.length; index += 1) {
    const unit = value.charCodeAt(index);
    if (unit >= 0xd800 && unit <= 0xdbff) {
      const next = value.charCodeAt(index + 1);
      if (!(next >= 0xdc00 && next <= 0xdfff)) return false;
      index += 1;
    } else if (unit >= 0xdc00 && unit <= 0xdfff) {
      return false;
    }
  }
  return true;
}

const CONTROL = /[\u0000-\u001f\u007f-\u009f]/;

// Exact plain object with own string data properties only. Values are read from
// descriptors once, so getters are never invoked and proxies cannot change them.
function closed(value, keys) {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) refuse();
  const proto = Object.getPrototypeOf(value);
  if (proto !== Object.prototype && proto !== null) refuse();
  const own = Reflect.ownKeys(value);
  if (own.length !== keys.length) refuse();
  const result = {};
  for (const key of own) {
    if (typeof key !== 'string' || !keys.includes(key)) refuse();
    const descriptor = Reflect.getOwnPropertyDescriptor(value, key);
    if (!descriptor || !('value' in descriptor)) refuse();
    result[key] = descriptor.value;
  }
  for (const key of keys) if (!(key in result)) refuse();
  return result;
}

function text(value) {
  if (typeof value !== 'string' || !wellFormed(value) || value.includes('\u0000') || !/\S/u.test(value)) refuse();
  if (bytes(value) > TEXT_BYTES) refuse();
  return value;
}

function documentId(value) {
  if (typeof value !== 'string' || value.length === 0 || !wellFormed(value) || CONTROL.test(value) || /\s/u.test(value)) refuse();
  if (bytes(value) > DOCUMENT_BYTES) refuse();
  return value;
}

function sourceUrl(value) {
  if (typeof value !== 'string' || !wellFormed(value) || CONTROL.test(value) || /\s/u.test(value)) refuse();
  if (bytes(value) > URL_BYTES) refuse();
  // Require an explicit authority; reject any userinfo marker, even an empty one.
  const match = /^https:\/\/([^/?#\\]*)/i.exec(value);
  if (!match || match[1] === '' || match[1].includes('@')) refuse();
  let parsed;
  try {
    parsed = new URL(value);
  } catch {
    refuse();
  }
  if (parsed.protocol !== 'https:' || parsed.username !== '' || parsed.password !== '' || parsed.hostname === '') refuse();
  // All query and fragment data is dropped; only origin + path are retained.
  return parsed.origin + parsed.pathname;
}

function deepFreeze(value) {
  for (const child of Object.values(value)) {
    if (child !== null && typeof child === 'object') deepFreeze(child);
  }
  return Object.freeze(value);
}

export function normalizeSelection(payload, observed) {
  try {
    const selection = closed(payload, ['text']);
    const seen = closed(observed, ['tabId', 'documentId', 'url', 'receivedAtMs']);
    const selected = text(selection.text);
    const tab = seen.tabId;
    if (typeof tab !== 'number' || !Number.isInteger(tab) || tab < 0 || tab > MAX_TAB_ID) refuse();
    const docId = documentId(seen.documentId);
    const at = seen.receivedAtMs;
    if (typeof at !== 'number' || !Number.isSafeInteger(at) || at < 0) refuse();
    const url = sourceUrl(seen.url);
    const result = {
      version: 1,
      kind: 'browser-selection',
      text: selected,
      source: { url, tab_id: tab, document_id: docId, received_at_ms: at },
      authority: 'read-only-source',
      page: 'unverified',
    };
    if (bytes(JSON.stringify(result)) > RESULT_BYTES) refuse();
    return deepFreeze(result);
  } catch {
    // Fresh opaque error: no message detail, cause, or reference to the input.
    throw new Error('selection-refused');
  }
}
