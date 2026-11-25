"use strict";

const setupElement = (id) => document.getElementById(id);
const steps = Array.from(document.querySelectorAll(".step"));
const segments = Array.from(document.querySelectorAll(".segment"));
let stepIndex = 0;
let checkStream;
let checkContext;
let checkFrame;
let checkEpoch = 0;

function stopCheck() {
  checkEpoch++;
  cancelAnimationFrame(checkFrame);
  checkStream?.getTracks().forEach((track) => track.stop());
  checkContext?.close().catch(() => {});
  checkStream = checkContext = null;
  setupElement("check-meter").value = 0;
  document.body.style.removeProperty("--input-strength");
  document.body.removeAttribute("data-checking");
  setupElement("mic-check").textContent = "Test microphone";
}

async function listMicrophones() {
  if (!navigator.mediaDevices) return;
  const devices = (await navigator.mediaDevices.enumerateDevices()).filter((item) => item.kind === "audioinput");
  let selected = setupElement("mic-device").value || setupElement("mic-device-check").value;
  try { selected ||= sessionStorage.getItem("vance-voice-input") || ""; } catch {}
  for (const id of ["mic-device-check", "mic-device"]) {
    const select = setupElement(id);
    select.replaceChildren(new Option("System default", ""));
    for (const [index, device] of devices.entries()) {
      if (device.deviceId && device.deviceId !== "default") {
        select.add(new Option(device.label || `Microphone ${index + 1}`, device.deviceId));
      }
    }
    if (Array.from(select.options).some((option) => option.value === selected)) select.value = selected;
  }
}

function rememberMicrophone(value) {
  try { sessionStorage.setItem("vance-voice-input", value); } catch {}
}

const studioStages = [
  ["welcome", "01 / INTRODUCTION", "Good to hear you.", "A little more human. A little less interface."],
  ["audio", "02 / SOUND CHECK", "Find your signal.", "Your microphone stays off until you choose to test it."],
  ["rhythm", "03 / YOUR RHYTHM", "Room to breathe.", "The rhythm of a conversation should be yours to choose."],
  ["room", "VOICE / CONNECT", "Here when you are.", "Start a conversation or take a moment. It's up to you."],
];

function updateStudio(index) {
  const [stage, kicker, title, description] = studioStages[index];
  document.body.dataset.stage = stage;
  setupElement("studio-kicker").textContent = kicker;
  setupElement("studio-title").textContent = title;
  setupElement("studio-description").textContent = description;
  setupElement("art-label").textContent = ["SIGNAL STUDY / 01", "YOUR INPUT LEVEL", "RHYTHM STUDY / 03", "VOICE SESSION"][index];
}

function showStep(index) {
  stopCheck();
  stepIndex = index;
  steps.forEach((step, i) => { step.hidden = i !== index; });
  segments.forEach((segment, i) => {
    segment.classList.toggle("current", i === index);
    segment.classList.toggle("done", i < index);
    if (i === index) segment.setAttribute("aria-current", "step");
    else segment.removeAttribute("aria-current");
  });
  setupElement("step-label").textContent = steps[index].dataset.step;
  setupElement("step-count").textContent = `0${index + 1} / 03`;
  updateStudio(index);
  setupElement("setup-back").hidden = index === 0;
  setupElement("setup-next").textContent = index === steps.length - 1 ? "Finish setup →" : index === 0 ? "Get started →" : "Continue →";
  steps[index].querySelector("h1").focus({preventScroll:true});
}

function enterRoom() {
  stopCheck();
  const choice = document.querySelector('input[name="setup-pace"]:checked');
  setupElement("pace").value = choice.value;
  setupElement("mic-device").value = setupElement("mic-device-check").value;
  setupElement("onboarding").hidden = true;
  setupElement("room").hidden = false;
  updateStudio(3);
  try { localStorage.setItem("vance-voice-setup", choice.value); } catch {}
  setupElement("start").focus();
}

async function testMic() {
  if (checkStream) { stopCheck(); return; }
  const generation = ++checkEpoch;
  const selected = setupElement("mic-device-check").value;
  const feedback = setupElement("mic-check-status");
  const button = setupElement("mic-check");
  button.disabled = true;
  try {
    if (!navigator.mediaDevices) throw new Error("microphone-unavailable");
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: selected ? {deviceId: {exact: selected}} : true,
    });
    if (generation !== checkEpoch) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }
    checkStream = stream;
    checkContext = new AudioContext();
    await checkContext.resume();
    if (generation !== checkEpoch) return;
    const analyser = checkContext.createAnalyser();
    analyser.fftSize = 1024;
    checkContext.createMediaStreamSource(stream).connect(analyser);
    const data = new Float32Array(analyser.fftSize);
    let heard = false;
    function observe() {
      if (generation !== checkEpoch) return;
      analyser.getFloatTimeDomainData(data);
      const rms = Math.sqrt(data.reduce((sum, value) => sum + value * value, 0) / data.length);
      const level = Math.min(1, rms * 10);
      setupElement("check-meter").value = level;
      document.body.style.setProperty("--input-strength", level.toFixed(3));
      if (!heard && rms > .012) {
        heard = true;
        feedback.textContent = "Microphone input detected.";
      }
      checkFrame = requestAnimationFrame(observe);
    }
    await listMicrophones();
    if (generation !== checkEpoch) return;
    feedback.textContent = "Say a few words to check the input.";
    button.textContent = "Stop check";
    document.body.dataset.checking = "true";
    observe();
  } catch {
    if (generation === checkEpoch) {
      stopCheck();
      feedback.textContent = "Microphone unavailable. Check your browser microphone permission or select another device.";
    }
  } finally {
    button.disabled = false;
  }
}

setupElement("mic-check").onclick = testMic;
setupElement("mic-device-check").onchange = () => {
  rememberMicrophone(setupElement("mic-device-check").value);
  stopCheck();
  setupElement("mic-check-status").textContent = "Test your selected microphone.";
};
setupElement("mic-device").onchange = () => rememberMicrophone(setupElement("mic-device").value);
setupElement("speaker-check").onclick = async () => {
  const button = setupElement("speaker-check");
  button.disabled = true;
  const audio = new AudioContext();
  try {
    await audio.resume();
    const tone = audio.createOscillator();
    const gain = audio.createGain();
    const now = audio.currentTime;
    tone.type = "sine";
    tone.frequency.setValueAtTime(440, now);
    tone.frequency.setValueAtTime(660, now + .16);
    gain.gain.setValueAtTime(.0001, now);
    gain.gain.exponentialRampToValueAtTime(.09, now + .04);
    gain.gain.exponentialRampToValueAtTime(.0001, now + .38);
    tone.connect(gain).connect(audio.destination);
    await new Promise((resolve) => {
      tone.onended = resolve;
      tone.start(now);
      tone.stop(now + .4);
    });
    setupElement("speaker-check-status").textContent = "Test sound played. Adjust your device output if you couldn't hear it.";
  } catch {
    setupElement("speaker-check-status").textContent = "Audio unavailable. Try your browser's sound settings.";
  } finally {
    await audio.close().catch(() => {});
    button.disabled = false;
  }
};
for (const input of document.querySelectorAll('input[name="setup-pace"]')) {
  input.addEventListener("change", () => { document.body.dataset.rhythm = input.value; });
}
setupElement("setup-back").onclick = () => showStep(stepIndex - 1);
setupElement("setup-next").onclick = () => stepIndex === steps.length - 1 ? enterRoom() : showStep(stepIndex + 1);
setupElement("setup-skip").onclick = enterRoom;
setupElement("setup-again").onclick = () => {
  if (!setupElement("end").disabled) setupElement("end").click();
  document.querySelector(`input[name="setup-pace"][value="${setupElement("pace").value}"]`).checked = true;
  setupElement("mic-device-check").value = setupElement("mic-device").value;
  document.body.dataset.rhythm = setupElement("pace").value;
  setupElement("room").hidden = true;
  setupElement("onboarding").hidden = false;
  showStep(0);
};
window.addEventListener("pagehide", stopCheck);
listMicrophones().catch(() => {});
try {
  const preference = localStorage.getItem("vance-voice-setup");
  if (preference === "patient" || preference === "quick") {
    document.querySelector(`input[name="setup-pace"][value="${preference}"]`).checked = true;
    document.body.dataset.rhythm = preference;
    enterRoom();
  }
} catch {}
