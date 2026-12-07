// Match texture on two images of a model-confirmed grip. All coordinates
// here are in the unmirrored camera image until the final screen delta.
const patchRadius = 3,
  searchRadius = 8;

function displacement(base, live, point) {
  const { width, height, pixels } = base;
  const x = Math.round(point.x * (width - 1)),
    y = Math.round(point.y * (height - 1));
  const margin = patchRadius + searchRadius;
  if (x < margin || y < margin || x >= width - margin || y >= height - margin)
    return null;
  let low = 255,
    high = 0,
    unchanged = true;
  for (let j = -patchRadius; j <= patchRadius; j++) {
    for (let i = -patchRadius; i <= patchRadius; i++) {
      const k = (y + j) * width + x + i,
        value = pixels[k];
      if (value !== live.pixels[k]) unchanged = false;
      low = Math.min(low, value);
      high = Math.max(high, value);
    }
  }
  if (high - low < 18) return null;
  if (unchanged) return { x: 0, y: 0 };
  let score = Infinity,
    bestX = 0,
    bestY = 0;
  const span = searchRadius * 2 + 1,
    scores = new Float32Array(span * span);
  for (let dy = -searchRadius; dy <= searchRadius; dy++) {
    for (let dx = -searchRadius; dx <= searchRadius; dx++) {
      let cost = 0;
      for (let j = -patchRadius; j <= patchRadius; j++) {
        const start = (y + j) * width + x - patchRadius,
          shift = dy * width + dx;
        for (let k = start; k <= start + 2 * patchRadius; k++)
          cost += Math.abs(pixels[k] - live.pixels[k + shift]);
      }
      scores[(dy + searchRadius) * span + dx + searchRadius] = cost;
      if (cost < score) {
        score = cost;
        bestX = dx;
        bestY = dy;
      }
    }
  }
  if (
    score > 12 * (2 * patchRadius + 1) ** 2 ||
    Math.max(Math.abs(bestX), Math.abs(bestY)) === searchRadius
  )
    return null;
  // Repeating patterns, blank patches and near-equal distant matches provide
  // too little evidence to show a movement ahead of the landmark model.
  for (let j = 0; j < span; j++)
    for (let i = 0; i < span; i++) {
      if (
        Math.max(
          Math.abs(i - searchRadius - bestX),
          Math.abs(j - searchRadius - bestY),
        ) <= 2
      )
        continue;
      if (scores[j * span + i] < score * 1.25 + 80) return null;
    }
  if (score === 0) return { x: bestX, y: bestY };
  // Real movement rarely lands on an exact sampler pixel. Interpolate
  // within the verified local minimum to avoid stair-stepping slow drags.
  const centre = (bestY + searchRadius) * span + bestX + searchRadius;
  const offset = (stride) => {
    const a = scores[centre - stride],
      b = scores[centre + stride];
    const curvature = a + b - 2 * score;
    return curvature > 0
      ? Math.max(-0.5, Math.min(0.5, (a - b) / (2 * curvature)))
      : 0;
  };
  return { x: bestX + offset(1), y: bestY + offset(span) };
}

export function palmMotion(base, live, points) {
  if (
    !base ||
    !live ||
    base.width !== live.width ||
    base.height !== live.height ||
    live.time <= base.time ||
    live.time - base.time > 150
  )
    return null;
  const tip = displacement(base, live, points[0]);
  if (!tip) return null;
  // The pinch and some palm texture must have travelled together.
  for (const point of points.slice(1)) {
    const palm = displacement(base, live, point);
    if (palm && Math.hypot(palm.x - tip.x, palm.y - tip.y) <= 1.5)
      return {
        x: -(tip.x + palm.x) / (2 * base.width),
        y: (tip.y + palm.y) / (2 * base.height),
      };
  }
  return null;
}

export function motionSampler() {
  const canvas = new OffscreenCanvas(144, 108);
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) return null;
  return (video, time) => {
    if (!video.videoWidth || !video.videoHeight) return null;
    const scale = Math.min(144 / video.videoWidth, 192 / video.videoHeight);
    const width = Math.max(1, Math.round(video.videoWidth * scale));
    const height = Math.max(1, Math.round(video.videoHeight * scale));
    if (canvas.width !== width) canvas.width = width;
    if (canvas.height !== height) canvas.height = height;
    ctx.drawImage(video, 0, 0, canvas.width, height);
    const rgba = ctx.getImageData(0, 0, canvas.width, height).data;
    const pixels = new Uint8Array(canvas.width * height);
    for (let i = 0; i < pixels.length; i++)
      pixels[i] = (rgba[i * 4] + 2 * rgba[i * 4 + 1] + rgba[i * 4 + 2]) >> 2;
    return { width: canvas.width, height, pixels, time };
  };
}
