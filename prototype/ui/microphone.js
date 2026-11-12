/* Explicit browser microphone lifecycle. No capture on load or constructor.
   Permission is requested only by start(). This is cooperating page control,
   not OS containment. Captured bytes stay volatile until a separate ASR action. */
(function (window) {
  "use strict";
  class Controller {
    constructor(options = {}) {
      this.options = options;
      this.generation = 0;
      this.job = null;
    }
    get active() { return this.job !== null; }
    _emit(state) { if (this.options.onState) this.options.onState(state); }
    _current(job) { return this.job === job && job.generation === this.generation; }
    _tracks(stream) {
      if (stream) for (const track of stream.getTracks()) { try { track.stop(); } catch (_) {} }
    }
    _release(job) {
      if (job.released) return;
      job.released = true;
      if (job.timer !== null) this._clearTimer(job.timer);
      this._tracks(job.stream);
      if (job.node) {
        job.node.port.onmessage = null;
        job.node.onprocessorerror = null;
        try { job.node.port.postMessage({type:"discard"}); } catch (_) {}
        try { if (job.node.port.close) job.node.port.close(); } catch (_) {}
        try { job.node.disconnect(); } catch (_) {}
      }
      if (job.source) { try { job.source.disconnect(); } catch (_) {} }
      if (job.context) { try { Promise.resolve(job.context.close()).catch(() => {}); } catch (_) {} }
    }
    _timer(fn, ms) { return (this.options.setTimer || window.setTimeout.bind(window))(fn, ms); }
    _clearTimer(id) { (this.options.clearTimer || window.clearTimeout.bind(window))(id); }
    cancel(state = "discarded") {
      this.generation++;
      const job = this.job;
      this.job = null;
      if (job) this._release(job);
      if (job) this._emit(state);
    }
    _fail(job, reason) { if (this._current(job)) this.cancel(reason); }
    async start() {
      if (this.active) return;
      const job = {generation:++this.generation,stream:null,context:null,node:null,source:null,timer:null,released:false,stopping:false};
      this.job = job;
      this._emit("permission");
      job.timer = this._timer(() => this._fail(job,"permission-timeout"), 30000);
      try {
        const getMedia = this.options.getUserMedia || (constraints => window.navigator.mediaDevices.getUserMedia(constraints));
        const stream = await getMedia({audio:{echoCancellation:{ideal:false},noiseSuppression:{ideal:false},autoGainControl:{ideal:false}},video:false});
        if (!this._current(job)) { this._tracks(stream); return; }
        job.stream = stream;
        this._emit("starting");
        this._clearTimer(job.timer);
        job.timer = this._timer(() => this._fail(job,"capture-timeout"), 10000); // Also bounds addModule/resume while the stream is open.
        const makeContext = this.options.createContext || (() => new window.AudioContext({sampleRate:22050}));
        job.context = makeContext();
        const rate = job.context.sampleRate;
        if (!Number.isInteger(rate) || rate < 8000 || rate > 192000) throw new Error("rate");
        await job.context.audioWorklet.addModule("/capture-worklet.js");
        if (!this._current(job)) return;
        const makeNode = this.options.createNode || (context => new window.AudioWorkletNode(context,"imperium-capture"));
        job.node = makeNode(job.context);
        job.node.port.onmessage = event => this._message(job,event.data);
        job.node.onprocessorerror = () => this._fail(job,"capture-unavailable");
        job.source = job.context.createMediaStreamSource(stream);
        job.source.connect(job.node);
        job.node.connect(job.context.destination); // Processor output is zero; microphone is never monitored.
        await job.context.resume();
        if (!this._current(job) || job.stopping) return;
        if (job.context.state !== "running") throw new Error("suspended");
        this._clearTimer(job.timer);
        this._emit("recording");
        job.timer = this._timer(() => this.stop(), 48000); // Secondary watchdog; producer's frame cap is authoritative.
      } catch (error) {
        this._fail(job,error && error.name === "NotAllowedError" ? "permission-denied" : "capture-unavailable");
      }
    }
    stop() {
      const job = this.job;
      if (!job) return;
      if (!job.node) { this.cancel("discarded"); return; }
      if (job.stopping) return;
      job.stopping = true;
      this._tracks(job.stream); // Release physical capture before waiting for the final worklet message.
      if (job.timer !== null) this._clearTimer(job.timer);
      this._emit("stopping");
      job.timer = this._timer(() => this._fail(job,"capture-timeout"), 1000);
      try { job.node.port.postMessage({type:"stop"}); }
      catch (_) { this._fail(job,"capture-unavailable"); }
    }
    _message(job, value) {
      if (!this._current(job)) return;
      if (!value || value.type !== "wav" || !(value.bytes instanceof ArrayBuffer) || value.bytes.byteLength < 46 || value.bytes.byteLength > 2097152) {
        this._fail(job,"capture-unavailable"); return;
      }
      const bytes = value.bytes;
      this.job = null;
      this.generation++;
      this._release(job);
      this._emit("ready");
      if (this.options.onReady) this.options.onReady(bytes);
    }
  }
  window.ImperiumMicrophone = Object.freeze({Controller});
})(window);
