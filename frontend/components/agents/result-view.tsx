"use client";

import { AlertTriangle, Check } from "lucide-react";
import Link from "next/link";
import { REPORT_TYPE_LABEL } from "@/components/agents/labels";
import { Badge, Panel } from "@/components/ui/panel";
import { formatDateTime } from "@/lib/utils";
import type { AgentResult, DocumentAnswer, ReportSection, SafetyVerdict } from "@/types/agents";

function RefChip({ id }: { id: string }) {
  return <a href={`#ref-${id}`} className="ml-1 rounded-lg border border-line px-1 text-xs font-medium text-trace hover:bg-surface">{id}</a>;
}

function DocumentAnswerView({ a }: { a: DocumentAnswer }) {
  if (a.mode === "insufficient_evidence") return <p className="text-sm">{a.message}</p>;
  return (
    <div className="grid gap-2 text-sm">
      <ul className="grid gap-1.5">
        {a.facts.map((f) => (
          <li key={f.text} className="max-w-prose">{f.text}{f.citations.map((c) => <RefChip key={c} id={c} />)}</li>
        ))}
      </ul>
      {a.explanation && <p className="max-w-prose text-muted">{a.explanation}</p>}
      <ul className="grid gap-1 text-xs text-muted">
        {a.sources.map((s) => (
          <li key={s.id} id={`ref-${s.id}`} className="scroll-mt-20">
            <span className="font-medium text-fg">{s.id}</span> {s.document_title}, page {s.page}
            {s.page_verified ? "" : " (page not verified)"}{s.extraction_method === "ocr" ? ", read by OCR" : ""}:{" "}
            <q>{s.quote}</q>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Section({ s }: { s: ReportSection }) {
  const status = { ok: null, skipped: "Skipped", unavailable: "Not available", insufficient_evidence: "Not enough data" }[s.status];
  return (
    <section aria-labelledby={`sec-${s.id}`}>
      <h3 id={`sec-${s.id}`} className="flex items-center gap-2 text-sm font-semibold">
        {s.title}
        {status && <Badge tone="warn">{status}</Badge>}
      </h3>
      {s.note && <p className="mt-1 text-sm text-muted">{s.note}</p>}
      {s.answer ? (
        <div className="mt-2"><DocumentAnswerView a={s.answer} /></div>
      ) : (
        <ul className="mt-2 grid gap-1.5 text-sm">
          {s.items.map((i) => (
            <li key={i.ref} className="max-w-prose">
              {i.text}
              <RefChip id={i.ref} />
              {i.certainty === "uncertain" && <span className="ml-1"><Badge>Hedged in the source</Badge></span>}
              {i.verification_status === "pending_review" && <span className="ml-1"><Badge tone="warn">Needs human review</Badge></span>}
            </li>
          ))}
        </ul>
      )}
      {s.conflicts && s.conflicts.length > 0 && (
        <div className="mt-3 rounded-xl border border-warn/40 bg-warn/5 px-3 py-2 text-sm">
          <p className="font-medium">The sources do not fully agree</p>
          {s.conflicts.map((c, i) => (
            <p key={i} className="mt-1 text-muted">
              {c.a.title} (p. {c.a.page}): <q>{c.a.quote}</q> — {c.b.title} (p. {c.b.page}): <q>{c.b.quote}</q>
            </p>
          ))}
        </div>
      )}
      {s.notes && s.notes.length > 0 && <ul className="mt-2 grid gap-1 text-xs text-muted">{s.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
    </section>
  );
}

export function ResultView({ result, draft }: { result: AgentResult; draft: boolean }) {
  if (result.kind === "urgent") {
    return (
      <section role="alert" className="rounded-2xl border border-danger/50 bg-danger/10 px-5 py-4">
        <h2 className="flex items-center gap-2 text-base font-semibold"><AlertTriangle className="size-5 text-danger" aria-hidden /> {result.title}</h2>
        <p className="mt-2 text-sm">{result.urgent_notice}</p>
      </section>
    );
  }
  if (result.kind === "out_of_scope") {
    return <Panel title={result.title}><p className="max-w-prose text-sm">{result.message}</p></Panel>;
  }
  const provenance = Object.values(result.provenance ?? {});
  const period = result.period?.start ? `${result.period.start} to ${result.period.end}. ` : "";
  return (
    <Panel
      title={result.title}
      description={`${result.report_type ? `${REPORT_TYPE_LABEL[result.report_type]} report. ` : ""}${period}Generated ${formatDateTime(result.generated_at)}.`}
      actions={draft ? <Badge tone="warn">Draft, not released</Badge> : result.review ? <Badge tone="ok">Approved by a person</Badge> : undefined}
    >
      {result.urgent_notice && <p role="alert" className="mb-4 rounded-xl border border-danger/40 bg-danger/10 px-3 py-2 text-sm">{result.urgent_notice}</p>}
      {result.notices.length > 0 && (
        <ul className="mb-4 grid gap-1 text-sm">
          {result.notices.map((n) => <li key={n} className="rounded-xl border border-line bg-surface px-3 py-2">{n}</li>)}
        </ul>
      )}
      {result.shared_report && (
        <p className="mb-4 text-sm">
          Report to share: <Link className="font-medium text-trace hover:underline" href={`/reports?report=${result.shared_report.report_id}`}>{result.shared_report.title}</Link>{" "}
          <span className="text-muted">(content fingerprint {result.shared_report.content_hash.slice(0, 12)}…)</span>
        </p>
      )}
      {result.narrative && (
        <div className="mb-5">
          <p className="max-w-prose">{result.narrative.text}</p>
          <p className="mt-1 text-xs text-muted">AI-written overview ({result.narrative.generated_by.model}), checked sentence by sentence by the safety agent. The facts below are the source.</p>
        </div>
      )}
      <div className="grid gap-5">
        {result.sections.map((s) => <Section key={s.id} s={s} />)}
        {result.missing_information.length > 0 && (
          <section>
            <h3 className="text-sm font-semibold">Missing information</h3>
            <ul className="mt-2 list-inside list-disc text-sm">{result.missing_information.map((t) => <li key={t}>{t}</li>)}</ul>
          </section>
        )}
        {result.since_last && result.since_last.length > 0 && (
          <section>
            <h3 className="text-sm font-semibold">Since the last summary</h3>
            <ul className="mt-2 grid gap-1 text-sm">{result.since_last.map((t) => <li key={t}>{t}</li>)}</ul>
            <p className="mt-1 text-xs text-muted">Kept because the patient allows AI memory; turning memory off in Settings removes it.</p>
          </section>
        )}
        {result.next_steps.length > 0 && (
          <section>
            <h3 className="text-sm font-semibold">Suggested next steps for a person</h3>
            <ul className="mt-2 list-inside list-disc text-sm">{result.next_steps.map((t) => <li key={t}>{t}</li>)}</ul>
          </section>
        )}
        {provenance.length > 0 && (
          <section>
            <h3 className="text-sm font-semibold">Models used</h3>
            <div className="mt-2 overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-muted">
                  <tr className="border-b border-line">
                    <th scope="col" className="py-2 pr-4 font-medium">Model</th>
                    <th scope="col" className="py-2 pr-4 font-medium">Version</th>
                    <th scope="col" className="py-2 pr-4 font-medium">Evaluated on</th>
                    <th scope="col" className="py-2 font-medium">Real-world validation</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {provenance.map((p) => (
                    <tr key={p.model}>
                      <th scope="row" className="py-1.5 pr-4 font-normal">{p.task ?? p.model}</th>
                      <td className="py-1.5 pr-4">{p.available ? p.version : "Not installed"}</td>
                      <td className="py-1.5 pr-4">
                        {p.evaluation ? (
                          <Badge tone={p.evaluation.data_kind === "synthetic" ? "warn" : "trace"}>
                            {p.evaluation.data_kind === "synthetic" ? "Synthetic data" : p.evaluation.data_kind === "public_research_dataset" ? "Public research data" : p.evaluation.data_kind}
                          </Badge>
                        ) : "–"}
                      </td>
                      <td className="py-1.5">{p.available ? p.real_world_validation : "–"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {provenance.map((p) => p.evaluation?.warning && <p key={p.model} className="mt-2 text-xs text-warn">{p.evaluation.warning}</p>)}
            <p className="mt-2 text-xs"><Link href="/models/evaluation" className="font-medium text-trace hover:underline">How each model was evaluated</Link></p>
          </section>
        )}
        {result.data_sources.length > 0 && (
          <section>
            <h3 className="text-sm font-semibold">Data sources</h3>
            <ul className="mt-2 grid gap-1 text-sm text-muted">{result.data_sources.map((d) => <li key={d}>{d}</li>)}</ul>
          </section>
        )}
        {result.references.length > 0 && (
          <section>
            <h3 className="text-sm font-semibold">References</h3>
            <ol className="mt-2 grid gap-1 text-sm">
              {result.references.map((r) => (
                <li key={`${r.ref}-${r.description}`} id={`ref-${r.ref}`} className="scroll-mt-20">
                  <span className="mr-2 font-medium">{r.ref}</span>
                  {r.url ? <a href={r.url} target="_blank" rel="noreferrer noopener" className="text-trace hover:underline">{r.description}</a> : r.description}
                </li>
              ))}
            </ol>
          </section>
        )}
        {result.limitations.length > 0 && (
          <details className="text-sm">
            <summary className="cursor-pointer font-medium">Limitations</summary>
            <ul className="mt-2 list-inside list-disc text-muted">{result.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
          </details>
        )}
      </div>
      <p className="mt-5 text-xs text-muted">{result.disclaimer}</p>
    </Panel>
  );
}

const CHECK_LABEL: Record<string, string> = {
  required_fields: "Required report fields",
  cross_patient_data: "Only this patient's data",
  urgent_risk_language: "Urgent-risk language",
  unsupported_medical_claims: "Unsupported medical claims",
  unsafe_recommendations: "Medication or treatment recommendations",
  grounded_numbers: "Numbers match the data",
  citation_verification: "Citations and pages verified",
  model_provenance: "Model versions named",
  fall_event_wording: "Fall-like events not called falls",
  template_text: "Template text",
  disclosures: "Missing data and conflicts disclosed",
  llm_review: "Second review by the language model",
  human_approval: "Human approval",
};

const CHECK_STATUS: Record<string, string> = {
  passed: "passed", changed: "changed", flagged: "found", failed: "failed", required: "required",
  not_required: "not required", ok: "done", not_run: "not run", unavailable: "unavailable", unparsed: "inconclusive",
};

export function SafetyPanel({ safety }: { safety: SafetyVerdict }) {
  const desc = {
    passed: "Every check passed.",
    passed_with_changes: `${safety.removed.length} ${safety.removed.length === 1 ? "statement was" : "statements were"} removed or notices added before release.`,
    retry: "The result is being regenerated.",
    rejected: "The safety agent rejected this result, so nothing was released.",
  }[safety.verdict];
  return (
    <Panel title="Safety and validation" description={desc}>
      {safety.blocking.length > 0 && (
        <p role="alert" className="mb-3 rounded-xl border border-danger/40 bg-danger/10 px-3 py-2 text-sm">
          Blocked: {safety.blocking.map((b) => b.replace(/_/g, " ")).join(", ")}.
        </p>
      )}
      <ul className="grid gap-1.5 text-sm sm:grid-cols-2">
        {safety.checks.map((c) => {
          const good = ["passed", "not_required", "ok", "not_run"].includes(c.status);
          return (
            <li key={c.name} className="flex items-center gap-2">
              {good ? <Check className="size-4 text-trace" aria-hidden /> : <AlertTriangle className={c.status === "failed" ? "size-4 text-danger" : "size-4 text-warn"} aria-hidden />}
              <span>
                {CHECK_LABEL[c.name] ?? c.name}:{" "}
                <span className="text-muted">{c.status === "changed" && c.removed !== undefined ? `${c.removed} removed` : CHECK_STATUS[c.status] ?? c.status}</span>
              </span>
            </li>
          );
        })}
      </ul>
      {safety.removed.length > 0 && (
        <details className="mt-4 text-sm">
          <summary className="cursor-pointer font-medium">What was removed and why</summary>
          <ul className="mt-2 grid gap-2">
            {safety.removed.map((r, i) => (
              <li key={i} className="rounded-xl border border-line px-3 py-2">
                <p className="line-through decoration-muted">{r.text}</p>
                <p className="mt-1 text-xs text-muted">{r.reason}</p>
              </li>
            ))}
          </ul>
        </details>
      )}
    </Panel>
  );
}
