/**
 * 7-point sparkline for stat tiles: de-emphasis hue for the history, accent
 * end-dot (with surface ring) for the latest day. Missing days break the line.
 * Purely decorative - the tile's text carries the value - so it is aria-hidden.
 */
export function Sparkline({
  values,
  width = 112,
  height = 32,
  accent = false,
}: {
  values: (number | null)[];
  width?: number;
  height?: number;
  /** Use the brand red for the latest-day dot (heart rate only). */
  accent?: boolean;
}) {
  const nums = values.filter((v): v is number => v !== null);
  if (nums.length === 0) return <div style={{ width, height }} aria-hidden />;
  const min = Math.min(...nums);
  const max = Math.max(...nums);
  const span = max - min || 1;
  const pad = 5;
  const x = (i: number) => pad + (i * (width - pad * 2)) / Math.max(values.length - 1, 1);
  const y = (v: number) => height - pad - ((v - min) / span) * (height - pad * 2);

  const segments: string[] = [];
  let current = "";
  values.forEach((v, i) => {
    if (v === null) {
      if (current) segments.push(current);
      current = "";
    } else {
      current += `${current ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)} `;
    }
  });
  if (current) segments.push(current);

  const lastIdx = values.length - 1 - [...values].reverse().findIndex((v) => v !== null);
  const last = values[lastIdx] as number;

  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden className="overflow-visible">
      {segments.map((d, i) => (
        <path key={i} d={d} fill="none" stroke="var(--chart-muted)" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />
      ))}
      {segments.every((s) => !s.includes("L")) &&
        values.map((v, i) => (v !== null && i !== lastIdx ? <circle key={i} cx={x(i)} cy={y(v)} r={2} fill="var(--chart-muted)" /> : null))}
      <circle cx={x(lastIdx)} cy={y(last)} r={4} fill={accent ? "var(--accent)" : "var(--chart-line)"} stroke="var(--bg)" strokeWidth={2} />
    </svg>
  );
}
