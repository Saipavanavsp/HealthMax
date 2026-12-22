"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardList } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { REPORT_TYPE_LABEL } from "@/components/agents/labels";
import { ResultView } from "@/components/agents/result-view";
import { RunDetail } from "@/components/agents/run-detail-view";
import { PageHeader } from "@/components/page-header";
import { NoPatients, PatientPicker, usePatientScope } from "@/components/patient-scope";
import { Button } from "@/components/ui/button";
import { Field, FormError, Select } from "@/components/ui/form";
import { Badge, EmptyState, Panel, Skeleton } from "@/components/ui/panel";
import { ApiError } from "@/lib/api-client";
import { formatDate, formatDateTime } from "@/lib/utils";
import { agentService } from "@/services/agents";
import { userService } from "@/services/users";
import type { Report, ReportType } from "@/types/agents";

const TYPES = Object.keys(REPORT_TYPE_LABEL) as ReportType[];
const DEFAULT_DAYS: Record<ReportType, number> = { daily: 1, weekly: 7, monthly: 30, activity: 7, anomaly: 14, document_research: 30, combined: 30 };
const STATUS_LABEL = { draft: "Draft", recorded: "In the patient's record", blocked: "Blocked" } as const;

export function ReportsView() {
  const scope = usePatientScope();
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const selected = search.get("report");
  const [started, setStarted] = useState<string | null>(null);
  const reports = useQuery({
    queryKey: ["agent-reports", scope.patientId],
    queryFn: () => agentService.reports(scope.isPatient ? null : scope.patientId),
    enabled: scope.ready,
  });
  const select = (id: string | null) => {
    const next = new URLSearchParams(search.toString());
    if (id) next.set("report", id); else next.delete("report");
    router.replace(`${pathname}?${next.toString()}`, { scroll: false });
  };
  if (!scope.user) return null;
  const isAdmin = scope.user.role === "admin";
  return (
    <>
      <PageHeader
        title="Reports"
        description="Daily, weekly, monthly, activity, unusual-change, document and combined reports. Each one lists its period, data sources, model versions, references and limitations, and is checked by the safety agent before you see it."
      />
      {!scope.isPatient && !isAdmin && scope.patients.length > 0 && <div className="mb-6"><PatientPicker patients={scope.patients} value={scope.patientId} /></div>}
      {scope.noPatients && !isAdmin ? <NoPatients /> : (
        <div className="grid gap-6 lg:grid-cols-[22rem_1fr] print:block">
          <div className="grid content-start gap-6 print:hidden">
            <GenerateForm patientId={scope.isPatient ? null : scope.patientId} canRecord={scope.canWrite || scope.user.role === "caregiver"} onStarted={setStarted} />
            <Panel title="Your reports">
              {reports.isLoading && <Skeleton className="h-24" />}
              {reports.data?.items.length === 0 && <EmptyState title="No reports yet">Generate one above.</EmptyState>}
              <ul className="grid gap-1">
                {reports.data?.items.map((r) => (
                  <li key={r.id}>
                    <button
                      onClick={() => { setStarted(null); select(r.id); }}
                      aria-current={r.id === selected ? "true" : undefined}
                      className="grid w-full gap-0.5 rounded-xl px-3 py-2 text-left text-sm hover:bg-surface aria-[current=true]:bg-surface"
                    >
                      <span className="flex items-center justify-between gap-2">
                        <span className="font-medium">{r.title}</span>
                        <Badge tone={r.status === "recorded" ? "ok" : "neutral"}>{STATUS_LABEL[r.status]}</Badge>
                      </span>
                      <span className="text-xs text-muted">{r.period_start ? `${formatDate(r.period_start)} to ${formatDate(r.period_end)}` : formatDateTime(r.created_at)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </Panel>
          </div>
          <div className="min-w-0">
            {started ? <RunDetail id={started} compact /> : selected ? <ReportDetail id={selected} /> : (
              <div className="card grid place-items-center gap-3 px-6 py-16 text-center">
                <ClipboardList className="size-8 text-muted" aria-hidden />
                <p className="type-title text-2xl">Generate or choose a report</p>
                <p className="max-w-md text-sm text-muted">
                  Each report lists its period, data sources, model versions and limitations, and is checked by the safety agent
                  before you see it. Adding a report to the record or sharing it always waits for a person&apos;s approval.
                </p>
              </div>
            )}
          </div>
        </div>
      )}
    </>
  );
}

function GenerateForm({ patientId, canRecord, onStarted }: { patientId: string | null; canRecord: boolean; onStarted: (id: string) => void }) {
  const qc = useQueryClient();
  const [type, setType] = useState<ReportType>("weekly");
  const [days, setDays] = useState<number>(DEFAULT_DAYS.weekly);
  const [record, setRecord] = useState(false);
  const start = useMutation({
    mutationFn: () => agentService.start({
      task: "report",
      request: `Generate a ${REPORT_TYPE_LABEL[type].toLowerCase()} report`,
      patient_id: patientId,
      options: { report_type: type, days, record_to_patient_record: record },
    }),
    onSuccess: (run) => {
      qc.setQueryData(["agent-run", run.id], run);
      onStarted(run.id);
      void qc.invalidateQueries({ queryKey: ["agent-reports"] });
      void qc.invalidateQueries({ queryKey: ["agent-runs"] });
    },
  });
  return (
    <Panel title="Generate a report">
      <form className="grid gap-4" aria-label="Generate a report" onSubmit={(e) => { e.preventDefault(); start.mutate(); }}>
        <Field id="report-type" label="Report type">
          <Select id="report-type" value={type} onChange={(e) => { const t = e.target.value as ReportType; setType(t); setDays(DEFAULT_DAYS[t]); }}>
            {TYPES.map((t) => <option key={t} value={t}>{REPORT_TYPE_LABEL[t]}</option>)}
          </Select>
        </Field>
        <Field id="report-days" label="Period">
          <Select id="report-days" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {[1, 7, 14, 30, 90].map((d) => <option key={d} value={d}>{d === 1 ? "Today" : `Last ${d} days`}</option>)}
          </Select>
        </Field>
        {canRecord && (
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-1 accent-trace" checked={record} onChange={(e) => setRecord(e.target.checked)} />
            <span>Add it to the patient&apos;s record once approved <span className="block text-muted">The care team can then see it. The patient (or you, as their professional) must approve first.</span></span>
          </label>
        )}
        <FormError message={start.error ? (start.error instanceof ApiError ? start.error.message : "The report could not be started.") : null} />
        <div><Button type="submit" loading={start.isPending}>Generate report</Button></div>
      </form>
    </Panel>
  );
}

function download(name: string, body: string, type: string) {
  const url = URL.createObjectURL(new Blob([body], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

function ReportDetail({ id }: { id: string }) {
  const q = useQuery({ queryKey: ["agent-report", id], queryFn: () => agentService.report(id) });
  const exp = useMutation({
    mutationFn: (format: "markdown" | "json") => agentService.exportReport(id, format),
    onSuccess: (e) => download(`healthmax-report-${e.report_id.slice(0, 8)}.${e.format === "markdown" ? "md" : "json"}`, e.body,
                                e.format === "markdown" ? "text/markdown" : "application/json"),
  });
  if (q.isLoading) return <Skeleton className="h-96" />;
  if (!q.data) return <FormError message="This report could not be loaded." />;
  const r = q.data;
  return (
    <div className="grid gap-6">
      <Panel
        title={r.title}
        description={`${STATUS_LABEL[r.status]}. Created ${formatDateTime(r.created_at)}${r.recorded_at ? `, added to the record ${formatDateTime(r.recorded_at)}` : ""}. Content fingerprint ${r.content_hash.slice(0, 12)}….`}
        actions={
          <div className="flex flex-wrap gap-2 print:hidden">
            <Button size="sm" variant="secondary" onClick={() => window.print()}>Print or save as PDF</Button>
            <Button size="sm" variant="secondary" loading={exp.isPending && exp.variables === "markdown"} onClick={() => exp.mutate("markdown")}>Download (Markdown)</Button>
            <Button size="sm" variant="ghost" loading={exp.isPending && exp.variables === "json"} onClick={() => exp.mutate("json")}>JSON</Button>
          </div>
        }
      >
        <p className="text-sm text-muted print:hidden">Downloads are for you. Sharing with someone else needs the patient&apos;s approval.</p>
        <FormError message={exp.error?.message ?? null} />
      </Panel>
      {r.can_share && <div className="print:hidden"><SharePanel report={r} /></div>}
      <ResultView result={r.content} draft={r.status === "draft"} />
    </div>
  );
}

function SharePanel({ report }: { report: Report }) {
  const qc = useQueryClient();
  const { user } = usePatientScope();
  const isPatient = user?.role === "patient";
  const team = useQuery({ queryKey: ["care-team"], queryFn: userService.careTeam, enabled: isPatient });
  const [recipient, setRecipient] = useState("");
  const [run, setRun] = useState<string | null>(null);
  const share = useMutation({
    mutationFn: () => agentService.start({ task: "share_report", request: "Share this report with a member of my care team",
                                           options: { report_id: report.id, recipient_id: recipient } }),
    onSuccess: (r) => { qc.setQueryData(["agent-run", r.id], r); setRun(r.id); },
  });
  const revoke = useMutation({
    mutationFn: (shareId: string) => agentService.revokeShare(report.id, shareId),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["agent-report", report.id] }),
  });
  const members = (team.data ?? []).filter((m) => m.status === "active");
  const name = (uid: string) => members.find((m) => m.member.id === uid)?.member.full_name ?? "A care-team member";
  return (
    <Panel title="Sharing" description="Shared reports are visible to the chosen person while they stay on the care team. The patient approves every share and can withdraw it.">
      {report.shares.length > 0 && (
        <ul className="mb-4 grid gap-1 text-sm">
          {report.shares.map((s) => (
            <li key={s.id} className="flex items-center justify-between gap-2">
              <span>{name(s.recipient_id)}, since {formatDateTime(s.created_at)}</span>
              {isPatient && <Button size="sm" variant="ghost" loading={revoke.isPending && revoke.variables === s.id} onClick={() => revoke.mutate(s.id)}>Withdraw</Button>}
            </li>
          ))}
        </ul>
      )}
      {isPatient ? (
        members.length === 0 ? <p className="text-sm text-muted">Add someone to your care team in Settings to share reports with them.</p> : (
          <form className="flex flex-wrap items-end gap-3" aria-label="Share the report" onSubmit={(e) => { e.preventDefault(); if (recipient) share.mutate(); }}>
            <Field id="share-recipient" label="Share with">
              <Select id="share-recipient" className="w-64" value={recipient} onChange={(e) => setRecipient(e.target.value)} required>
                <option value="">Choose a person</option>
                {members.map((m) => <option key={m.id} value={m.member.id}>{m.member.full_name}</option>)}
              </Select>
            </Field>
            <Button type="submit" variant="secondary" loading={share.isPending} disabled={!recipient}>Request to share</Button>
          </form>
        )
      ) : (
        <p className="text-sm text-muted">Only the patient can share this report or withdraw a share.</p>
      )}
      <FormError message={share.error ? (share.error instanceof ApiError ? share.error.message : "Sharing could not start.") : null} />
      {run && <div className="mt-4"><RunDetail id={run} compact /></div>}
    </Panel>
  );
}
