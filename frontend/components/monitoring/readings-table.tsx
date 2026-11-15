"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/form";
import { Badge, EmptyState, Panel, Skeleton } from "@/components/ui/panel";
import { formatValue, SOURCE_SHORT, SOURCE_TONE } from "@/lib/metrics";
import { formatDateTime } from "@/lib/utils";
import { healthService } from "@/services/health";
import type { MetricInfo } from "@/types/health";

export function ReadingsTable({
  scope,
  metric,
  canWrite,
  userId,
  isPatient,
}: {
  scope: { patientId: string | null };
  metric: MetricInfo;
  canWrite: boolean;
  userId: string;
  isPatient: boolean;
}) {
  const qc = useQueryClient();
  const [page, setPage] = useState(1);
  const { data, isLoading, error } = useQuery({
    queryKey: ["measurements", scope.patientId, metric.type, page],
    queryFn: () => healthService.measurements({ ...scope, metric: metric.type, page, pageSize: 15 }),
    placeholderData: keepPreviousData,
  });
  const remove = useMutation({
    mutationFn: healthService.remove,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["measurements"] });
      void qc.invalidateQueries({ queryKey: ["trend"] });
      void qc.invalidateQueries({ queryKey: ["overview"] });
    },
  });
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <Panel title={`${metric.label} readings`} description={data ? `${data.total.toLocaleString()} in total, newest first.` : undefined}>
      {isLoading && <Skeleton className="h-48" />}
      {error && <FormError message="Readings could not be loaded." />}
      {remove.error && <FormError message={remove.error.message} />}
      {data && data.items.length === 0 && <EmptyState title="No readings recorded for this measurement" />}
      {data && data.items.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-muted">
              <tr className="border-b border-line">
                <th className="py-2 pr-4 font-medium">Time</th>
                <th className="py-2 pr-4 text-right font-medium">Value</th>
                <th className="py-2 pr-4 font-medium">Source</th>
                <th className="py-2 font-medium"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {data.items.map((r) => {
                const deletable = canWrite && (isPatient || r.recorded_by_id === userId);
                return (
                  <tr key={r.id}>
                    <td className="py-2 pr-4 whitespace-nowrap">
                      {formatDateTime(r.measured_at)}
                      {r.notes && <span className="block max-w-xs truncate text-xs text-muted" title={r.notes}>{r.notes}</span>}
                    </td>
                    <td className="py-2 pr-4 text-right tabular-nums whitespace-nowrap">
                      {formatValue(r.value, metric)} <span className="text-muted">{r.unit}</span>
                    </td>
                    <td className="py-2 pr-4">
                      <span title={r.source_label}>
                        <Badge tone={SOURCE_TONE[r.source]}>{SOURCE_SHORT[r.source]}</Badge>
                      </span>
                      {r.device_id && <span className="ml-2 text-xs text-muted">{r.device_id}</span>}
                    </td>
                    <td className="py-2 text-right">
                      {deletable && (
                        <Button
                          size="sm"
                          variant="ghost"
                          aria-label={`Delete reading from ${formatDateTime(r.measured_at)}`}
                          loading={remove.isPending && remove.variables === r.id}
                          onClick={() => remove.mutate(r.id)}
                        >
                          Delete
                        </Button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {data && pages > 1 && (
        <div className="mt-4 flex items-center gap-3 text-sm">
          <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Newer</Button>
          <span className="text-muted">Page {page} of {pages}</span>
          <Button variant="secondary" size="sm" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>Older</Button>
        </div>
      )}
    </Panel>
  );
}
