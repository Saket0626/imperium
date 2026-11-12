// Pure normalizer tests (node:test). Synthetic values only: no Chrome, page, tab or account.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { normalizeSelection } from './selected_text.mjs';

const OBSERVED = { tabId: 7, documentId: 'ABC123-doc', url: 'https://canvas.example.edu/courses/1/pages/syllabus', receivedAtMs: 1729700000000 };
const CANARY = 'CANARY-sel-51f0';
const ok = (text, observed = {}) => normalizeSelection({ text }, { ...OBSERVED, ...observed });

function refused(payload, observed = OBSERVED, label = '') {
  let caught;
  try {
    normalizeSelection(payload, observed);
  } catch (error) {
    caught = error;
  }
  assert.ok(caught instanceof Error, 'not refused: ' + label);
  assert.equal(caught.message, 'selection-refused', label);
  assert.equal(Object.getPrototypeOf(caught), Error.prototype, label);
  assert.ok(!('cause' in caught), label);
  assert.deepEqual(Reflect.ownKeys(caught).filter((k) => k !== 'stack'), ['message'], label);
  assert.ok(!String(caught.stack).includes(CANARY), label);
  return caught;
}

function deepFrozen(value) {
  return Object.isFrozen(value) && Object.values(value).every((child) => child === null || typeof child !== 'object' || deepFrozen(child));
}

test('exact deeply frozen output; query and fragment dropped; text preserved byte for byte', () => {
  const text = '  Office hours: Tue 2–3pm\n\tprof@example.edu  ';
  const result = normalizeSelection({ text }, { ...OBSERVED, url: 'https://Canvas.Example.EDU:8443/courses/1/pages/a%20b?token=' + CANARY + '#frag' });
  assert.deepEqual(result, {
    version: 1, kind: 'browser-selection', text,
    source: { url: 'https://canvas.example.edu:8443/courses/1/pages/a%20b', tab_id: 7, document_id: 'ABC123-doc', received_at_ms: 1729700000000 },
    authority: 'read-only-source', page: 'unverified',
  });
  assert.deepEqual(Object.keys(result), ['version', 'kind', 'text', 'source', 'authority', 'page']);
  assert.deepEqual(Object.keys(result.source), ['url', 'tab_id', 'document_id', 'received_at_ms']);
  assert.ok(deepFrozen(result));
  assert.ok(!JSON.stringify(result).includes(CANARY));
  assert.equal(ok('x', { url: 'https://h.example' }).source.url, 'https://h.example/');
  assert.equal(ok('x', { url: 'https://h.example:443/p' }).source.url, 'https://h.example/p');
  assert.equal(ok('x', { url: 'https://xn--bcher-kva.example/p' }).source.url, 'https://xn--bcher-kva.example/p');
});

test('unicode is preserved, never normalized; lone surrogates and NUL refused', () => {
  for (const text of ['😀 emoji pair', 'é NFD', 'é NFC', 'مرحبا RTL', '​ zero width', 'tab\tand\nnewline sep']) {
    assert.equal(ok(text).text, text);
  }
  for (const text of ['\ud800', 'a\udc00b', 'x\ud83d', '\ude00x', 'a\u0000b']) refused({ text }, OBSERVED, JSON.stringify(text));
  for (const text of ['', ' ', '\n\t ', '　 ', ' ']) refused({ text }, OBSERVED, JSON.stringify(text));
  refused({ text: 'ok' }, { ...OBSERVED, documentId: 'a\ud800' }, 'doc surrogate');
  refused({ text: 'ok' }, { ...OBSERVED, url: 'https://h.example/\ud800' }, 'url surrogate');
});

test('byte bounds: text 8192, documentId 128, url 4096, result 12000', () => {
  assert.equal(ok('é'.repeat(4096)).text.length, 4096);            // 8192 bytes
  refused({ text: 'é'.repeat(4096) + 'x' }, OBSERVED, 'text 8193');
  assert.equal(ok('😀'.repeat(2048)).text.length, 4096);           // 8192 bytes of 4-byte chars
  refused({ text: '😀'.repeat(2048) + 'x' }, OBSERVED, 'emoji 8193');
  assert.equal(ok('x', { documentId: 'd'.repeat(128) }).source.document_id.length, 128);
  refused({ text: 'x' }, { ...OBSERVED, documentId: 'd'.repeat(129) }, 'doc 129');
  refused({ text: 'x' }, { ...OBSERVED, documentId: 'é'.repeat(65) }, 'doc 130 bytes');
  const base = 'https://h.example/';
  assert.equal(ok('x', { url: base + 'p'.repeat(4096 - base.length) }).source.url.length, 4096);
  refused({ text: 'x' }, { ...OBSERVED, url: base + 'p'.repeat(4097 - base.length) }, 'url 4097');
  // JSON escaping can push a valid-size text past the whole-result bound.
  refused({ text: '"'.repeat(6000) }, OBSERVED, 'escaped quotes');
  refused({ text: 'a'.repeat(8192) }, { ...OBSERVED, url: base + 'p'.repeat(3900) }, 'combined');
  assert.ok(JSON.stringify(ok('a'.repeat(8192))).length <= 12000);
});

test('numeric fields are exact integers in range', () => {
  for (const tabId of [0, 2147483647]) assert.equal(ok('x', { tabId }).source.tab_id, tabId);
  for (const tabId of [-1, 2147483648, 1.5, NaN, Infinity, '1', 1n, true, null, -0.5]) refused({ text: 'x' }, { ...OBSERVED, tabId }, String(tabId));
  for (const receivedAtMs of [0, Number.MAX_SAFE_INTEGER]) assert.equal(ok('x', { receivedAtMs }).source.received_at_ms, receivedAtMs);
  for (const receivedAtMs of [-1, Number.MAX_SAFE_INTEGER + 1, 1.5, '0', 0n, {}]) refused({ text: 'x' }, { ...OBSERVED, receivedAtMs }, typeof receivedAtMs + ':' + String(receivedAtMs));
  // -0 is an integer in range; it serializes as 0.
  assert.equal(JSON.stringify(ok('x', { tabId: -0 }).source.tab_id), '0');
});

test('documentId refuses empty, whitespace and controls', () => {
  for (const documentId of ['', ' ', 'a b', 'a\tb', 'a\u0085b', 'a\u007fb', '　', 'a\nb', 1, null, ['x']]) {
    refused({ text: 'x' }, { ...OBSERVED, documentId }, JSON.stringify(documentId));
  }
});

test('url: https only, explicit authority, no userinfo, controls or whitespace', () => {
  const bad = ['http://h.example/', 'file:///etc/passwd', 'chrome://settings', 'chrome-extension://abcdefghijklmnopabcdefghijklmnop/',
    'javascript:alert(1)', 'data:text/html,x', 'ftp://h.example/', 'wss://h.example/', 'https:h.example/', 'https:///h.example/',
    'https://user:pw@h.example/', 'https://@h.example/', 'https://user@h.example/', 'https://h.example\u0000/', 'https://h.example/\t',
    'https://h.example/\u007f', 'https://h.example/\u0085', ' https://h.example/', 'https://h.example/ ', 'https://h ex.example/',
    'https://', 'https://[::1', 'https://h.example/p\n', 'not a url', 1, null];
  for (const url of bad) refused({ text: 'x' }, { ...OBSERVED, url }, JSON.stringify(url));
  assert.equal(ok('x', { url: 'HTTPS://Example.COM/A' }).source.url, 'https://example.com/A');
  assert.equal(ok('x', { url: 'https://evil.example\\@good.example/' }).source.url, 'https://evil.example/@good.example/');
});

test('closed schemas: extra, missing, symbol, non-enumerable and inherited keys refused', () => {
  const symbol = { text: 'x' };
  symbol[Symbol('s')] = 1;
  const hidden = { text: 'x' };
  Object.defineProperty(hidden, 'extra', { value: 1, enumerable: false });
  class Payload { constructor() { this.text = 'x'; } }
  const payloads = [{}, { text: 'x', extra: 1 }, symbol, hidden, new Payload(), Object.create({ text: 'x' }),
    [{ text: 'x' }], null, 'x', new String('x'), { text: new String('x') }, { text: ['x'] }];
  for (const payload of payloads) refused(payload, OBSERVED, 'payload');
  const { url, ...missing } = OBSERVED;
  for (const observed of [missing, { ...OBSERVED, extra: 1 }, null, [OBSERVED], Object.create(OBSERVED)]) refused({ text: 'x' }, observed, 'observed');
  assert.equal(normalizeSelection(Object.assign(Object.create(null), { text: 'x' }), Object.assign(Object.create(null), OBSERVED)).text, 'x');
});

test('accessors are never invoked and proxies cannot change validated values', () => {
  let calls = 0;
  const getterPayload = {};
  Object.defineProperty(getterPayload, 'text', { get() { calls += 1; return 'x'; }, enumerable: true });
  refused(getterPayload, OBSERVED, 'getter');
  const getterObserved = { ...OBSERVED };
  Object.defineProperty(getterObserved, 'url', { get() { calls += 1; return OBSERVED.url; }, enumerable: true });
  refused({ text: 'x' }, getterObserved, 'observed getter');
  assert.equal(calls, 0);
  let gets = 0;
  const proxy = new Proxy({ text: 'safe' }, { get(target, key) { gets += 1; return key === 'text' ? '\u0000forged' : target[key]; } });
  assert.equal(normalizeSelection(proxy, OBSERVED).text, 'safe');
  assert.equal(gets, 0);
});

test('forged authority or provenance fields in either input are refused', () => {
  for (const extra of [{ authority: 'write' }, { page: 'verified' }, { kind: 'browser-selection' }, { source: {} }, { version: 1 }]) {
    refused({ text: 'x', ...extra }, OBSERVED, JSON.stringify(extra));
    refused({ text: 'x' }, { ...OBSERVED, ...extra }, 'observed ' + JSON.stringify(extra));
  }
  const result = ok('x');
  assert.equal(result.authority, 'read-only-source');
  assert.equal(result.page, 'unverified');
  assert.throws(() => { 'use strict'; result.authority = 'write'; }, TypeError);
  assert.throws(() => { result.source.url = 'https://evil.example/'; }, TypeError);
});

test('refusal never discloses input and inputs are not mutated', () => {
  const payload = { text: CANARY + '\u0000' };
  const observed = { ...OBSERVED, url: 'http://' + CANARY + '.example/' };
  const before = JSON.stringify([payload, observed]);
  const error = refused(payload, observed, 'canary');
  assert.ok(!error.message.includes(CANARY));
  assert.equal(JSON.stringify([payload, observed]), before);
  const good = { text: 'x' };
  const result = normalizeSelection(good, OBSERVED);
  good.text = 'changed';
  assert.equal(result.text, 'x');
  assert.ok(!Object.isFrozen(good));
});

test('module source has no ambient browser, I/O, clock, timer, DOM or global access', () => {
  const source = readFileSync(new globalThis.URL('./selected_text.mjs', import.meta.url), 'utf8')
    .split('\n').map((line) => line.replace(/\/\/.*$/, '')).join('\n');
  for (const forbidden of ['chrome', 'fetch', 'setTimeout', 'setInterval', 'Date', 'performance', 'process', 'require', 'import ',
    'globalThis', 'window', 'document.', 'localStorage', 'indexedDB', 'console', 'XMLHttpRequest', 'WebSocket', 'eval', 'Function(']) {
    assert.ok(!source.includes(forbidden), forbidden);
  }
});
