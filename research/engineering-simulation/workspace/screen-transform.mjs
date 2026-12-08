// The palms define a similarity transform on the plane through the assembly.
// Apply the permitted scale around their midpoint so off-centre holds stay put.
export function pairTransform(
  before,
  after,
  aspect,
  height,
  position,
  zoom,
  touch = false,
) {
  const project = (p) => ({
    x: (p.x - 0.5) * height * aspect,
    y: (0.5 - p.y) * height,
  });
  const [a, b] = before.map(project),
    [c, d] = after.map(project);
  const ux = b.x - a.x,
    uy = b.y - a.y,
    vx = d.x - c.x,
    vy = d.y - c.y;
  const span = Math.hypot(ux, uy),
    nextSpan = Math.hypot(vx, vy);
  const dot = ux * vx + uy * vy;
  if (Math.min(span, nextSpan) < (touch ? 0.01 : 0.09) * height || dot < 0)
    return null;
  const angle = Math.atan2(ux * vy - uy * vx, dot);
  // Keep fine gestures proportional. At wider spans, cover more zoom
  // before either palm reaches the edge. Taking the ratio of the same
  // curve in both directions makes returning to the start reversible.
  const effectiveSpan = (length) => {
    const fraction = length / (height * aspect);
    return touch ? fraction : fraction + 2.5 * Math.max(0, fraction - 0.4) ** 2;
  };
  const nextZoom = Math.max(
    0.12,
    Math.min(16, (zoom * effectiveSpan(nextSpan)) / effectiveSpan(span)),
  );
  const dx = ((position.x - (a.x + b.x) / 2) * nextZoom) / zoom;
  const dy = ((position.y - (a.y + b.y) / 2) * nextZoom) / zoom;
  const cos = Math.cos(angle),
    sin = Math.sin(angle);
  return {
    zoom: nextZoom,
    angle,
    x: (c.x + d.x) / 2 + cos * dx - sin * dy,
    y: (c.y + d.y) / 2 + sin * dx + cos * dy,
  };
}
