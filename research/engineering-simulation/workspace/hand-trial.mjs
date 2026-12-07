import { observation } from "./grip.mjs";

const steps = [
  "Show one open hand. Then pinch and hold still.",
  "Keep pinching. Turn the glider left, then right.",
  "Add your other hand. Pinch with both, spread, then squeeze.",
  "Release one hand. Move the other, then release it.",
  "Try the gesture that bothers you most.",
];
const cycleSteps = [
  "Show both open hands to the camera.",
  "Pinch and hold with one hand.",
  "Keep pinching and turn the glider left.",
  "Reverse direction and turn the glider right.",
  "Keep your first grip and pinch with your other hand too.",
  "Spread your hands to enlarge the glider.",
  "Bring your hands closer to shrink the glider.",
  "Open just one hand while the other stays pinched.",
];
const round = (n) => (Number.isFinite(n) ? Math.round(n * 10000) / 10000 : -1);
const grip = (value) => (value === "middle" ? 2 : Number(value === "index"));
const $ = (id) => document.getElementById(id);

export function mountTrial(token, hand, stopCamera) {
  const panel = $("trial"),
    start = $("trial-start"),
    finish = $("trial-finish"),
    review = $("trial-review"),
    label = $("trial-prompt");
  panel.hidden = false;
  const cyclic = new URLSearchParams(location.search).get("cycle") === "1";
  const prompts = cyclic ? cycleSteps : steps;
  const stepMs = cyclic ? 5000 : 8000;
  const totalSteps = prompts.length * (cyclic ? 3 : 1);
  const duration = stepMs * totalSteps;
  const progress = $("trial-clock");
  if (cyclic) {
    panel.classList.add("cycle");
    start.textContent = "Start 2-minute trial";
    label.textContent =
      "Eight commands, three rounds. Keep your hands on the gestures. You can flag rough movements after the camera stops.";
  }
  let running = false,
    sending = false,
    origin = 0,
    first = null,
    phase = -1,
    run,
    seq,
    rows = [],
    timer,
    feedbackSent,
    frameCount,
    deadlineTimer;
  const elapsed = () => round(performance.now() - origin);
  async function flush() {
    if (sending || !rows.length) return;
    sending = true;
    const batch = rows.slice(0, 200);
    try {
      const res = await fetch("/gesture-trace", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Trial": token },
        body: JSON.stringify({ run, seq, rows: batch }),
        signal: AbortSignal.timeout(5000),
      });
      if (!res.ok) throw Error(String(res.status));
      rows.splice(0, batch.length);
      seq++;
      if (!running && !rows.length) {
        label.textContent = feedbackSent
          ? "Feedback saved with your trial."
          : frameCount
            ? "Saved locally. Your session is ready for review."
            : "No tracker readings were captured. Check camera access and start another trial.";
        clearInterval(timer);
        start.disabled = false;
        review.hidden = feedbackSent || phase < 0;
      }
    } catch {
      label.textContent =
        "Saving interrupted. Keep this tab open while it retries.";
    } finally {
      sending = false;
    }
  }
  function stop(reason = 0) {
    if (!running) return;
    rows.push([4, elapsed(), reason]);
    clearTimeout(deadlineTimer);
    progress.textContent = "";
    running = false;
    finish.disabled = true;
    label.textContent = "Saving your trial…";
    hand.onTrialFrame = null;
    stopCamera();
    flush();
  }
  const choices = cyclic
    ? [
        "Open hands",
        "Pinch and hold",
        "Turn left",
        "Turn right",
        "Add the second hand",
        "Spread to zoom",
        "Squeeze to shrink",
        "Release one hand",
      ]
    : [
        "Open and hold",
        "Turn and reverse",
        "Two-hand zoom",
        "Handoff and release",
        "Free movement",
      ];
  const checks = choices.map((text) => {
    const choice = document.createElement("label"),
      check = document.createElement("input");
    check.type = "checkbox";
    choice.append(check, document.createTextNode(text));
    $("trial-choices").append(choice);
    return check;
  });
  $("trial-save-feedback").onclick = () => {
    if (running || sending || rows.length || feedbackSent) return;
    const selected = checks.flatMap((check, index) =>
      check.checked && !check.disabled ? [index] : [],
    );
    if (!selected.length) {
      label.textContent = "Choose a movement to flag, or start another trial.";
      return;
    }
    // Negative marker values identify command families rated after stopping;
    // legacy nonnegative values remain live keyboard timestamps.
    rows.push(...selected.map((index) => [3, -1 - index]));
    feedbackSent = true;
    review.hidden = true;
    start.disabled = true;
    label.textContent = "Saving feedback…";
    timer = setInterval(flush, 250);
    flush();
  };
  finish.onclick = () => stop(1);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stop(2);
  });
  start.onclick = () => {
    if (running || rows.length || sending) return;
    run = crypto.randomUUID().replaceAll("-", "");
    seq = 0;
    origin = performance.now();
    first = null;
    phase = -1;
    feedbackSent = false;
    frameCount = 0;
    running = true;
    rows = [[0, 0, cyclic ? -6 : -5]];
    start.disabled = true;
    finish.disabled = false;
    review.hidden = true;
    for (const check of checks) {
      check.checked = false;
      check.disabled = true;
    }
    label.textContent = "Waiting for the camera and the first tracker reading…";
    hand.onTrialFrame = (data, now, observed) => {
      if (!running) return;
      frameCount++;
      const age = now - data.time;
      if (first === null && age >= 0 && age <= 320) {
        first = now;
        advance(now);
        deadlineTimer = setTimeout(() => stop(), duration);
      }
      let mask = 0;
      const values = [];
      for (const [i, side] of ["Left", "Right"].entries()) {
        const idx =
          data.result.handedness?.findIndex(
            (h) => h?.[0]?.categoryName === side,
          ) ?? -1;
        const raw =
          idx >= 0
            ? observation(
                { landmarks: [data.result.landmarks[idx]] },
                data.width,
                data.height,
              )
            : null;
        const track = hand.tracks.get(side);
        if (observed.has(side)) mask |= 1 << i;
        values.push(
          round(data.result.handedness?.[idx]?.[0]?.score),
          round(raw?.aperture),
          round(raw?.middleGap),
          round(raw?.palmX),
          round(raw?.palmY),
          grip(track?.candidate),
          grip(track?.missing ? null : track?.held),
        );
      }
      rows.push([
        1,
        round(now - origin),
        round(age),
        round(data.elapsed),
        data.result.landmarks.length,
        mask,
        $("mode").selectedIndex,
        ...values,
      ]);
    };
    if (!hand.active) hand.start();
    timer = setInterval(() => {
      if (running && !hand.active) stop(3);
      if (running && rows.length > 1200) stop(4);
      if (running && first !== null) advance(performance.now());
      flush();
    }, 250);
    flush();
  };
  function advance(now) {
    const activeMs = now - first,
      next = Math.floor(activeMs / stepMs);
    if (next >= totalSteps) {
      stop();
      return;
    }
    if (next !== phase) {
      phase = next;
      rows.push([0, elapsed(), phase]);
      label.textContent = prompts[phase % prompts.length];
      checks[phase % prompts.length].disabled = false;
    }
    if (cyclic) {
      const left = Math.ceil((duration - activeMs) / 1000);
      progress.textContent = `Round ${1 + Math.floor(next / prompts.length)}/3 · Command ${1 + (next % prompts.length)}/8 · ${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")} left`;
    }
  }
  return (zoom, root, preview, selected) => {
    if (!running) return;
    rows.push([
      2,
      elapsed(),
      round(hand.lastTime - origin),
      Number(Boolean(preview)),
      round(zoom),
      round(root.position.x),
      round(root.position.y),
      ...root.quaternion.toArray().map(round),
      selected,
    ]);
  };
}
