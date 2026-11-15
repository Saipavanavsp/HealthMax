/**
 * Procedurally generated vessel network for the anatomy illustration.
 * Hand-placed trunks (heart to head, arms, abdomen, legs, lungs) sprout recursive branches.
 * A fixed seed keeps the drawing identical on every render and in every browser.
 * Paths are merged into a few width buckets so the SVG stays small (a handful of <path> elements).
 */

type Pt = [number, number];

function mulberry32(seed: number) {
  return () => {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const mirror = (pts: Pt[]): Pt[] => pts.map(([x, y]) => [300 - x, y]);

// Trunks as polylines (viewBox 0 0 300 400) with their stroke width.
const LEFT_NECK: Pt[] = [[148, 182], [146, 152], [144, 124], [143, 102], [140, 82], [137, 62], [140, 40]];
const LEFT_ARM: Pt[] = [[148, 180], [122, 168], [98, 160], [80, 170], [70, 198], [66, 236], [63, 276], [62, 316], [64, 352]];
const LEFT_LUNG: Pt[] = [[144, 194], [126, 190], [112, 200], [104, 220], [104, 248]];
const LEFT_LEG: Pt[] = [[151, 334], [139, 356], [127, 380], [119, 400]];
const DESCENDING: Pt[] = [[154, 226], [153, 262], [152, 300], [151, 334], [151, 368], [151, 400]];

export const TRUNKS: { pts: Pt[]; w: number }[] = [
  { pts: LEFT_NECK, w: 2.2 },
  { pts: mirror(LEFT_NECK).map(([x, y]) => [x + 8, y]) as Pt[], w: 2.2 },
  { pts: LEFT_ARM, w: 2 },
  { pts: mirror(LEFT_ARM).map(([x, y]) => [x + 6, y]) as Pt[], w: 2 },
  { pts: LEFT_LUNG, w: 1.5 },
  { pts: mirror(LEFT_LUNG).map(([x, y]) => [x + 10, y]) as Pt[], w: 1.5 },
  { pts: DESCENDING, w: 2.6 },
  { pts: LEFT_LEG, w: 1.7 },
  { pts: mirror(LEFT_LEG).map(([x, y]) => [x + 2, y]) as Pt[], w: 1.7 },
];

/** Smooth path through points (Catmull-Rom converted to cubic Béziers). */
export function smoothPath(pts: Pt[]): string {
  let d = `M${pts[0][0]} ${pts[0][1]}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i - 1] ?? pts[i];
    const p1 = pts[i];
    const p2 = pts[i + 1];
    const p3 = pts[i + 2] ?? p2;
    const c1: Pt = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
    const c2: Pt = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
    d += ` C${c1[0].toFixed(1)} ${c1[1].toFixed(1)} ${c2[0].toFixed(1)} ${c2[1].toFixed(1)} ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
  }
  return d;
}

/** Branch network merged into three width buckets: [major, medium, capillary]. */
export function buildBranches(seed = 7): [string, string, string] {
  const rnd = mulberry32(seed);
  const buckets: [string[], string[], string[]] = [[], [], []];

  function grow(x: number, y: number, angle: number, len: number, w: number, depth: number) {
    const ex = x + Math.cos(angle) * len;
    const ey = y + Math.sin(angle) * len;
    // Bend each segment slightly sideways so branches look organic, not straight.
    const bend = (rnd() - 0.5) * len * 0.5;
    const cx = (x + ex) / 2 + Math.cos(angle + Math.PI / 2) * bend;
    const cy = (y + ey) / 2 + Math.sin(angle + Math.PI / 2) * bend;
    const bucket = w > 1 ? 0 : w > 0.55 ? 1 : 2;
    buckets[bucket].push(`M${x.toFixed(1)} ${y.toFixed(1)} Q${cx.toFixed(1)} ${cy.toFixed(1)} ${ex.toFixed(1)} ${ey.toFixed(1)}`);
    if (depth <= 0) return;
    const children = rnd() < 0.3 ? 3 : 2;
    for (let i = 0; i < children; i++) {
      const spread = (0.35 + rnd() * 0.5) * (i % 2 === 0 ? 1 : -1);
      grow(ex, ey, angle + spread, len * (0.62 + rnd() * 0.18), w * 0.62, depth - 1);
    }
  }

  for (const { pts, w } of TRUNKS) {
    for (let i = 1; i < pts.length - 1; i++) {
      const [x, y] = pts[i];
      const dir = Math.atan2(pts[i + 1][1] - pts[i - 1][1], pts[i + 1][0] - pts[i - 1][0]);
      for (const side of [1, -1]) {
        if (rnd() < 0.15) continue;
        const a = dir + side * (0.7 + rnd() * 0.6);
        grow(x, y, a, 12 + rnd() * 16, w * 0.6, 3);
      }
    }
  }
  return [buckets[0].join(" "), buckets[1].join(" "), buckets[2].join(" ")];
}
