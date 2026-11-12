/* Same-origin worklet. One bounded PCM allocation; one final message, never a
   stream of queued sample buffers. No microphone, fetch, storage or ASR here. */
import "/pcm-capture.js";
class ImperiumCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.capture = new globalThis.ImperiumPCM.Capture(sampleRate);
    this.done = false;
    this.port.onmessage = event => {
      if (!event.data) return;
      if (event.data.type === "stop") this.finish();
      if (event.data.type === "discard") {
        this.done = true;
        this.capture.discard();
      }
    };
  }
  finish() {
    if (this.done) return;
    this.done = true;
    try {
      const result = this.capture.finish();
      const bytes = result.byteOffset === 0 && result.byteLength === result.buffer.byteLength ? result.buffer : result.buffer.slice(result.byteOffset,result.byteOffset + result.byteLength);
      this.capture.discard();
      this.port.postMessage({type:"wav",bytes},[bytes]);
    } catch (_) {
      this.capture.discard();
      this.port.postMessage({type:"error"});
    }
  }
  process(inputs, outputs) {
    for (const output of outputs) for (const channel of output) channel.fill(0);
    if (this.done) return false;
    try {
      const channels = inputs[0];
      if (channels && channels.length && channels[0].length) {
        this.capture.append(channels);
        if (this.capture.full) this.finish();
      }
    } catch (_) {
      this.done = true;
      this.capture.discard();
      this.port.postMessage({type:"error"});
    }
    return !this.done;
  }
}
registerProcessor("imperium-capture",ImperiumCaptureProcessor);
