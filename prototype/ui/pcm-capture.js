/* Streaming mono PCM for the existing 22050 Hz WAV adapter.

This is a side-effect script. It publishes globalThis.ImperiumPCM and does
not read a self or window alias. AudioWorkletGlobalScope is not a
WorkerGlobalScope; the worklet uses the same globalThis binding. A Node
vm realm does too. It does not touch a microphone, a document, a timer,
the network, AudioContext, or MediaRecorder.

new Capture(inputRate) takes an integer rate from 8000 through 192000.
append(channels) takes an Array of 1..8 Float32Arrays with equal length
1..4096. Channels are averaged, clamped to [-1, 1], and converted with
integer linear interpolation at the actual input rate. The only retained
input state is the previous sample and the next output index. Output lives
in one Int16Array of MAX_FRAMES. The same samples produce the same frames
whether or not a quantum boundary splits them.

append returns true when the output budget is full and false otherwise.
A full capture does not grow: a later well-formed append returns true and
writes nothing. Sample values in that later append are still rejected when
they are not finite, and the stored frames stay unchanged. A malformed
chunk throws before any write.

finish() writes the tail by holding the last sample, then returns a
canonical 44-byte WAV of mono 16-bit little-endian PCM at 22050 Hz.
The Uint8Array owns its ArrayBuffer: byteOffset is 0 and
buffer.byteLength equals byteLength. It is a copy, not a view of the
capture buffer. The frame count is ceil(consumedInputs * 22050 /
inputRate), capped at MAX_FRAMES. A second finish returns that same
array. discard() zeroes the capture and refuses later append and finish.
A WAV already returned stays intact.

Rounding is half away from zero on the clamped sample times 32767.
This linear step is a prototype resampler, not an anti-aliased reference.
Speech quality is unverified. Reasons are rate, type, chunk, value,
empty, finished, and discarded. The message is that reason only.
*/
(function () {
  "use strict";

  const MAX_FRAMES = 1048554;
  const RATE = 22050;
  const MIN_RATE = 8000;
  const MAX_RATE = 192000;

  function reject(reason) {
    const error = new Error(reason);
    error.reason = reason;
    throw error;
  }

  function divmod(numer, den) {
    let quote = Math.floor(numer / den);
    let product = quote * den;
    if (product > numer) {
      quote -= 1;
      product -= den;
    }
    let remain = numer - product;
    if (remain >= den) {
      quote += 1;
      remain -= den;
    }
    return [quote, remain];
  }

  function outputCount(count, inputRate) {
    if (count <= 0) return 0;
    return divmod(count * RATE + inputRate - 1, inputRate)[0];
  }

  function quantize(sample) {
    const scaled = sample * 32767;
    const rounded = scaled >= 0 ? Math.floor(scaled + 0.5) : Math.ceil(scaled - 0.5);
    if (rounded > 32767) return 32767;
    if (rounded < -32768) return -32768;
    return rounded;
  }

  function blend(left, right, frac) {
    if (frac === 0) return left;
    return left + (right - left) * (frac / RATE);
  }

  class Capture {
    constructor(inputRate) {
      if (typeof inputRate !== "number" || !Number.isInteger(inputRate)
          || inputRate < MIN_RATE || inputRate > MAX_RATE) {
        reject("rate");
      }
      this._rate = inputRate;
      this._pcm = new Int16Array(MAX_FRAMES);
      this._count = 0;
      this._inputs = 0;
      this._prev = 0;
      this._closed = false;
      this._discarded = false;
      this._wav = null;
    }

    get frames() {
      return this._count;
    }

    get full() {
      return this._count === MAX_FRAMES;
    }

    append(channels) {
      if (this._discarded) reject("discarded");
      if (this._closed) reject("finished");
      const width = checked(channels);
      if (this.full) {
        finite(channels, width);
        return true;
      }
      finite(channels, width);
      const channelCount = channels.length;
      for (let index = 0; index < width; index += 1) {
        let sum = 0;
        for (let channel = 0; channel < channelCount; channel += 1) {
          sum += channels[channel][index];
        }
        let sample = sum / channelCount;
        if (sample > 1) sample = 1;
        else if (sample < -1) sample = -1;
        this._consume(sample);
        if (this.full) return true;
      }
      return false;
    }

    finish() {
      if (this._discarded) reject("discarded");
      if (!this._closed) {
        if (this._inputs === 0) reject("empty");
        const limit = Math.min(MAX_FRAMES, outputCount(this._inputs, this._rate));
        const held = quantize(this._prev);
        while (this._count < limit) {
          this._pcm[this._count] = held;
          this._count += 1;
        }
        this._wav = wavBytes(this._pcm, this._count);
        this._closed = true;
      }
      return this._wav;
    }

    discard() {
      this._pcm.fill(0, 0, this._count);
      this._count = 0;
      this._inputs = 0;
      this._prev = 0;
      this._closed = false;
      this._wav = null;
      this._discarded = true;
    }

    _consume(sample) {
      if (this._inputs === 0) {
        this._prev = sample;
        this._inputs = 1;
        return;
      }
      const left = this._prev;
      const leftIndex = this._inputs - 1;
      this._inputs += 1;
      this._prev = sample;
      const limit = Math.min(MAX_FRAMES, outputCount(this._inputs, this._rate));
      while (this._count < limit) {
        const numer = this._count * this._rate;
        const place = divmod(numer, RATE);
        if (place[0] > leftIndex) break;
        this._pcm[this._count] = quantize(blend(left, sample, place[1]));
        this._count += 1;
      }
    }
  }

  function checked(channels) {
    if (channels === null || typeof channels !== "object" || channels.constructor !== Array) {
      reject("type");
    }
    if (channels.length < 1 || channels.length > 8) reject("chunk");
    const first = channels[0];
    if (first === null || typeof first !== "object" || first.constructor !== Float32Array) {
      reject("type");
    }
    const width = first.length;
    if (width < 1 || width > 4096) reject("chunk");
    for (let index = 1; index < channels.length; index += 1) {
      const channel = channels[index];
      if (channel === null || typeof channel !== "object" || channel.constructor !== Float32Array) {
        reject("type");
      }
      if (channel.length !== width) reject("chunk");
    }
    return width;
  }

  function finite(channels, width) {
    for (let channel = 0; channel < channels.length; channel += 1) {
      const samples = channels[channel];
      for (let index = 0; index < width; index += 1) {
        if (!Number.isFinite(samples[index])) reject("value");
      }
    }
  }

  function wavBytes(pcm, count) {
    const dataBytes = count * 2;
    const bytes = new Uint8Array(44 + dataBytes);
    const view = new DataView(bytes.buffer);
    bytes[0] = 0x52;
    bytes[1] = 0x49;
    bytes[2] = 0x46;
    bytes[3] = 0x46;
    view.setUint32(4, 36 + dataBytes, true);
    bytes[8] = 0x57;
    bytes[9] = 0x41;
    bytes[10] = 0x56;
    bytes[11] = 0x45;
    bytes[12] = 0x66;
    bytes[13] = 0x6d;
    bytes[14] = 0x74;
    bytes[15] = 0x20;
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, RATE, true);
    view.setUint32(28, RATE * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    bytes[36] = 0x64;
    bytes[37] = 0x61;
    bytes[38] = 0x74;
    bytes[39] = 0x61;
    view.setUint32(40, dataBytes, true);
    for (let index = 0; index < count; index += 1) {
      view.setInt16(44 + index * 2, pcm[index], true);
    }
    return bytes;
  }

  globalThis.ImperiumPCM = Object.freeze({
    Capture: Capture,
    MAX_FRAMES: MAX_FRAMES,
    RATE: RATE,
  });
}());
