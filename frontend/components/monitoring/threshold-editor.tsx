"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, FormError, FormSuccess, Input } from "@/components/ui/form";
import { Badge, Panel } from "@/components/ui/panel";
import { ApiError } from "@/lib/api-client";
import { formatValue } from "@/lib/metrics";
import { healthService } from "@/services/health";
import type { MetricInfo, Threshold } from "@/types/health";

export function ThresholdEditor({
  scope,
  metric,
  canWrite,
}: {
  scope: { patientId: string | null };
  metric: MetricInfo;
  canWrite: boolean;
}) {
  const { data } = useQuery({
    queryKey: ["thresholds", scope.patientId],
    queryFn: () => healthService.thresholds(scope.patientId),
  });
  const current = data?.find((t) => t.metric_type === metric.type);
  return (
    <Panel
      title="Highlight thresholds"
      description="Readings outside these values are counted and marked. They are reminders to look, not medical limits; agree them with a clinician."
    >
      {current && (
        <ThresholdForm key={`${metric.type}-${current.low}-${current.high}`} scope={scope} metric={metric} current={current} canWrite={canWrite} />
      )}
    </Panel>
  );
}

function ThresholdForm({
  scope,
  metric,
  current,
  canWrite,
}: {
  scope: { patientId: string | null };
  metric: MetricInfo;
  current: Threshold;
  canWrite: boolean;
}) {
  const qc = useQueryClient();
  const [low, setLow] = useState(current.low?.toString() ?? "");
  const [high, setHigh] = useState(current.high?.toString() ?? "");
  const [error, setError] = useState<string | null>(null);
  const refresh = () => {
    for (const k of ["thresholds", "trend", "overview"]) void qc.invalidateQueries({ queryKey: [k] });
  };
  const save = useMutation({
    mutationFn: () =>
      healthService.setThreshold(
        { metric_type: metric.type, low: low === "" ? null : Number(low), high: high === "" ? null : Number(high) },
        scope.patientId,
      ),
    onSuccess: refresh,
    onError: (err) => setError(err instanceof ApiError ? err.message : "Thresholds could not be saved."),
  });
  const reset = useMutation({ mutationFn: () => healthService.resetThreshold(metric.type, scope.patientId), onSuccess: refresh });

  if (!canWrite) {
    return (
      <p className="text-sm">
        {metric.label}: low {current.low === null ? "not set" : `${formatValue(current.low, metric)} ${metric.unit}`}, high{" "}
        {current.high === null ? "not set" : `${formatValue(current.high, metric)} ${metric.unit}`}.
      </p>
    );
  }

  return (
    <form
      className="grid gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        save.mutate();
      }}
      aria-label="Highlight thresholds"
    >
      <p className="flex items-center gap-2 text-sm">
        {metric.label}
        <Badge tone={current.is_default ? "neutral" : "trace"}>{current.is_default ? "Default values" : "Custom"}</Badge>
      </p>
      <FormError message={error} />
      <FormSuccess message={save.isSuccess ? "Thresholds saved." : null} />
      <div className="grid grid-cols-2 gap-3">
        <Field id="thr-low" label={`Low (${metric.unit})`}>
          <Input id="thr-low" inputMode="decimal" value={low} onChange={(e) => setLow(e.target.value)} placeholder="None" />
        </Field>
        <Field id="thr-high" label={`High (${metric.unit})`}>
          <Input id="thr-high" inputMode="decimal" value={high} onChange={(e) => setHigh(e.target.value)} placeholder="None" />
        </Field>
      </div>
      <div className="flex gap-2">
        <Button type="submit" variant="secondary" loading={save.isPending}>Save thresholds</Button>
        {!current.is_default && (
          <Button type="button" variant="ghost" loading={reset.isPending} onClick={() => reset.mutate()}>
            Use defaults
          </Button>
        )}
      </div>
    </form>
  );
}
