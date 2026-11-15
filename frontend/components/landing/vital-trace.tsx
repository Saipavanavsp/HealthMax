/**
 * Decorative, explicitly simulated vital-sign trace for the landing hero.
 * Generated deterministically from a formula: it is not patient data.
 */
function buildTrace(width: number, height: number, beats: number): { d: string; length: number } {
  const mid = height * 0.58;
  const beatW = width / beats;
  const pts: [number, number][] = [[0, mid]];
  for (let i = 0; i < beats; i++) {
    const x0 = i * beatW;
    const amp = 0.85 + 0.15 * Math.sin(i * 1.7); // gentle beat-to-beat variation
    pts.push(
      [x0 + beatW * 0.18, mid],
      [x0 + beatW * 0.24, mid - height * 0.06], // P wave
      [x0 + beatW * 0.3, mid],
      [x0 + beatW * 0.38, mid],
      [x0 + beatW * 0.41, mid + height * 0.08], // Q
      [x0 + beatW * 0.45, mid - height * 0.5 * amp], // R
      [x0 + beatW * 0.49, mid + height * 0.16], // S
      [x0 + beatW * 0.53, mid],
      [x0 + beatW * 0.66, mid - height * 0.1], // T wave
      [x0 + beatW * 0.76, mid],
      [x0 + beatW, mid],
    );
  }
  let length = 0;
  for (let i = 1; i < pts.length; i++) length += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
  const d = pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join(" ");
  return { d, length: Math.ceil(length) };
}

export function VitalTrace() {
  const { d, length } = buildTrace(1200, 160, 7);
  return (
    <figure className="relative">
      <svg viewBox="0 0 1200 160" preserveAspectRatio="none" className="h-32 w-full sm:h-40" role="img"
           aria-label="Illustrative heart-rhythm trace (simulated)">
        <defs>
          <pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse">
            <path d="M40 0H0V40" fill="none" stroke="currentColor" strokeWidth="1" opacity="0.08" />
          </pattern>
        </defs>
        <rect width="1200" height="160" fill="url(#grid)" />
        <path
          d={d}
          fill="none"
          stroke="var(--trace)"
          strokeWidth="2.5"
          strokeLinejoin="round"
          strokeLinecap="round"
          vectorEffect="non-scaling-stroke"
          className="trace-path"
          style={{ ["--trace-length" as string]: `${length}` }}
        />
      </svg>
      <figcaption className="mt-2 text-xs text-muted">Simulated signal, shown for illustration only.</figcaption>
    </figure>
  );
}
