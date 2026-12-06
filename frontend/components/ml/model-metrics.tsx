"use client";

import { Badge } from "@/components/ui/panel";
import type { ModelId, TestMetrics } from "@/types/ml";

export const MODEL_TITLE: Record<ModelId, string> = {
  har: "Activity recognition",
  fall: "Fall-like event detection",
  anomaly: "Unusual-change detection",
};

const VARIANT_LABEL: Record<string, string> = {
  random_forest: "Random forest (baseline)",
  feature_model: "Feature-based model",
  cnn: "1-D convolutional network",
  cnn_lstm: "CNN-LSTM",
  rules: "Threshold rules (baseline)",
  hgb: "Gradient boosting",
  robust_z: "Robust z-score",
  isolation_forest: "Isolation Forest",
  autoencoder: "Autoencoder",
  ensemble: "Combined decision (used in the app)",
};
export const variantLabel = (k: string) => VARIANT_LABEL[k] ?? k;

const CLASS_LABEL: Record<string, string> = {
  walking: "Walking",
  walking_upstairs: "Upstairs",
  walking_downstairs: "Downstairs",
  sitting: "Sitting",
  standing: "Standing",
  lying: "Lying",
};
export const classLabel = (k: string) => CLASS_LABEL[k] ?? k.replace(/_/g, " ");

export const pct = (v: number | null | undefined, digits = 1) =>
  typeof v === "number" && Number.isFinite(v) ? `${(v * 100).toFixed(digits)}%` : "—";
export const num = (v: number | null | undefined, digits = 2) =>
  typeof v === "number" && Number.isFinite(v) ? v.toFixed(digits) : "—";

/** Data provenance chip: every metric on these pages says whether it came from real public data or simulation. */
export function DataBadge({ synthetic }: { synthetic: boolean | undefined }) {
  return synthetic ? <Badge tone="warn">Simulated data</Badge> : <Badge tone="trace">Public research data</Badge>;
}

/**
 * Confusion matrix as an accessible table with a single-hue heat scale (row-normalised: each cell's share of
 * the true class). Counts are always printed, so colour is never the only carrier of the value.
 */
export function ConfusionMatrix({ matrix, labels, caption }: { matrix: number[][]; labels: string[]; caption: string }) {
  return (
    <div className="overflow-x-auto">
      <table className="border-separate border-spacing-0.5 text-sm tabular-nums">
        <caption className="mb-2 text-left text-sm text-muted">{caption}</caption>
        <thead>
          <tr>
            <th scope="col" className="px-2 py-1 text-left text-xs font-medium text-muted">True ↓ / Predicted →</th>
            {labels.map((l) => (
              <th key={l} scope="col" className="px-2 py-1 text-xs font-medium text-muted">{classLabel(l)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {matrix.map((row, i) => {
            const total = row.reduce((a, b) => a + b, 0) || 1;
            return (
              <tr key={labels[i]}>
                <th scope="row" className="px-2 py-1 text-left text-xs font-medium text-muted">{classLabel(labels[i])}</th>
                {row.map((v, j) => {
                  const share = v / total;
                  return (
                    <td
                      key={labels[j]}
                      title={`True ${classLabel(labels[i])}, predicted ${classLabel(labels[j])}: ${v} (${pct(share)} of ${classLabel(labels[i])})`}
                      className={`min-w-14 rounded-lg px-2 py-1.5 text-center ${i === j ? "font-semibold" : ""}`}
                      // Shading stops at 42 % so the cell never reaches mid-grey, where the label would drop below 4.5:1.
                      style={{ background: `color-mix(in oklab, var(--chart-line) ${Math.round(share * 42)}%, var(--bg))` }}
                    >
                      {v.toLocaleString()}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** Per-class precision / recall / F1 for multi-class models. */
export function PerClassTable({ test }: { test: TestMetrics }) {
  if (!test.per_class) return null;
  // Scrolls inside its card on narrow screens instead of widening the page.
  return (
    <div className="overflow-x-auto">
    <table className="w-full text-left text-sm tabular-nums">
      <caption className="sr-only">Per-class precision, recall and F1 on the test participants</caption>
      <thead className="text-muted">
        <tr className="border-b border-line">
          <th scope="col" className="py-2 pr-4 font-medium">Class</th>
          <th scope="col" className="py-2 pr-4 text-right font-medium">Precision</th>
          <th scope="col" className="py-2 pr-4 text-right font-medium">Recall</th>
          <th scope="col" className="py-2 pr-4 text-right font-medium">F1</th>
          <th scope="col" className="py-2 text-right font-medium">Test windows</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-line">
        {Object.entries(test.per_class).map(([k, c]) => (
          <tr key={k}>
            <th scope="row" className="py-1.5 pr-4 font-normal">{classLabel(k)}</th>
            <td className="py-1.5 pr-4 text-right">{pct(c.precision)}</td>
            <td className="py-1.5 pr-4 text-right">{pct(c.recall)}</td>
            <td className="py-1.5 pr-4 text-right">{pct(c.f1)}</td>
            <td className="py-1.5 text-right">{c.support.toLocaleString()}</td>
          </tr>
        ))}
      </tbody>
    </table>
    </div>
  );
}

/** Binary (fall vs. not a fall) window metrics as a 2x2 matrix in the same layout as the multi-class one. */
export function binaryMatrix(test: TestMetrics): { matrix: number[][]; labels: string[] } | null {
  if (test.tp === undefined || test.tn === undefined || test.fp === undefined || test.fn === undefined) return null;
  return { matrix: [[test.tn, test.fp], [test.fn, test.tp]], labels: ["not a fall", "fall"] };
}

/** Horizontal share bars, one hue; values are printed beside each bar. */
export function ShareBars({ items, label }: { items: [string, number][]; label: string }) {
  const max = Math.max(...items.map(([, v]) => v), 1e-9);
  return (
    <ul className="grid gap-2 text-sm" aria-label={label}>
      {items.map(([k, v]) => (
        <li key={k} className="grid grid-cols-[minmax(8rem,12rem)_1fr_3.5rem] items-center gap-3">
          <span className="truncate">{k}</span>
          <span className="h-2.5 rounded-r bg-surface" aria-hidden>
            <span className="block h-full rounded-r bg-chart-line" style={{ width: `${(v / max) * 100}%` }} />
          </span>
          <span className="text-right tabular-nums">{pct(v, 0)}</span>
        </li>
      ))}
    </ul>
  );
}
