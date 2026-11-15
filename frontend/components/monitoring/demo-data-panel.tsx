"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { FormError, FormSuccess, Select } from "@/components/ui/form";
import { Panel } from "@/components/ui/panel";
import { ApiError } from "@/lib/api-client";
import { formatDate } from "@/lib/utils";
import { healthService } from "@/services/health";

export function DemoDataPanel() {
  const qc = useQueryClient();
  const [days, setDays] = useState(30);
  const refresh = () => {
    for (const k of ["measurements", "trend", "overview", "dashboard"]) void qc.invalidateQueries({ queryKey: [k] });
  };
  const generate = useMutation({ mutationFn: () => healthService.simulate(days), onSuccess: refresh });
  const clear = useMutation({ mutationFn: healthService.deleteSimulated, onSuccess: refresh });
  const err = generate.error ?? clear.error;

  return (
    <Panel
      title="Simulated demonstration data"
      description="Fill your account with clearly labelled synthetic readings to explore the charts. Real readings are never changed."
    >
      <div className="grid gap-4">
        <FormError message={err ? (err instanceof ApiError ? err.message : "That did not work. Try again.") : null} />
        {generate.data && (
          <FormSuccess
            message={`Created ${generate.data.created.toLocaleString()} simulated readings from ${formatDate(generate.data.period_start)} to ${formatDate(generate.data.period_end)}.${
              generate.data.injected_episode_start
                ? ` A raised heart-rate period was added from ${formatDate(generate.data.injected_episode_start)} to ${formatDate(generate.data.injected_episode_end)} for anomaly-detection demos.`
                : ""
            }`}
          />
        )}
        <FormSuccess message={clear.data?.message} />
        <div className="flex flex-wrap items-end gap-3">
          <label className="grid gap-1.5 text-sm font-medium">
            Period
            <Select className="w-40" value={days} onChange={(e) => setDays(Number(e.target.value))}>
              <option value={14}>14 days</option>
              <option value={30}>30 days</option>
              <option value={90}>90 days</option>
            </Select>
          </label>
          <Button variant="secondary" loading={generate.isPending} onClick={() => generate.mutate()}>
            Generate simulated data
          </Button>
          <Button variant="ghost" loading={clear.isPending} onClick={() => clear.mutate()}>
            Remove simulated data
          </Button>
        </div>
        <p className="text-xs text-muted">Generating again replaces earlier simulated data.</p>
      </div>
    </Panel>
  );
}
