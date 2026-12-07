import * as T from "./vendor/three/three.module.min.js";

// Controllers and the assembly are direct children of the scene, in local XR metres.
export class SpatialGrab {
  constructor(root) {
    this.root = root;
    this.held = new Set();
  }
  start(hand) {
    this.held.add(hand);
    this.rebase();
  }
  end(hand) {
    this.held.delete(hand);
    this.rebase();
  }
  clear() {
    this.held.clear();
    this.base = null;
  }
  rebase() {
    this.base = null;
    const [a, b] = this.held;
    if (!a) return;
    const root = this.root;
    if (b) {
      const span = a.position.distanceTo(b.position);
      if (span < 0.04) {
        this.clear();
        return;
      }
      this.base = {
        span,
        center: a.position.clone().lerp(b.position, 0.5),
        position: root.position.clone(),
        scale: root.scale.x,
      };
    } else {
      root.updateMatrix();
      a.updateMatrix();
      this.base = { relative: a.matrix.clone().invert().multiply(root.matrix) };
    }
  }
  update() {
    const [a, b] = this.held;
    if (!a || !this.base) return;
    if (!a.visible || (b && !b.visible)) {
      this.clear();
      return;
    }
    const root = this.root,
      base = this.base;
    if (b) {
      const ratio = T.MathUtils.clamp(
        a.position.distanceTo(b.position) / base.span,
        0.1,
        10,
      );
      const center = a.position.clone().lerp(b.position, 0.5);
      root.position
        .copy(base.position)
        .sub(base.center)
        .multiplyScalar(ratio)
        .add(center);
      root.scale.setScalar(base.scale * ratio);
    } else {
      a.updateMatrix();
      a.matrix
        .clone()
        .multiply(base.relative)
        .decompose(root.position, root.quaternion, root.scale);
    }
  }
}
