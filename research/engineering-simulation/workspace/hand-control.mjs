import { observation } from "./grip.mjs";
import { InspectionGesture, inspectionPose } from "./inspection-gesture.mjs";
import { motionSampler, palmMotion } from "./palm-motion.mjs";

// Screen-only interaction; source cadence and prediction age are different clocks.
const MAX_SCREEN_FRAME_AGE_MS = 320;
const MAX_SCREEN_SAMPLE_GAP_MS = 350;

// Positions are fractions of the camera frame. Let small movements accumulate
// relative to the displayed point, so a slow deliberate drag still gets through.
function trackPoint(previous, x, y, time) {
  if (!previous) return { x, y, time };
  const dx = x - previous.x,
    dy = y - previous.y;
  const distance = Math.hypot(dx, dy);
  const radius = 0.003;
  if (distance <= radius) return { ...previous, time };
  const travel = Math.min(1, (distance - radius) / 0.035);
  const cutoffHz = 4 + 16 * travel;
  const elapsed = (time - previous.time) / 1000;
  const gain =
    -Math.expm1(-2 * Math.PI * cutoffHz * elapsed) *
    (1 - (radius / distance) * (1 - travel));
  return { x: previous.x + gain * dx, y: previous.y + gain * dy, time };
}

// Each finger must open before it can engage. Firm contact qualifies sooner
// than a loose pinch. A wider release threshold keeps a held grip stable.
class ScreenHand {
  constructor() {
    this.armed = { index: false, middle: false };
    this.held = null;
    this.candidate = null;
    this.indexPeak = 0;
    this.openingSince = null;
  }
  update(frame, time, navigation) {
    const previous = this.palm;
    this.palm = trackPoint(previous, frame.palmX, frame.palmY, time);
    const gaps = { index: frame.aperture, middle: frame.middleGap };
    // A tightly held index pinch can release well before a fully open hand.
    // Require two adjacent readings for the smaller opening so a noisy tip
    // cannot drop a part. Loose grips retain a wider release boundary.
    const indexHeld = this.held === "index";
    if (indexHeld)
      this.contactGap += 0.35 * Math.min(0, gaps.index - this.contactGap);
    const opening =
      indexHeld &&
      frame.confidence >= 0.8 &&
      gaps.index >= Math.max(0.28, this.contactGap + 0.14);
    if (!opening || !previous || time - previous.time > 150)
      this.openingSince = null;
    if (opening) this.openingSince ??= time;
    const partialRelease = opening && time - this.openingSince >= 24;
    if (this.held && (gaps[this.held] >= 0.52 || partialRelease)) {
      this.lastReleased = this.held;
      this.held = null;
      this.candidate = null;
      this.armed = { index: false, middle: false };
      this.indexPeak = 0;
      this.openingSince = null;
      if (partialRelease) this.armed.index = true;
    }
    for (const finger of ["index", "middle"]) {
      const readyGap = finger === "index" ? 0.46 : 0.52;
      if (Number.isFinite(gaps[finger]) && gaps[finger] >= readyGap)
        this.armed[finger] = true;
    }
    if (!this.held) {
      // The extended index distinguishes an intentional middle-finger pan
      // from a curled middle finger resting beside a normal index pinch.
      let next = null;
      this.indexPeak = Math.max(this.indexPeak, gaps.index);
      const closeLimit =
        navigation && frame.confidence >= 0.85 && this.indexPeak >= 0.65
          ? 0.43
          : 0.39;
      if (
        this.armed.index &&
        gaps.index <= closeLimit &&
        this.indexPeak - gaps.index >= 0.09
      )
        next = "index";
      else if (this.armed.middle && gaps.middle <= 0.32 && gaps.index >= 0.65)
        next = "middle";
      if (this.candidate !== next) {
        this.candidate = next;
        this.since = time;
      }
      // At low camera cadence, an open-to-firm closure already spans a
      // sizeable interval. Avoid charging another entire frame for navigation.
      const interval = time - (previous?.time ?? time);
      const clearClosure =
        interval >= 20 &&
        frame.confidence >= 0.94 &&
        this.lastAperture >= 0.68 &&
        gaps.index <= 0.19 &&
        gaps.middle > 0.52;
      const closing =
        navigation &&
        next === "index" &&
        (interval >= 50 || clearClosure) &&
        interval <= 150 &&
        frame.confidence >= 0.85 &&
        this.lastAperture >= 0.4 &&
        gaps.index <= 0.22;
      if (
        next &&
        (closing || time - this.since >= (gaps[next] <= 0.28 ? 24 : 65))
      ) {
        this.held = next;
        this.lastReleased = null;
        this.contactGap = gaps[next];
      }
    }
    this.lastAperture = gaps.index;
    const middle = (this.held || this.candidate) === "middle";
    this.cursor = trackPoint(
      this.cursor,
      middle ? frame.middleX : frame.x,
      middle ? frame.middleY : frame.y,
      time,
    );
    this.cursor.aperture = middle ? gaps.middle : gaps.index;
    this.patches = [
      {
        x: 1 - (middle ? frame.middleX : frame.x),
        y: middle ? frame.middleY : frame.y,
      },
      { x: 1 - frame.palmX, y: frame.palmY },
      ...frame.knuckles,
    ];
  }
}

export class HandInput {
  constructor(
    video,
    report,
    move,
    aim,
    telemetry = () => {},
    transformPair = () => {},
  ) {
    this.video = video;
    this.report = report;
    this.move = move;
    this.aim = aim;
    this.telemetry = telemetry;
    this.generation = 0;
    this.transformPair = transformPair;
    this.tracks = new Map();
    this.inspectionGesture = new InspectionGesture();
    this.lastTime = -Infinity;
  }
  clearHands() {
    this.recovering = false;
    this.dragOwner = null;
    this.inspectionGesture.reset();
    this.inspect?.(null);
    this.reference = this.preview = null;
    this.pointCursor = null;
    this.pairFingers = null;
    this.emptyPairSince = null;
    this.tracks.clear();
    this.control = "";
    this.aim(null, false, false, 0);
    this.aim(null, false, false, 1);
  }
  release() {
    this.floor = performance.now();
    this.clearHands();
  }
  previewFrame(live) {
    this.preview = null;
    if (!live || !this.reference || !this.control || this.confirmedView?.())
      return;
    const before = [],
      after = [],
      cursors = {};
    let finger;
    for (const side of ["Left", "Right"]) {
      const track = this.tracks.get(side);
      if (!track?.held || track.missing) continue;
      const shift = palmMotion(this.reference, live, track.patches);
      if (!shift) return;
      cursors[side] = shift;
      before.push(track.palm);
      after.push({ x: track.palm.x + shift.x, y: track.palm.y + shift.y });
      finger = track.held;
    }
    if (before.some((p, i) => p.x !== after[i].x || p.y !== after[i].y))
      this.preview = {
        before,
        after,
        finger,
        cursors,
        expires: this.reference.time + 150,
      };
  }
  stop() {
    this.generation++;
    this.release();
    this.worker?.terminate();
    this.worker = null;
    this.stream?.getTracks().forEach((track) => track.stop());
    this.stream = null;
    if (this.callback != null)
      this.video.cancelVideoFrameCallback(this.callback);
    this.callback = null;
    this.video.pause();
    this.video.srcObject = null;
    this.video.hidden = true;
    this.active = false;
    this.inferenceMs = null;
    this.ages = [];
    this.telemetry("");
  }
  consume(data, now, sourcePixels, livePixels) {
    if (data.time < this.floor) return;
    const age = now - data.time;
    if (data.elapsed > 0 && age <= MAX_SCREEN_FRAME_AGE_MS)
      this.inferenceMs =
        this.inferenceMs == null
          ? data.elapsed
          : 0.85 * this.inferenceMs + 0.15 * data.elapsed;
    if (this.ages && Number.isFinite(age) && age >= 0) {
      this.ages.push({ age, now });
      if (this.ages.length > 120) this.ages.shift();
      if (this.ages.length === 1 || now - (this.lastReport ?? 0) > 750) {
        const samples = this.ages.map((s) => s.age).sort((a, b) => a - b);
        const duration = now - this.ages[0].now;
        const rate =
          duration > 0
            ? Math.round((1000 * (samples.length - 1)) / duration) +
              " updates/s · "
            : "";
        const quantile = (q) =>
          Math.round(samples[Math.ceil(samples.length * q) - 1]);
        const late = samples.filter(
          (ms) => ms > MAX_SCREEN_FRAME_AGE_MS,
        ).length;
        this.telemetry(
          (this.profile ? this.profile + " · " : "") +
            rate +
            "Frame age p50 " +
            quantile(0.5) +
            " ms · p95 " +
            quantile(0.95) +
            " ms · " +
            late +
            "/" +
            samples.length +
            " late",
        );
        this.lastReport = now;
      }
    }
    if (!Number.isFinite(age) || age < 0 || data.time <= this.lastTime) return;
    if (data.width !== this.frameWidth || data.height !== this.frameHeight)
      this.clearHands();
    const stalled =
      age > MAX_SCREEN_FRAME_AGE_MS ||
      data.time - this.lastTime > MAX_SCREEN_SAMPLE_GAP_MS;
    if (stalled || this.recovering) {
      // A delayed result cannot move the view or complete a tap. Preserve
      // only the identity of a previously established navigation grip for
      // a bounded re-anchor. An observed release still ends it immediately.
      const canRecover =
        (this.recovering ||
          (this.confirmedView?.() && this.canResumeNavigation?.())) &&
        this.tracks.size &&
        [...this.tracks.values()].every(
          (t) => t.held && !t.missing && now - t.palm.time <= 700,
        );
      if (canRecover) {
        this.recovering = true;
        this.control = "";
        this.reference = this.preview = null;
        this.inspectionGesture.reset();
        this.inspect?.(null);
        this.aim(null, false, false, 0);
        this.aim(null, false, false, 1);
      } else this.clearHands();
    }
    this.frameWidth = data.width;
    this.frameHeight = data.height;
    this.lastTime = data.time;
    if (age > MAX_SCREEN_FRAME_AGE_MS) {
      this.report(
        this.recovering
          ? "Tracking paused · hold your grip"
          : "Late camera frame · open to resume",
      );
      this.onTrialFrame?.(data, now, new Map());
      return;
    }
    const { landmarks = [], handedness = [] } = data.result ?? {};
    if (
      this.pairFingers &&
      age <= MAX_SCREEN_FRAME_AGE_MS &&
      !landmarks.length
    ) {
      this.emptyPairSince ??= data.time;
      if (data.time - this.emptyPairSince >= MAX_SCREEN_SAMPLE_GAP_MS) {
        // Both grips have left. The next hand must open and acquire anew.
        this.pairFingers = null;
      }
    } else {
      this.emptyPairSince = null;
    }
    const observed = new Map();
    if (age <= MAX_SCREEN_FRAME_AGE_MS && landmarks.length <= 2) {
      let firstPalm;
      for (const [index, hand] of landmarks.entries()) {
        const label = handedness[index]?.[0];
        let side = label?.categoryName;
        const frame = observation(
          { landmarks: [hand] },
          data.width,
          data.height,
        );
        // A partial hand entering at the edge must not cancel the other grip.
        if (!frame) continue;
        frame.confidence = label?.score;
        frame.knuckles = [hand[5], hand[17]];
        if (this.inspect && landmarks.length === 1 && label?.score >= 0.85)
          frame.inspection = inspectionPose(hand, data.width, data.height);
        if (
          firstPalm &&
          Math.hypot(
            frame.palmX - firstPalm.palmX,
            frame.palmY - firstPalm.palmY,
          ) < 0.045
        ) {
          observed.clear();
          break;
        }
        firstPalm = frame;
        if (!["Left", "Right"].includes(side)) continue;
        const distance = (track) =>
          track
            ? Math.hypot(frame.palmX - track.palm.x, frame.palmY - track.palm.y)
            : Infinity;
        // With both hands visible, identity can flicker even when neither palm
        // has moved. Use a close, clearly separated prior position in that case.
        if (landmarks.length === 2 && label.score >= 0.55) {
          const other = side === "Left" ? "Right" : "Left";
          const near = distance(this.tracks.get(other));
          if (near < 0.1 && near + 0.12 < distance(this.tracks.get(side)))
            side = other;
        }
        if (observed.has(side)) {
          observed.clear();
          break;
        }
        const track = this.tracks.get(side);
        const jump = distance(track);
        if (!(label.score >= 0.75 || (label.score >= 0.55 && jump < 0.1)))
          continue;
        if (track && jump > 0.25) {
          this.tracks.delete(side);
          this.control = "";
        }
        observed.set(side, frame);
      }
    }
    if (this.recovering) {
      const same =
        observed.size === this.tracks.size &&
        landmarks.length === observed.size &&
        [...this.tracks].every(([side, t]) => {
          const f = observed.get(side);
          return (
            f &&
            f.confidence >= 0.85 &&
            Math.hypot(f.palmX - t.palm.x, f.palmY - t.palm.y) < 0.09 &&
            (t.held === "index"
              ? f.aperture < 0.34
              : f.middleGap < 0.3 && f.aperture > 0.65)
          );
        });
      if (!same) this.clearHands();
      else {
        for (const t of this.tracks.values())
          t.palm = t.navigation = t.cursor = null;
        this.recovering = false;
      }
    }
    const held = [];
    for (const side of ["Left", "Right"]) {
      if (!observed.has(side)) {
        const track = this.tracks.get(side);
        const singleMiss =
          !landmarks.length &&
          age <= MAX_SCREEN_FRAME_AGE_MS &&
          track?.held &&
          !track.missing;
        if (
          (!observed.size && !singleMiss) ||
          !track ||
          data.time - track.palm.time > 140
        )
          this.tracks.delete(side);
        else track.missing = true;
        continue;
      }
      let track = this.tracks.get(side);
      if (
        track?.missing &&
        (data.time - track.palm.time > 140 ||
          Math.hypot(
            observed.get(side).palmX - track.palm.x,
            observed.get(side).palmY - track.palm.y,
          ) > 0.1)
      )
        track = null;
      track ??= new ScreenHand();
      if (track.missing) {
        track.missing = false;
        track.navigation = track.palm = track.cursor = null;
        track.candidate = null;
      }
      this.tracks.set(side, track);
      const wasHeld = track.held;
      const previous = track.navigation;
      const frame = observed.get(side);
      track.update(frame, data.time, this.fastNavigation?.());
      track.navigation = track.palm;
      if (track.held)
        held.push({ side, track, frame, previous, acquired: !wasHeld });
    }
    // A missing hand at the edge is not an observed release. Keep the
    // two-hand operation paused instead of routing its survivor into orbit.
    if (held.length === 2) {
      this.pairFingers = Object.fromEntries(
        held.map((h) => [h.side, h.track.held]),
      );
    } else if (this.pairFingers && observed.size === 2) {
      // An opening of the only visible hand can be followed by a fresh
      // pinch while its partner is still clipped. That is not a handoff.
      for (const [side, frame] of observed) {
        const gap =
          this.pairFingers[side] === "middle"
            ? frame.middleGap
            : frame.aperture;
        const track = this.tracks.get(side);
        if (
          Number.isFinite(gap) &&
          (gap >= 0.52 ||
            (gap >= 0.28 &&
              !track.candidate &&
              track.lastReleased === this.pairFingers[side]))
        ) {
          this.pairFingers = null;
          break;
        }
      }
    }
    const paused = !!this.pairFingers && held.length < 2;
    const [singleSide, singleFrame] =
      observed.size === 1 ? observed.entries().next().value : [];
    const grip =
      held.length === 1 && !paused ? held[0].side + held[0].track.held : null;
    if (this.dragOwner !== grip) this.dragOwner = null;
    const inspection = this.inspectionGesture.update(
      singleSide,
      !this.dragOwner && !paused && this.inspect && singleFrame?.inspection,
      data.time,
    );
    if (inspection?.point) {
      this.pointCursor = trackPoint(
        this.pointSide === singleSide ? this.pointCursor : null,
        inspection.point.x,
        inspection.point.y,
        data.time,
      );
      inspection.point = this.pointCursor;
    } else this.pointCursor = null;
    this.pointSide = singleSide;
    if (inspection?.scale)
      inspection.anchor = { x: singleFrame.palmX, y: singleFrame.palmY };
    if (grip && !inspection && singleFrame?.inspection?.pinch)
      this.dragOwner = grip;
    const control =
      paused || inspection
        ? ""
        : held.map((h) => h.side + h.track.held).join("+");
    for (const [slot, side] of ["Left", "Right"].entries()) {
      const track = observed.has(side) ? this.tracks.get(side) : null;
      const pick =
        !paused &&
        !inspection &&
        held.length === 1 &&
        held[0].acquired &&
        held[0].side === side &&
        track.held === "index";
      this.aim(
        inspection?.point && track
          ? { ...inspection.point, aperture: 1 }
          : (track?.cursor ?? null),
        pick,
        Boolean(track?.held) && !inspection,
        slot,
        held.length === 1 && !paused,
        !paused &&
          !inspection &&
          observed.size === 1 &&
          !track?.held &&
          track?.lastReleased === "index",
        observed.size === 1,
        track?.palm,
      );
    }
    if (control && control === this.control && held.every((h) => h.previous)) {
      // Match both palms to the same image. Advancing just one hand during
      // a sideways pan would manufacture a change in scale and angle.
      let shifts;
      if (
        this.confirmedView?.() &&
        sourcePixels?.time === data.time &&
        livePixels &&
        now - livePixels.time < 65
      ) {
        const matches = held.map(({ track }) =>
          palmMotion(sourcePixels, livePixels, track.patches),
        );
        if (matches.every(Boolean)) shifts = matches;
      }
      const sampleTime = shifts ? livePixels.time : data.time;
      const fresh = held.every(({ previous }) => previous.time < sampleTime);
      for (const [index, { track, previous, frame }] of held.entries()) {
        track.navigation = fresh
          ? trackPoint(
              previous,
              frame.palmX + (shifts?.[index].x ?? 0),
              frame.palmY + (shifts?.[index].y ?? 0),
              sampleTime,
            )
          : previous;
      }

      if (
        held.length === 2 &&
        held.some(
          (h) =>
            h.previous.x !== h.track.navigation.x ||
            h.previous.y !== h.track.navigation.y,
        )
      ) {
        this.transformPair(
          held.map((h) => h.previous),
          held.map((h) => h.track.navigation),
        );
      } else if (held.length === 1) {
        const { track, previous } = held[0];
        const dx = track.navigation.x - previous.x,
          dy = track.navigation.y - previous.y;
        if (dx || dy) this.move(1.65 * dx, 1.65 * dy, track.held);
      }
    }
    this.control = control;
    this.inspect?.(inspection, data.time, singleSide);
    this.onTrialFrame?.(data, now, observed);
    const tracks = [...this.tracks.values()].filter((t) => !t.missing);
    this.report(
      inspection?.point
        ? "Two fingers · hold steady over a part to focus"
        : inspection?.scale
          ? "Fingertip zoom · open to enlarge, gather to shrink"
          : paused
            ? "Zoom paused · bring both hands back into view. Open and pinch again if needed."
            : held.length === 2
              ? "Two hands engaged · spread, slide or twist"
              : held.length
                ? held[0].track.held === "middle"
                  ? "Pan engaged · move your hand"
                  : "Pinch engaged · move your hand"
                : tracks.some((t) => t.candidate)
                  ? "Pinch detected"
                  : tracks.some((t) => t.armed.index)
                    ? "Hand ready · pinch to grab"
                    : age > MAX_SCREEN_FRAME_AGE_MS
                      ? "Late camera frame · open to resume"
                      : "Show an open hand to begin",
    );
  }
  async start() {
    this.stop();
    const generation = this.generation;
    this.active = true;
    const current = () => generation === this.generation;
    const fail = (message) => {
      if (current()) {
        this.stop();
        this.report(message);
      }
    };
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          resizeMode: { ideal: "none" },
          frameRate: { ideal: 60 },
        },
        audio: false,
      });
      if (!current()) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      this.stream = stream;
      stream.getVideoTracks()[0].onended = () => fail("Camera disconnected.");
      this.video.srcObject = stream;
      await this.video.play();
      if (!current()) return;
      this.video.hidden = false;
      if (!this.video.requestVideoFrameCallback)
        throw Error("This browser lacks timed video frames.");
      const worker = (this.worker = new Worker("./vision-worker.js"));
      this.report("Loading the local hand tracker…");
      // Keep just the latest presentation timestamp while inference is busy.
      // On completion sample the live video immediately if it has advanced.
      // No bitmap waits in a queue behind another frame.
      let busy = false,
        latest = -Infinity,
        submitted = -Infinity,
        presentedAt = -Infinity;
      let sample, latestPixels, submittedPixels;
      try {
        sample = motionSampler();
      } catch {
        /* Landmark-only rendering is available. */
      }
      const submit = async () => {
        if (
          !current() ||
          busy ||
          latest <= submitted ||
          performance.now() - latest > MAX_SCREEN_FRAME_AGE_MS ||
          performance.now() - presentedAt > 12
        )
          return;
        busy = true;
        const time = (submitted = latest);
        submittedPixels = latestPixels;
        try {
          const { videoWidth: width, videoHeight: height } = this.video;
          const scale = 640 / Math.max(width, height);
          const options =
            scale < 1
              ? {
                  resizeWidth: Math.max(1, Math.round(width * scale)),
                  resizeHeight: Math.max(1, Math.round(height * scale)),
                }
              : {};
          const image = await createImageBitmap(this.video, options);
          if (!current()) {
            image.close();
            return;
          }
          worker.postMessage({ kind: "frame", image, time }, [image]);
        } catch {
          fail("Camera capture stopped.");
        }
      };
      const onVideo = (now, meta) => {
        if (!current()) return;
        latest = meta.captureTime ?? meta.presentationTime ?? now;
        presentedAt = performance.now();
        this.callback = this.video.requestVideoFrameCallback(onVideo);
        latestPixels = null;
        if (sample && this.control && latest >= this.floor) {
          try {
            latestPixels = sample(this.video, latest);
          } catch {
            sample = null;
          }
        }
        this.previewFrame(latestPixels);
        submit();
      };
      worker.onmessage = ({ data }) => {
        if (!current()) return;
        if (data.kind === "error") {
          fail("Tracking unavailable. " + data.reason);
          return;
        }
        if (data.kind === "result") {
          this.consume(data, performance.now(), submittedPixels, latestPixels);
          this.reference =
            this.control && submittedPixels?.time === this.lastTime
              ? submittedPixels
              : null;
          this.previewFrame(latestPixels);
          busy = false;
          submit();
        }
        if (data.kind === "ready") {
          this.profile = data.profile;
          this.report("Open either hand, then pinch to grab.");
          this.callback = this.video.requestVideoFrameCallback(onVideo);
        }
      };
      worker.onerror = () =>
        fail("Hand tracker stopped. Mouse control is available.");
      worker.postMessage({ kind: "init" });
    } catch (error) {
      fail("Camera unavailable. " + error.message);
    }
  }
}
