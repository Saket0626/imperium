import { Quaternion, Vector3 } from "./vendor/three/three.module.min.js";

// Camera updates set a destination; display frames approach it without
// extrapolation. Cancelling leaves the model at the scale already on screen.
export class FingertipZoom {
  target = null;
  add(scale, ratio, now) {
    if (ratio === 1) return;
    if (this.target === null) this.time = now;
    this.target = Math.max(0.12, Math.min(16, (this.target ?? scale) * ratio));
  }
  cancel() {
    this.target = null;
  }
  step(scale, now) {
    if (this.target === null) return scale;
    const dt = Math.max(0, Math.min(32, now - this.time));
    if (!dt) return scale;
    this.time = now;
    const distance = Math.log(this.target / scale);
    if (Math.abs(distance) < 0.00015) {
      const final = this.target;
      this.cancel();
      return final;
    }
    const delta = distance * -Math.expm1(-dt / 38);
    const limit = Math.min(0.078, dt * 0.005);
    return scale * Math.exp(Math.max(-limit, Math.min(limit, delta)));
  }
}

// Presentation only. Follow the latest confirmed transform along the
// shortest arc, without integrating velocity or feeding it back to the grab.
export class HandView {
  position = new Vector3();
  rotation = new Quaternion();
  zoom = 1;
  key = "";
  update(key, position, rotation, time, zoom = 1) {
    if (!key || key !== this.key) {
      const changed = this.key !== key;
      this.key = key;
      this.position.copy(position);
      this.rotation.copy(rotation);
      this.zoom = zoom;
      this.spanTarget = zoom;
      this.spanDirection = 0;
      this.time = time;
      return changed;
    }
    const dt = Math.max(0, Math.min(40, time - this.time));
    this.time = time;
    if (key.includes("+")) {
      // A landmark wobble can briefly reverse the measured hand span.
      // Follow forward travel immediately. Accumulate opposing travel
      // against the last extreme, so even a slow reversal gets through.
      const change = Math.log(zoom / this.spanTarget);
      const direction = Math.sign(change);
      if (
        direction &&
        (direction === this.spanDirection || Math.abs(change) >= 0.0065)
      ) {
        this.spanDirection = direction;
        this.spanTarget = zoom;
      }
      zoom = this.spanTarget;
    }
    if (
      position.equals(this.position) &&
      rotation.equals(this.rotation) &&
      this.zoom === zoom
    )
      return false;
    // Let a clear change in direction or span reach the screen quickly.
    // Small corrections still settle gently, with no velocity extrapolation.
    const travel = Math.min(
      1,
      Math.max(
        this.position.distanceToSquared(position) / 0.0016,
        (1 - Math.min(1, Math.abs(this.rotation.dot(rotation)))) / 0.0002,
        Math.abs(zoom / this.zoom - 1) / 0.035,
      ),
    );
    const amount = -Math.expm1(-dt / (17 - 8 * travel));
    this.position.lerp(position, amount);
    this.rotation.slerp(rotation, amount);
    if (this.zoom !== zoom) {
      this.zoom *= Math.pow(zoom / this.zoom, amount);
      if (Math.abs(this.zoom / zoom - 1) < 0.0001) this.zoom = zoom;
    }
    if (this.position.distanceToSquared(position) < 1e-8)
      this.position.copy(position);
    if (this.rotation.angleTo(rotation) < 0.0006) this.rotation.copy(rotation);
    return true;
  }
}
