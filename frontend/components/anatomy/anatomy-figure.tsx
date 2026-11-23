"use client";

import { useMemo, useState } from "react";
import { SourceBadge } from "@/components/health/source-badge";
import { formatValue } from "@/lib/metrics";
import { cn, formatDateTime } from "@/lib/utils";
import type { MetricType, OverviewItem } from "@/types/health";
import { buildBranches, smoothPath, TRUNKS } from "./vessels";

/*
 * Original illustration (drawn for HealthMax): a dark, glass-like human bust with rim light, glowing
 * vessels and a lit heart. It is decorative navigation, not a medical model and not the patient's anatomy;
 * nothing drawn here is a finding. Plain SVG: no image asset, no extra dependency, scales with the card.
 */

interface Region {
  id: "head" | "lungs" | "heart" | "body";
  label: string;
  metrics: MetricType[];
  /** Hotspot position as a percentage of the figure box. */
  x: number;
  y: number;
}

const REGIONS: Region[] = [
  { id: "head", label: "Head: sleep", metrics: ["sleep_duration"], x: 50, y: 11 },
  { id: "lungs", label: "Lungs: oxygen and breathing", metrics: ["spo2", "respiratory_rate"], x: 36, y: 50 },
  { id: "heart", label: "Heart: heart rate and blood pressure", metrics: ["heart_rate", "systolic_bp", "diastolic_bp"], x: 54, y: 48 },
  { id: "body", label: "Body: temperature, weight and activity", metrics: ["body_temperature", "weight", "steps"], x: 50, y: 78 },
];

// Silhouette (front view, arms to mid-forearm), symmetric about x = 150.
const HEAD =
  "M150 12 C173 12 186 31 186 56 C186 75 179 90 168 99 C162 104 156 107 150 107 C144 107 138 104 132 99 C121 90 114 75 114 56 C114 31 127 12 150 12 Z";
const BODY =
  "M138 94 C138 107 136 117 131 124 C115 132 91 134 77 142 C61 151 53 167 51 187 C49 215 49 251 51 291 C52 311 53 331 55 353 L79 353 C79 321 81 291 85 263 C87 247 89 233 93 223 C95 261 99 301 103 341 L105 400 H195 L197 341 C201 301 205 261 207 223 C211 233 213 247 215 263 C219 291 221 321 221 353 L245 353 C247 331 248 311 249 291 C251 251 251 215 249 187 C247 167 239 151 223 142 C209 134 185 132 169 124 C164 117 162 107 162 94 Z";
const LUNGS = [
  "M120 170 C104 182 100 216 106 244 C114 258 132 254 138 240 L140 178 C136 168 126 166 120 170 Z",
  "M180 170 C196 182 200 216 194 244 C186 258 168 254 162 240 L160 178 C164 168 174 166 180 170 Z",
];
export function AnatomyFigure({ items }: { items: OverviewItem[] }) {
  const [selected, setSelected] = useState<Region["id"]>("heart");
  // Generated once: the branch network is deterministic (fixed seed).
  const trunkPaths = useMemo(() => TRUNKS.map((tr) => smoothPath(tr.pts)).join(" "), []);
  const branches = useMemo(() => buildBranches(7), []);
  const region = REGIONS.find((r) => r.id === selected)!;
  const byType = new Map(items.map((i) => [i.metric.type, i]));
  const shown = region.metrics.filter((t) => t !== "diastolic_bp").map((t) => byType.get(t)).filter((i): i is OverviewItem => !!i);

  return (
    <div className="grid h-full gap-4 sm:grid-cols-[minmax(0,1.25fr)_minmax(0,0.85fr)] sm:items-center">
      <div className="relative mx-auto aspect-[3/4] w-full max-w-96">
        <svg viewBox="0 0 300 400" className="absolute inset-0 size-full" role="img" aria-label="Illustration of a human upper body with selectable regions. It is not a picture of your anatomy.">
          <defs>
            {/* Translucent glass body: dark core, silvery edges. */}
            <radialGradient id="hm-glass" cx="0.5" cy="0.42" r="0.62">
              <stop offset="0" stopColor="#0d1016" />
              <stop offset="0.55" stopColor="#1a2029" />
              <stop offset="0.82" stopColor="#4a5866" />
              <stop offset="1" stopColor="#c3d3dd" />
            </radialGradient>
            <radialGradient id="hm-head-glass" cx="0.45" cy="0.45" r="0.6">
              <stop offset="0" stopColor="#11151c" />
              <stop offset="0.7" stopColor="#2a3340" />
              <stop offset="1" stopColor="#b8cad6" />
            </radialGradient>
            <linearGradient id="hm-spec" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0" stopColor="#ffffff" stopOpacity="0.55" />
              <stop offset="1" stopColor="#ffffff" stopOpacity="0" />
            </linearGradient>
            <radialGradient id="hm-backdrop" cx="0.5" cy="0.45" r="0.6">
              <stop offset="0" stopColor="var(--mist)" stopOpacity="0.4" />
              <stop offset="1" stopColor="var(--mist)" stopOpacity="0" />
            </radialGradient>
            <radialGradient id="hm-chest" cx="0.5" cy="0.5" r="0.5">
              <stop offset="0" stopColor="#ff6a2a" stopOpacity="0.95" />
              <stop offset="0.3" stopColor="#ff2a1a" stopOpacity="0.55" />
              <stop offset="0.65" stopColor="#d4101a" stopOpacity="0.18" />
              <stop offset="1" stopColor="#d4101a" stopOpacity="0" />
            </radialGradient>
            <radialGradient id="hm-chamber" cx="0.4" cy="0.38" r="0.7">
              <stop offset="0" stopColor="#fff1dc" />
              <stop offset="0.25" stopColor="#ff9a4a" />
              <stop offset="0.6" stopColor="#ff2a1a" />
              <stop offset="1" stopColor="#8a0010" />
            </radialGradient>
            <filter id="hm-bloom" x="-30%" y="-30%" width="160%" height="160%">
              <feGaussianBlur stdDeviation="1.6" result="b1" />
              <feGaussianBlur in="SourceGraphic" stdDeviation="4" result="b2" />
              <feMerge>
                <feMergeNode in="b2" />
                <feMergeNode in="b1" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
            <filter id="hm-soft" x="-20%" y="-20%" width="140%" height="140%">
              <feGaussianBlur stdDeviation="3" />
            </filter>
            <filter id="hm-haze" x="-40%" y="-40%" width="180%" height="180%">
              <feGaussianBlur stdDeviation="9" />
            </filter>
            <clipPath id="hm-clip">
              <path d={HEAD} />
              <path d={BODY} />
            </clipPath>
            <linearGradient id="hm-fade" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0.82" stopColor="white" />
              <stop offset="1" stopColor="white" stopOpacity="0" />
            </linearGradient>
            <mask id="hm-mask">
              <rect width="300" height="400" fill="url(#hm-fade)" />
            </mask>
          </defs>

          <ellipse cx="150" cy="190" rx="150" ry="190" fill="url(#hm-backdrop)" />

          <g mask="url(#hm-mask)">
            <path d={HEAD} fill="url(#hm-head-glass)" />
            <path d={BODY} fill="url(#hm-glass)" />

            <g clipPath="url(#hm-clip)">
              {/* Lungs and brain: faint darker glass, lit when selected */}
              {LUNGS.map((d) => (
                <path key={d} d={d} fill={selected === "lungs" ? "#6d8ba0" : "#2b3846"} opacity={selected === "lungs" ? 0.55 : 0.45} />
              ))}
              <ellipse cx="150" cy="46" rx="25" ry="21" fill={selected === "head" ? "#8aa0b8" : "#2b3846"} opacity={selected === "head" ? 0.5 : 0.4} />

              {/* Chest glow behind the vessels */}
              <circle cx="152" cy="200" r="110" fill="url(#hm-chest)" className="heart-glow" />

              {/* Vessel network: haze, glow and bright core */}
              <g filter="url(#hm-haze)" opacity="0.5">
                <path d={trunkPaths} fill="none" stroke="#ff2a1a" strokeWidth="5" strokeLinecap="round" />
                <path d={branches[0]} fill="none" stroke="#ff2a1a" strokeWidth="3" strokeLinecap="round" />
              </g>
              <g filter="url(#hm-bloom)">
                <path d={trunkPaths} fill="none" stroke="#ff3a24" strokeWidth="1.9" strokeLinecap="round" />
                <path d={branches[0]} fill="none" stroke="#ff3a24" strokeWidth="1.1" strokeLinecap="round" />
                <path d={branches[1]} fill="none" stroke="#ff4a2e" strokeWidth="0.7" strokeLinecap="round" opacity="0.9" />
                <path d={branches[2]} fill="none" stroke="#ff5a3a" strokeWidth="0.45" strokeLinecap="round" opacity="0.75" />
              </g>
              {/* Hot cores on the main trunks near the heart */}
              <path d={trunkPaths} fill="none" stroke="#ffd2b0" strokeWidth="0.6" strokeLinecap="round" opacity="0.55" />

              {/* Specular highlights: shoulders, chest and head catch the light */}
              <path d="M70 150 C86 138 110 134 128 132" fill="none" stroke="url(#hm-spec)" strokeWidth="3" strokeLinecap="round" opacity="0.55" filter="url(#hm-soft)" />
              <path d="M232 150 C216 138 192 134 172 132" fill="none" stroke="url(#hm-spec)" strokeWidth="3" strokeLinecap="round" opacity="0.4" filter="url(#hm-soft)" />
              <path d="M126 34 C134 22 146 18 156 18" fill="none" stroke="#ffffff" strokeWidth="2.5" strokeLinecap="round" opacity="0.35" filter="url(#hm-soft)" />
            </g>

            {/* Rim light along the silhouette */}
            <path d={HEAD} fill="none" stroke="#e3eff5" strokeWidth="1.2" opacity="0.75" />
            <path d={BODY} fill="none" stroke="#e3eff5" strokeWidth="1.2" opacity="0.75" strokeLinejoin="round" />
            <path d={BODY} fill="none" stroke="#dcecf4" strokeWidth="6" opacity="0.18" filter="url(#hm-soft)" />

            {/* Heart: chambers with glowing edges, aortic arch and great vessels */}
            <g filter="url(#hm-bloom)">
              <path d="M138 178 C126 182 122 198 128 212 C136 226 150 234 158 238 C150 222 146 202 150 186 C148 180 144 176 138 178 Z" fill="url(#hm-chamber)" />
              <path d="M160 182 C176 178 188 190 186 206 C184 222 170 234 158 240 C154 222 152 200 160 182 Z" fill="url(#hm-chamber)" />
              <path d="M142 176 C136 168 140 158 150 160 C156 162 158 170 156 178 Z" fill="url(#hm-chamber)" opacity="0.9" />
              <path d="M162 178 C166 168 176 166 180 174 C182 180 176 186 168 186 Z" fill="url(#hm-chamber)" opacity="0.85" />
              <path d="M152 172 C150 158 156 148 168 148 C178 148 182 156 180 166" fill="none" stroke="#ff7a40" strokeWidth="4" strokeLinecap="round" />
              <path d="M160 150 L160 138 M168 148 L172 136 M176 152 L182 142" stroke="#ff6a36" strokeWidth="2.2" strokeLinecap="round" />
              <path d="M150 186 C152 204 154 222 158 238" fill="none" stroke="#ffe0c0" strokeWidth="1" opacity="0.8" />
              <path d="M130 196 C134 186 142 182 148 184" fill="none" stroke="#fff1dc" strokeWidth="1.2" strokeLinecap="round" opacity="0.8" />
            </g>
          </g>
        </svg>
        {REGIONS.map((r) => (
          <button
            key={r.id}
            type="button"
            aria-pressed={selected === r.id}
            aria-label={r.label}
            onClick={() => setSelected(r.id)}
            style={{ left: `${r.x}%`, top: `${r.y}%` }}
            className={cn(
              "absolute flex size-6 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border backdrop-blur-sm transition-transform hover:scale-110",
              selected === r.id ? "border-white bg-white/90" : "border-white/50 bg-white/15",
            )}
          >
            <span aria-hidden className={cn("size-2 rounded-full", selected === r.id ? "bg-accent" : "bg-white")} />
          </button>
        ))}
      </div>

      <div className="min-w-0" aria-live="polite">
        <p className="text-sm text-muted">{region.label.split(":")[0]}</p>
        <h3 className="mt-0.5 text-xl font-normal tracking-tight first-letter:uppercase">{region.label.split(": ")[1]}</h3>
        {shown.length === 0 || shown.every((i) => !i.latest) ? (
          <p className="mt-3 text-sm text-muted">No readings yet for this area.</p>
        ) : (
          <dl className="mt-3 grid gap-3">
            {shown.map((i) => {
              const dia = i.metric.type === "systolic_bp" ? byType.get("diastolic_bp") : undefined;
              const label = i.metric.type === "systolic_bp" ? "Blood pressure" : i.metric.label;
              const value =
                i.metric.type === "systolic_bp" && dia?.latest && i.latest
                  ? `${formatValue(i.latest.value, i.metric)}/${formatValue(dia.latest.value, dia.metric)}`
                  : formatValue(i.latest?.value, i.metric);
              return (
                <div key={i.metric.type} className="rounded-xl bg-surface px-3 py-2.5">
                  <dt className="flex items-center justify-between gap-2 text-xs text-muted">
                    {label}
                    {i.latest && <SourceBadge source={i.latest.source} />}
                  </dt>
                  <dd className="mt-0.5">
                    <span className="font-display text-2xl font-semibold tabular-nums">{i.latest ? value : "—"}</span>{" "}
                    <span className="text-xs text-muted">{i.metric.unit}</span>
                    {i.latest && <span className="block text-xs text-muted">{formatDateTime(i.latest.measured_at)}</span>}
                  </dd>
                </div>
              );
            })}
          </dl>
        )}
        <p className="mt-3 text-xs text-muted">Illustration only. It shows where readings relate to, not findings about your body.</p>
      </div>
    </div>
  );
}
