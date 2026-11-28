"use strict";

const byId = (id) => document.getElementById(id);
const status = (message) => {
  byId("status").textContent = message;
  document.body.dataset.voice = message.startsWith("Listening") ? "listening" :
    message === "VANCE is speaking" ? "speaking" : "idle";
};
const linkToken = location.hash.slice(1);
let token = linkToken;
try {
  if (linkToken) sessionStorage.setItem("vance-voice-link", linkToken);
  else token = sessionStorage.getItem("vance-voice-link") || "";
  history.replaceState(null, "", location.pathname);
} catch {
  // If browser storage is disabled, retain the original link for refresh.
}

let socket;
let context;
let microphone;
let capture;
let rate;
let epoch = 0;
let reply;
let busy = false;
let discard = false;
let nextPlay = 0;
let utterance = false;
let voiced = 0;
let quiet = 0;
let frames = 0;
let deferred = null;
let smartTurn = false;
let endCheck = null;
let lastCheckAt = 0;
let checkSequence = 0;
let flushing = false;
let micFrames = 0;
let micWatch;
let readyWatch;
let starting = false;
let micOpening = false;
const historyFrames = [];
const playing = new Set();
const playingRanges = new WeakMap();
const timing = window.VanceNativeTiming?.create();

function controls() {
  const active = starting || Boolean(socket || context);
  byId("start").disabled = active;
  byId("finish").disabled = !utterance || flushing;
  byId("interrupt").disabled = !((busy && !discard) || playing.size);
  byId("end").disabled = !active;
  byId("mic-device").disabled = active;
}

function stopPlayback() {
  for (const source of playing) {
    timing?.retired(playingRanges.get(source), performance.now());
    source.onended = null;
    try { source.stop(); } catch {}
    try { source.disconnect(); } catch {}
  }
  playing.clear();
  nextPlay = 0;
}

function interrupt() {
  if ((busy && !discard) || playing.size) timing?.interrupted(performance.now());
  stopPlayback();
  if (busy && !discard && socket?.readyState === WebSocket.OPEN) {
    discard = true;
    timing?.cancelSent(performance.now());
    socket.send("interrupt");
  }
  controls();
}

function release() {
  epoch += 1;
  starting = micOpening = false;
  const oldMic = microphone, oldCapture = capture, oldContext = context, oldSocket = socket;
  microphone = capture = context = socket = deferred = null;
  stopPlayback();
  timing?.clear();
  oldMic?.getTracks().forEach((track) => { try { track.stop(); } catch {} });
  clearTimeout(micWatch);
  clearTimeout(readyWatch);
  micFrames = 0;
  byId("live-meter").value = 0;
  try { oldCapture?.disconnect(); } catch {}
  if (oldContext) { try { oldContext.close().catch(() => {}); } catch {} }
  if (oldSocket) {
    oldSocket.onopen = oldSocket.onmessage = oldSocket.onerror = oldSocket.onclose = null;
    try { oldSocket.close(); } catch {}
  }
  busy = discard = utterance = false;
  smartTurn = flushing = false;
  voiced = quiet = frames = lastCheckAt = 0;
  endCheck = null;
  historyFrames.length = 0;
  reply = null;
  byId("thread").replaceChildren();
  controls();
}

function submit() {
  busy = true;
  discard = false;
  timing?.submitted(performance.now());
  socket.send("finish");
  status("VANCE is responding…");
}

function finish() {
  if (!utterance) return;
  utterance = false;
  flushing = false;
  historyFrames.length = 0;
  voiced = quiet = frames = lastCheckAt = 0;
  endCheck = null;
  if (deferred) deferred.finished = true;
  else submit();
  controls();
}

function finishManually() {
  if (!capture || !utterance || flushing) return;
  flushing = true;
  endCheck = null;
  capture.port.postMessage({type: "finish", capture: null});
  controls();
}

function sendInput(pcm) {
  if (deferred) deferred.frames.push(pcm);
  else socket.send(pcm);
  frames += 1;
}

function onPcm(pcm) {
  if (!socket || socket.readyState !== WebSocket.OPEN || deferred?.finished) return;
  if (!(pcm instanceof ArrayBuffer) || !pcm.byteLength || pcm.byteLength % 2 || pcm.byteLength > 3200) return;
  const samples = new Int16Array(pcm);
  let power = 0;
  for (const sample of samples) power += sample * sample;
  const threshold = playing.size ? 1050 : 450;
  const speech = Math.sqrt(power / samples.length) >= threshold;
  if (micFrames === 0) {
    clearTimeout(micWatch);
    status("Listening…");
  }
  micFrames += 1;
  byId("live-meter").value = Math.min(1, Math.sqrt(power / samples.length) / 3500);

  if (!utterance) {
    historyFrames.push(pcm);
    if (historyFrames.length > 4) historyFrames.shift();
    voiced = speech ? voiced + 1 : 0;
    if (voiced < (playing.size ? 3 : 2)) return;
    if (busy) deferred = {frames: [], finished: false};
    interrupt();
    utterance = true;
    for (const previous of historyFrames) sendInput(previous);
    historyFrames.length = 0;
    status("Listening to you");
    controls();
    return;
  }

  sendInput(pcm);
  if (speech) {
    quiet = lastCheckAt = 0;
    endCheck = null;
  } else {
    quiet += 1;
  }
  const quicker = byId("pace").value === "quick";
  if (frames >= 200 || quiet >= (quicker ? 8 : 14) || (!quicker && endCheck?.complete)) {
    finish();
    return;
  }
  const checkWait = endCheck && !endCheck.resolved ? 7 : 3;
  if (smartTurn && !quicker && !deferred && quiet >= 4 && quiet - lastCheckAt >= checkWait) {
    const id = String(++checkSequence);
    endCheck = {id, complete: false, resolved: false};
    lastCheckAt = quiet;
    socket.send(`end-check:${id}`);
  }
}

function play(pcm) {
  const range = timing?.arrival(pcm.byteLength / 2, performance.now(), discard || !context);
  if (discard || !context) return;
  const samples = new Int16Array(pcm);
  const buffer = context.createBuffer(1, samples.length, rate);
  const output = buffer.getChannelData(0);
  for (let i = 0; i < samples.length; i += 1) output[i] = samples[i] / 32768;
  if (nextPlay - context.currentTime > 4) {
    release();
    status("Playback fell behind. Start a new conversation to continue.");
    return;
  }
  const source = context.createBufferSource();
  const current = epoch, ownedContext = context;
  source.buffer = buffer;
  source.connect(context.destination);
  source.onended = () => {
    if (current !== epoch || ownedContext !== context || !playing.has(source)) return;
    playing.delete(source);
    timing?.drained(range, performance.now());
    try { source.disconnect(); } catch {}
    if (socket && !busy && !utterance && !playing.size) status("Listening…");
    controls();
  };
  playing.add(source);
  playingRanges.set(source, range);
  const at = nextPlay >= context.currentTime ? nextPlay : context.currentTime + .065;
  const scheduleCall = timing ? performance.now() : 0;
  const plannedAt = timing ? scheduleCall + Math.max(0, (at - context.currentTime) * 1000) : 0;
  source.start(at);
  timing?.scheduled(range, scheduleCall, plannedAt);
  nextPlay = at + buffer.duration;
  status("VANCE is speaking");
  controls();
}

function responseEnded(responseStatus) {
  timing?.done(responseStatus, performance.now());
  busy = discard = false;
  if (!deferred && !playing.size && socket) status("Listening…");
  if (deferred) {
    const queued = deferred;
    deferred = null;
    for (const pcm of queued.frames) socket.send(pcm);
    if (queued.finished) submit();
  }
  controls();
}

function currentContext(current, ownedContext) {
  return current === epoch && context === ownedContext;
}

function currentSocket(current, ownedContext, ownedSocket) {
  return currentContext(current, ownedContext) && socket === ownedSocket;
}

function microphoneError(error) {
  if (error?.message === "mic-api-unavailable") return "This browser cannot access a microphone here. Start in a local browser with microphone access.";
  if (error?.message === "mic-audio-not-running") return "Browser audio stopped. Start a new conversation to continue.";
  if (error?.message === "mic-track-unavailable" || ["NotFoundError", "DevicesNotFoundError", "OverconstrainedError"].includes(error?.name)) {
    return "No selected microphone was found. Choose another input and start again.";
  }
  if (["NotAllowedError", "PermissionDeniedError", "SecurityError"].includes(error?.name)) return "Microphone access was denied or blocked. Allow it in browser settings and start again.";
  if (["NotReadableError", "TrackStartError", "AbortError"].includes(error?.name)) return "The microphone could not start. Check the input or whether another app is using it, then start again.";
  return "Microphone unavailable. Check the device and start again.";
}

async function activate(ownedContext) {
  if (ownedContext.state === "running") return true;
  if (ownedContext.state === "closed") return false;
  let deadline;
  try {
    return await Promise.race([
      Promise.resolve(ownedContext.resume()).then(() => ownedContext.state === "running", () => false),
      new Promise(resolve => { deadline = setTimeout(() => resolve(false), 2500); }),
    ]);
  } catch {
    return false;
  } finally {
    clearTimeout(deadline);
  }
}

async function openMic(current, ownedContext, ownedSocket) {
  if (!currentSocket(current, ownedContext, ownedSocket) || micOpening || microphone) return;
  micOpening = true;
  status("Waiting for microphone access…");
  const device = byId("mic-device").value;
  if (!navigator.mediaDevices?.getUserMedia) throw new Error("mic-api-unavailable");
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      channelCount: 1, echoCancellation: true, noiseSuppression: true,
      ...(device ? {deviceId: {exact: device}} : {}),
    },
  });
  if (!currentSocket(current, ownedContext, ownedSocket)) {
    stream.getTracks().forEach((track) => track.stop());
    return;
  }
  microphone = stream;
  const tracks = stream.getAudioTracks();
  if (!tracks.length || tracks.some(track => track.readyState === "ended")) throw new Error("mic-track-unavailable");
  for (const track of tracks) {
    track.addEventListener("ended", () => {
      if (!currentSocket(current, ownedContext, ownedSocket) || microphone !== stream) return;
      release();
      status("Microphone disconnected. Start again.");
    }, {once: true});
  }
  status("Starting microphone capture…");
  micWatch = setTimeout(() => {
    if (currentSocket(current, ownedContext, ownedSocket) && micOpening) {
      release();
      status("Microphone capture did not start. Check the selected input and start again.");
    }
  }, 5000);
  await ownedContext.audioWorklet.addModule("/capture.js");
  if (!currentSocket(current, ownedContext, ownedSocket)) return;
  clearTimeout(micWatch);
  if (ownedContext.state !== "running") throw new Error("mic-audio-not-running");
  const input = ownedContext.createMediaStreamSource(stream);
  capture = new AudioWorkletNode(ownedContext, "vance-capture");
  const silence = ownedContext.createGain();
  silence.gain.value = 0;
  input.connect(capture).connect(silence).connect(ownedContext.destination);
  capture.port.onmessage = ({data}) => {
    if (!currentSocket(current, ownedContext, ownedSocket) || microphone !== stream) return;
    if (flushing) {
      if (data.pcm) sendInput(data.pcm);
      else if (data.type === "finished") finish();
    } else if (data.pcm) {
      onPcm(data.pcm);
    }
  };
  micOpening = false;
  starting = false;
  status("Checking microphone audio…");
  controls();
  micWatch = setTimeout(() => {
    if (currentSocket(current, ownedContext, ownedSocket) && micFrames === 0) {
      release();
      status("No microphone audio received. Check the selected input and start again.");
    }
  }, 3000);
}

async function start() {
  if (starting || socket || context) return;
  if (!token) {
    status("Open the private link printed by the voice lab.");
    return;
  }
  const current = ++epoch;
  starting = true;
  status("Starting local audio…");
  controls();
  let ownedContext, ownedSocket;
  try {
    ownedContext = context = new AudioContext();
    const running = await activate(ownedContext);
    if (!currentContext(current, ownedContext)) return;
    if (!running || ownedContext.state !== "running") {
      release();
      status("Browser audio could not start. Check sound settings and start again.");
      return;
    }
    ownedContext.addEventListener("statechange", () => {
      if (currentContext(current, ownedContext) && ownedContext.state !== "running") {
        release();
        status("Browser audio stopped. Start a new conversation to continue.");
      }
    });
    ownedSocket = socket = new WebSocket(`ws://${location.host}/session`);
  } catch {
    if (current === epoch) {
      release();
      status("Local audio or voice connection unavailable. Start again.");
    }
    return;
  }
  ownedSocket.binaryType = "arraybuffer";
  let ready = false;
  ownedSocket.onopen = () => {
    if (currentSocket(current, ownedContext, ownedSocket)) ownedSocket.send(token);
  };
  ownedSocket.onmessage = ({data}) => {
    if (!currentSocket(current, ownedContext, ownedSocket)) return;
    if (typeof data !== "string") {
      if (ready && microphone && micFrames) play(data);
      return;
    }
    const event = JSON.parse(data);
    if (event.type === "ready") {
      if (ready) return;
      ready = true;
      clearTimeout(readyWatch);
      rate = event.rate;
      smartTurn = event.smart_turn === true;
      openMic(current, ownedContext, ownedSocket).catch(error => {
        if (!currentSocket(current, ownedContext, ownedSocket)) return;
        release();
        status(microphoneError(error));
      });
    } else if (event.type === "error" || event.type === "busy") {
      release();
      status(event.type === "busy" ? "A conversation is already open." : "Voice model unavailable. Start again.");
    } else if (!ready || micFrames === 0) {
      return;
    } else if (event.type === "reply-start") {
      timing?.begin(rate, performance.now());
      reply = document.createElement("p");
      byId("thread").append(reply);
    } else if (event.type === "text" && reply && !discard) {
      reply.textContent += event.delta;
      byId("thread").scrollTop = byId("thread").scrollHeight;
    } else if (event.type === "end-check" && endCheck?.id === event.check) {
      endCheck.complete = event.complete === true;
      endCheck.resolved = true;
    } else if (event.type === "reply-end") {
      responseEnded(event.status);
    }
  };
  ownedSocket.onerror = () => {
    if (!currentSocket(current, ownedContext, ownedSocket)) return;
    release();
    status("Local voice connection failed. Start again.");
  };
  ownedSocket.onclose = () => {
    if (!currentSocket(current, ownedContext, ownedSocket)) return;
    release();
    status("Voice session closed. Microphone off.");
  };
  readyWatch = setTimeout(() => {
    if (currentSocket(current, ownedContext, ownedSocket) && !ready) {
      release();
      status("Local voice model did not become ready. Start again.");
    }
  // Relay slot (1.5s), model WebSocket open (10s), and two bounded realtime
  // setup events (12s each) can precede ready. Do not cut off a valid setup.
  }, 38000);
  status("Connecting to the local voice model…");
  controls();
}

byId("start").onclick = start;
byId("finish").onclick = finishManually;
byId("interrupt").onclick = interrupt;
byId("pace").onchange = () => {
  endCheck = null;
  lastCheckAt = 0;
  try { localStorage.setItem("vance-voice-setup", byId("pace").value); } catch {}
};
byId("end").onclick = () => {
  release();
  status("Microphone off");
};
window.addEventListener("pagehide", release);
