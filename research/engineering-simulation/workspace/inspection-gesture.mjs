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
    spread: gaps.reduce((a, b) => a + b, 0) / 4,
    point: pointing
      ? { x: 1 - (hand[8].x + hand[12].x) / 2, y: (hand[8].y + hand[12].y) / 2 }
      : null,
  };
}

export class InspectionGesture {
  reset() {
    this.side = null;
    this.start = null;
    this.level = 0;
    this.active = false;
    this.openedAt = null;
  }
  update(side, pose, time) {
    if (side !== this.side || !pose || time - this.last > 160) this.reset();
    this.side = side;
    this.last = time;
    if (!pose) return null;
    if (pose.compact && this.start == null) this.start = time;
    if (pose.compact && time - this.start >= 150) this.active = true;
    if (this.active) {
      if (!pose.compact) this.openedAt ??= time;
      const current = Math.min(1, Math.max(0, (pose.spread - 0.5) / 0.85));
      if (
        pose.point ||
        current < this.level - 0.16 ||
        (this.openedAt !== null && time - this.openedAt > 1600)
      ) {
        this.reset();
        return pose.point ? { point: pose.point } : null;
      }
      const level = Math.max(this.level, current);
      const scale = Math.pow(2.4, level - this.level);
      this.level = level;
      if (level === 1) this.reset();
      return { scale };
    }
    if (pose.compact) return { scale: 1 };
    this.start = null;
    return pose.point ? { point: pose.point } : null;
  }
}
