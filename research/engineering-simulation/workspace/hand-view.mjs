import { Quaternion, Vector3 } from "./vendor/three/three.module.min.js";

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
      this.time = time;
      return changed;
    }
    const dt = Math.max(0, Math.min(40, time - this.time));
    this.time = time;
    if (
      position.equals(this.position) &&
      rotation.equals(this.rotation) &&
      this.zoom === zoom
    )
      return false;
    const amount = -Math.expm1(-dt / 17);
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
