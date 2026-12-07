// Screen-space poses are normalized by the observed palm. A missing tip or
// a second visible hand always yields control to the existing tracker.
export function inspectionPose(hand, width, height) {
  if (
    hand.length !== 21 ||
    hand.some(
      (p) =>
        !p || ![p.x, p.y].every((v) => Number.isFinite(v) && v >= 0 && v <= 1),
    )
  )
    return null;
  const dist = (a, b) =>
    Math.hypot(
      (hand[a].x - hand[b].x) * width,
      (hand[a].y - hand[b].y) * height,
    );
  const palm = Math.max(dist(0, 9), dist(5, 17));
  if (palm < 14) return null;
  const tips = [8, 12, 16, 20];
  const gaps = tips.map((i) => dist(4, i) / palm);
  const reach = tips.map((i) => (dist(0, i) - dist(0, i - 2)) / palm);
  const pointing =
    reach[0] > 0.27 &&
    reach[1] > 0.27 &&
    reach[2] < 0.14 &&
    reach[3] < 0.14 &&
    gaps[0] > 0.6 &&
    gaps[1] > 0.6;
  return {
    compact: Math.max(...gaps) < 0.57,
    open: Math.min(...gaps) > 0.65 && reach.filter((r) => r > 0.19).length >= 3,
    pinch:
      (gaps[0] < 0.43 || gaps[1] < 0.32) && Math.max(gaps[2], gaps[3]) > 0.8,
    gaps,
    fingerSpan: (dist(8, 20) + dist(8, 16) + dist(12, 20)) / (3 * palm),
    extension: reach.reduce((a, b) => a + b, 0) / 4,
    spread: gaps.reduce((a, b) => a + b, 0) / 4,
    point: pointing
      ? { x: 1 - (hand[8].x + hand[12].x) / 2, y: (hand[8].y + hand[12].y) / 2 }
      : null,
  };
}

export class InspectionGesture {
  reset() {
    this.side = null;
    this.endpoint = null;
    this.anchor = null;
    this.direction = 0;
    this.pendingSince = null;
  }

  update(side, pose, time) {
    if (
      side !== this.side ||
      !pose ||
      time - this.last > 160 ||
      time <= this.last
    )
      this.reset();
    this.side = side;
    this.last = time;
    if (!pose || pose.point || pose.pinch) {
      this.reset();
      return pose?.point ? { point: pose.point } : null;
    }

    const level = pose.compact
      ? 0
      : Math.max(0, Math.min(1, (pose.spread - 0.5) / 0.85));
    const endpoint = pose.compact ? "closed" : pose.open ? "open" : null;
    const still = pose.compact || this.direction ? { scale: 1 } : null;
    if (!this.anchor) {
      if (endpoint !== this.endpoint) {
        this.endpoint = endpoint;
        this.since = time;
      }
      if (endpoint && time - this.since >= 150) {
        this.anchor = { level, pose };
        this.movedAt = time;
      }
      return still;
    }

    // A held endpoint remains armed. A hand resting halfway through a gesture
    // gives up the zoom clutch so the next unrelated movement starts fresh.
    if (endpoint) this.movedAt = time;
    if (time - this.movedAt > 1600) {
      this.reset();
      return null;
    }
    const delta = level - this.anchor.level;
    const sign = Math.sign(delta);
    if (
      !this.direction &&
      ((this.endpoint === "open" && delta > 0) ||
        (this.endpoint === "closed" && delta < 0))
    ) {
      this.anchor = { level, pose };
      return still;
    }
    const changingDirection = sign !== this.direction;
    if (Math.abs(delta) < (changingDirection ? 0.1 : 0.018)) {
      this.pendingSince = null;
      return still;
    }
    if (changingDirection) {
      // An index pinch can change the mean aperture substantially on its own.
      // Require coordinated tip motion to enter or reverse a zoom stroke.
      const movingTips = pose.gaps.filter(
        (gap, i) => sign * (gap - this.anchor.pose.gaps[i]) > 0.055,
      ).length;
      // Moving only the thumb changes all four thumb-to-tip distances.
      // Look for the other fingers spreading or extending independently.
      const fingerMotion = Math.max(
        sign * (pose.fingerSpan - this.anchor.pose.fingerSpan),
        sign * (pose.extension - this.anchor.pose.extension),
      );
      if (movingTips < 3 || !(fingerMotion >= 0.035)) {
        this.pendingSince = null;
        return still;
      }
      this.pendingSince ??= time;
      if ((this.direction || sign < 0) && time - this.pendingSince < 65)
        return { scale: 1 };
    }
    this.direction = sign;
    this.pendingSince = null;
    this.anchor = { level, pose };
    this.movedAt = time;
    return { scale: Math.pow(2.4, delta) };
  }
}
