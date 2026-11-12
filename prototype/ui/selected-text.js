/* Pure selected-text decoder. No DOM, fetch, grant, model, or filesystem.

Sixteen chunks of 1024 UTF-8 bytes equal the 16384-byte cap only when every
chunk is full. A code point is never split, so a chunk may close 1–3 bytes
early. A payload under the cap can still need a 17th chunk. That whole payload
is refused with chunk-bound. Nothing is truncated or normalized.

The filename is a caller label, not a path that was opened. Returned chunks
are data. This object does not record consent or authority.
*/
(function (window) {
  "use strict";

  const NAME_CAP = 120;
  const CHUNK_CAP = 1024;
  const TOTAL_CAP = 16384;
  const CHUNK_COUNT = 16;
  const encoder = new TextEncoder();

  function reject(reason) {
    const error = new Error(reason);
    error.reason = reason;
    throw error;
  }

  function loneSurrogate(text) {
    for (let index = 0; index < text.length; index += 1) {
      const code = text.charCodeAt(index);
      if (code >= 0xD800 && code <= 0xDBFF) {
        const next = text.charCodeAt(index + 1);
        if (!(next >= 0xDC00 && next <= 0xDFFF)) return true;
        index += 1;
      } else if (code >= 0xDC00 && code <= 0xDFFF) {
        return true;
      }
    }
    return false;
  }

  function control(text) {
    for (let index = 0; index < text.length; index += 1) {
      const code = text.charCodeAt(index);
      if (code <= 0x1F || (code >= 0x7F && code <= 0x9F)) return true;
    }
    return false;
  }

  function basenameOf(filename, calendar = false, message = false) {
    if (typeof filename !== "string") reject("filename");
    if (loneSurrogate(filename)) reject("encoding");
    if (filename.indexOf("/") !== -1 || filename.indexOf("\\") !== -1 || control(filename)) {
      reject("filename");
    }
    const raw = encoder.encode(filename);
    if (raw.length === 0) reject("filename");
    if (raw.length > NAME_CAP) reject("filename-bound");
    const lowered = filename.toLowerCase();
    const suffix = message ? (lowered.endsWith(".json") ? 5 : 0) : calendar ? (lowered.endsWith(".ics") ? 4 : 0) : lowered.endsWith(".txt") ? 4 : lowered.endsWith(".md") ? 3 : 0;
    if (suffix === 0 || filename.slice(0, -suffix).trim() === "") reject("filename");
    return filename;
  }

  function textOf(bytes) {
    if (!(bytes instanceof Uint8Array)) reject("encoding");
    if (bytes.byteLength > TOTAL_CAP) reject("chunk-bound");
    let text;
    try {
      text = new TextDecoder("utf-8", {fatal: true, ignoreBOM: true}).decode(bytes);
    } catch (_) {
      reject("encoding");
    }
    if (text.indexOf("\u0000") !== -1 || text.trim() === "") reject("chunks");
    return text;
  }

  function pack(text) {
    const chunks = [];
    let current = "";
    let size = 0;
    for (const character of text) {
      const width = encoder.encode(character).length;
      if (size + width > CHUNK_CAP) {
        chunks.push(current);
        if (chunks.length === CHUNK_COUNT) reject("chunk-bound");
        current = character;
        size = width;
      } else {
        current += character;
        size += width;
      }
    }
    if (current !== "") chunks.push(current);
    return chunks;
  }

  function decode(filename, bytes) {
    return {basename: basenameOf(filename), chunks: pack(textOf(bytes))};
  }

  window.ImperiumSelectedText = Object.freeze({decode: decode});
  window.ImperiumSelectedMessage = Object.freeze({decode: (filename, bytes) => ({basename: basenameOf(filename, false, true), chunks: pack(textOf(bytes))})});
  window.ImperiumSelectedCanvas = Object.freeze({decode: (filename, bytes) => ({basename: basenameOf(filename, false, true), chunks: pack(textOf(bytes))})});
  window.ImperiumSelectedCalendar = Object.freeze({decode: (filename, bytes) => ({basename: basenameOf(filename, true), chunks: pack(textOf(bytes))})});
})(window);
