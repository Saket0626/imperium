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
const historyFrames = [];
const playing = new Set();

function controls() {
  byId("start").disabled = Boolean(socket);
  byId("finish").disabled = !utterance || flushing;
  byId("interrupt").disabled = !((busy && !discard) || playing.size);
  byId("end").disabled = !socket;
  byId("mic-device").disabled = Boolean(socket);
}

function stopPlayback() {
  for (const source of playing) source.stop();
  playing.clear();
  nextPlay = 0;
}

function interrupt() {
  stopPlayback();
  if (busy && !discard) {
    discard = true;
    socket.send("interrupt");
  }
  controls();
}

function release() {
  epoch += 1;
  stopPlayback();
  microphone?.getTracks().forEach((track) => track.stop());
  clearTimeout(micWatch);
  micFrames = 0;
  byId("live-meter").value = 0;
  byId("enable-audio").hidden = true;
  capture?.disconnect();
  if (context) context.close().catch(() => {});
  if (socket) {
    socket.onclose = null;
    socket.close();
  }
  microphone = capture = context = socket = deferred = null;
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
  const samples = new Int16Array(pcm);
  let power = 0;
  for (const sample of samples) power += sample * sample;
  const threshold = playing.size ? 1050 : 450;
  const speech = Math.sqrt(power / samples.length) >= threshold;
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
  source.buffer = buffer;
  source.connect(context.destination);
  source.onended = () => {
    playing.delete(source);
    if (socket && !busy && !utterance && !playing.size) status("Listening…");
    controls();
  };
  playing.add(source);
  const at = nextPlay >= context.currentTime ? nextPlay : context.currentTime + .065;
  source.start(at);
  nextPlay = at + buffer.duration;
  status("VANCE is speaking");
  controls();
}

function responseEnded() {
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

async function openMic(current) {
  const device = byId("mic-device").value;
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      channelCount: 1, echoCancellation: true, noiseSuppression: true,
      ...(device ? {deviceId: {exact: device}} : {}),
    },
  });
  if (epoch !== current) {
    stream.getTracks().forEach((track) => track.stop());
    return;
  }
  microphone = stream;
  for (const track of stream.getAudioTracks()) {
    track.addEventListener("ended", () => {
      if (epoch !== current) return;
      release();
      status("Microphone disconnected. Start again.");
    });
  }
  await context.audioWorklet.addModule("/capture.js");
  if (epoch !== current) return;
  const input = context.createMediaStreamSource(stream);
  capture = new AudioWorkletNode(context, "vance-capture");
  const silence = context.createGain();
  silence.gain.value = 0;
  input.connect(capture).connect(silence).connect(context.destination);
  capture.port.onmessage = ({data}) => {
    if (epoch !== current) return;
    if (flushing) {
      if (data.pcm) sendInput(data.pcm);
      else if (data.type === "finished") finish();
    } else if (data.pcm) {
      onPcm(data.pcm);
    }
  };
  status("Listening…");
  micWatch = setTimeout(() => {
    if (epoch === current && micFrames === 0) {
      status("No microphone audio received. Check the microphone or enable audio.");
      byId("enable-audio").hidden = false;
    }
  }, 3000);
}

function start() {
  if (!token) {
    status("Open the private link printed by the voice lab.");
    return;
  }
  const current = ++epoch;
  context = new AudioContext();
  context.resume().catch(() => {
    if (epoch === current) byId("enable-audio").hidden = false;
  });
  socket = new WebSocket(`ws://${location.host}/session`);
  socket.binaryType = "arraybuffer";
  socket.onopen = () => socket.send(token);
  socket.onmessage = ({data}) => {
    if (epoch !== current) return;
    if (typeof data !== "string") {
      play(data);
      return;
    }
    const event = JSON.parse(data);
    if (event.type === "ready") {
      rate = event.rate;
      smartTurn = event.smart_turn === true;
      openMic(current).catch(() => {
        if (epoch !== current) return;
        release();
        status("Microphone unavailable. Allow access and start again.");
      });
    } else if (event.type === "reply-start") {
      reply = document.createElement("p");
      byId("thread").append(reply);
    } else if (event.type === "text" && reply && !discard) {
      reply.textContent += event.delta;
      byId("thread").scrollTop = byId("thread").scrollHeight;
    } else if (event.type === "end-check" && endCheck?.id === event.check) {
      endCheck.complete = event.complete === true;
      endCheck.resolved = true;
    } else if (event.type === "reply-end") {
      responseEnded();
    } else if (event.type === "error" || event.type === "busy") {
      release();
      status(event.type === "busy" ? "A conversation is already open." : "Voice model unavailable. Start again.");
    }
  };
  socket.onclose = () => {
    if (epoch !== current) return;
    release();
    status("Voice session closed. Microphone off.");
  };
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
byId("enable-audio").onclick = async () => {
  if (context) {
    try {
      await context.resume();
      byId("enable-audio").hidden = true;
      status("Listening…");
    } catch {
      status("Audio is still blocked by the browser.");
    }
  }
};
window.addEventListener("pagehide", release);
