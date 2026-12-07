import { observation } from "./grip.mjs";

const steps = [
  "Show one open hand. Then pinch and hold still.",
  "Keep pinching. Turn the glider left, then right.",
  "Add your other hand. Pinch with both, spread, then squeeze.",
  "Release one hand. Move the other, then release it.",
  "Try the gesture that bothers you most. Press M when it feels wrong.",
];
const round = (n) => (Number.isFinite(n) ? Math.round(n * 10000) / 10000 : -1);
const grip = (value) => (value === "middle" ? 2 : Number(value === "index"));
const $ = (id) => document.getElementById(id);

export function mountTrial(token, hand, stopCamera) {
  const panel = $("trial"),
    start = $("trial-start"),
    finish = $("trial-finish"),
    mark = $("trial-mark"),
    label = $("trial-prompt");
  panel.hidden = false;
  let running = false,
    sending = false,
    origin = 0,
    first = null,
    phase = -1,
    run,
    seq,
    rows = [],
    timer,
    marks,
    frameCount;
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
        label.textContent = frameCount
          ? "Saved locally. Your session is ready for review."
          : "No tracker readings were captured. Check camera access and start another trial.";
        clearInterval(timer);
        start.disabled = false;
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
    running = false;
    mark.disabled = finish.disabled = true;
    label.textContent = "Saving your trial…";
    hand.onTrialFrame = null;
    stopCamera();
    flush();
  }
  function flag() {
    if (!running) return;
    rows.push([3, elapsed()]);
    mark.textContent = "Marked (" + ++marks + ")";
  }
  document.addEventListener("keydown", (event) => {
    if (
      running &&
      event.code === "KeyM" &&
      !event.repeat &&
      !event.ctrlKey &&
      !event.metaKey &&
      !event.altKey
    )
      flag();
  });
  mark.onclick = flag;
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
    marks = 0;
    frameCount = 0;
    running = true;
    rows = [[0, 0, hand.fastNavigation ? -2 : -1]];
    start.disabled = true;
    finish.disabled = mark.disabled = false;
    mark.textContent = "Mark problem (M)";
    label.textContent = "Waiting for the camera and the first tracker reading…";
    hand.onTrialFrame = (data, now, observed) => {
      if (!running) return;
      frameCount++;
      const age = now - data.time;
      if (first === null && age >= 0 && age <= 320) first = now;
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
      if (running && first !== null) {
        const seconds = (performance.now() - first) / 1000;
        const next = Math.floor(seconds / 8);
        if (next >= steps.length) stop();
        else if (next !== phase) {
          phase = next;
          rows.push([0, elapsed(), phase]);
          label.textContent = steps[phase];
        }
      }
      flush();
    }, 250);
    flush();
  };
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
