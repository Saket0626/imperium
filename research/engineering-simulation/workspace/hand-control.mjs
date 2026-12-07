import { Grip, cameraInput } from "./grip.mjs";

// Screen-only interaction; source cadence and prediction age are different clocks.
const MAX_SCREEN_FRAME_AGE_MS = 320;
const MAX_SCREEN_SAMPLE_GAP_MS = 350;

export class HandInput {
  constructor(video, report, move, aim, telemetry = () => {}) {
    this.video = video;
    this.report = report;
    this.move = move;
    this.aim = aim;
    this.telemetry = telemetry;
    this.generation = 0;
    this.grip = new Grip({
      bridgeWithBoard: false,
      frameGapMs: MAX_SCREEN_SAMPLE_GAP_MS,
    });
  }
  release() {
    this.floor = performance.now();
    this.grip.reset();
    this.previous = null;
    this.aim(null);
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
    this.ages = [];
    this.telemetry("");
  }
  consume(data, now) {
    if (data.time < this.floor) return;
    const age = now - data.time;
    if (this.ages && Number.isFinite(age) && age >= 0) {
      this.ages.push(age);
      if (this.ages.length > 120) this.ages.shift();
      if (this.ages.length === 1 || now - (this.lastReport ?? 0) > 750) {
        const samples = [...this.ages].sort((a, b) => a - b);
        const quantile = (q) =>
          Math.round(samples[Math.ceil(samples.length * q) - 1]);
        const late = samples.filter(
          (ms) => ms > MAX_SCREEN_FRAME_AGE_MS,
        ).length;
        this.telemetry(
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
    const input = cameraInput(
      data.result,
      data.width,
      data.height,
      data.time,
      now,
      MAX_SCREEN_FRAME_AGE_MS,
    );
    if (input.kind !== "observed") {
      this.release();
      this.report(
        input.kind === "late"
          ? "Camera frame arrived late. Open your hand to resume."
          : "Show one open hand to resume.",
      );
      return;
    }
    if (
      this.grip.lastSeen !== null &&
      data.time - this.grip.lastSeen > MAX_SCREEN_SAMPLE_GAP_MS
    ) {
      this.grip.reset();
      this.previous = null;
    }
    if (this.grip.lastSeen !== null && data.time <= this.grip.lastSeen) return;
    if (this.grip.side && input.frame.side !== this.grip.side) this.release();
    this.grip.observe(input.frame, data.time);
    const holding = this.grip.mode === "held" && this.grip.previous !== null;
    this.aim(input.frame, holding && !this.previous, holding);
    if (holding && this.previous)
      this.move(
        1.65 * (input.frame.x - this.previous.x),
        1.65 * (input.frame.y - this.previous.y),
      );
    this.previous = holding ? input.frame : null;
    this.report(
      holding
        ? "Pinch engaged · move your hand"
        : this.grip.candidate === "pinched" && this.grip.openSeen
          ? "Pinch detected · hold briefly"
          : this.grip.openSeen
            ? "Hand ready · touch thumb to index"
            : "Spread thumb and index to begin",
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
        video: { width: { ideal: 640 }, height: { ideal: 480 } },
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
      const next = () => {
        if (!current()) return;
        this.callback = this.video.requestVideoFrameCallback(
          async (now, meta) => {
            const time = meta.captureTime ?? meta.presentationTime ?? now;
            try {
              const image = await createImageBitmap(this.video, {
                resizeWidth: 360,
                resizeHeight: Math.max(
                  1,
                  Math.round(
                    (360 * this.video.videoHeight) / this.video.videoWidth,
                  ),
                ),
              });
              if (!current()) {
                image.close();
                return;
              }
              worker.postMessage({ kind: "frame", image, time }, [image]);
            } catch {
              fail("Camera capture stopped.");
            }
          },
        );
      };
      worker.onmessage = ({ data }) => {
        if (!current()) return;
        if (data.kind === "error") {
          fail("Tracking unavailable. " + data.reason);
          return;
        }
        if (data.kind === "result") this.consume(data, performance.now());
        if (data.kind === "ready")
          this.report("Open your hand, then pinch to grab.");
        next();
      };
      worker.onerror = () =>
        fail("Hand tracker stopped. Mouse control is available.");
      worker.postMessage({ kind: "init" });
    } catch (error) {
      fail("Camera unavailable. " + error.message);
    }
  }
}
