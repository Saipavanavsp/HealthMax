"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, BookOpen, ExternalLink, Loader2, ScanText, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { RelevanceLine } from "@/components/documents/search-view";
import { PageHeader } from "@/components/page-header";
import { PatientPicker, usePatientScope } from "@/components/patient-scope";
import { Button } from "@/components/ui/button";
import { FormError, Select } from "@/components/ui/form";
import { Badge, EmptyState, Panel } from "@/components/ui/panel";
import { ApiError } from "@/lib/api-client";
import { formatDateTime } from "@/lib/utils";
import { documentService } from "@/services/documents";
import { CATEGORY_LABEL, type RagAnswer, type RagSource, type RagTask } from "@/types/documents";

const MODE_LABEL: Record<RagAnswer["mode"], { text: string; tone: "ok" | "neutral" | "warn" }> = {
  generated: { text: "Answer with explanation", tone: "ok" },
  extractive: { text: "Quotes only", tone: "neutral" },
  insufficient_evidence: { text: "Not enough evidence", tone: "warn" },
};
const TASK_LABEL: Record<RagTask, string> = { answer: "Ask a question", summary: "Summarise documents", compare: "Compare documents" };

export function KnowledgeView() {
  const scope = usePatientScope();
  const qc = useQueryClient();
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const docFilter = search.get("doc");
  const [question, setQuestion] = useState("");
  const [where, setWhere] = useState<"all" | "library" | "patient">("all");
  const [task, setTask] = useState<RagTask>("answer");
  const [chosen, setChosen] = useState<string[]>(docFilter ? [docFilter] : []);
  const [model, setModel] = useState<string>("");
  const [thread, setThread] = useState<RagAnswer[]>([]);
  const conversationId = thread.at(-1)?.conversation_id ?? null;
  const options = useQuery({ queryKey: ["rag-options"], queryFn: documentService.options, staleTime: 10 * 60_000 });
  const docs = useQuery({
    queryKey: ["documents", "completed", scope.patientId],
    queryFn: () => documentService.list({ scope: "all", patientId: scope.patientId, status: "completed" }),
    enabled: scope.ready,
  });
  const history = useQuery({ queryKey: ["rag-history"], queryFn: () => documentService.history() });

  const ask = useMutation({
    mutationFn: () =>
      documentService.ask({
        question: question.trim() || (task === "summary" ? "Summarise the main points" : question),
        scope: where,
        patient_id: scope.isPatient ? null : scope.patientId,
        document_ids: chosen.length ? chosen : undefined,
        task,
        conversation_id: task === "answer" ? conversationId : null,
        model: model || null,
      }),
    onSuccess: (a) => {
      setThread((t) => (a.conversation_id && a.conversation_id === conversationId ? [...t, a] : [a]));
      setQuestion("");
      void qc.invalidateQueries({ queryKey: ["rag-history"] });
    },
  });
  if (!scope.user) return null;
  const isAdmin = scope.user.role === "admin";
  const needDocs = (task === "summary" && chosen.length < 1) || (task === "compare" && chosen.length < 2);
  const canAsk = task === "summary" ? !needDocs : question.trim().length >= 3 && !needDocs;

  async function openConversation(id: string, convId: string | null) {
    if (!convId) return setThread([await documentService.answer(id)]);
    const items = (await documentService.history(convId)).items;
    setThread(await Promise.all(items.map((i) => documentService.answer(i.id))));
  }

  return (
    <>
      <PageHeader
        title="Ask your documents"
        description="Answers are built only from the documents you can access. Each statement links to the page it came from, and statements that can't be checked against a document are removed."
      />
      <div className="grid gap-6 lg:grid-cols-[1fr_18rem]">
        <div className="grid content-start gap-6">
          {thread.map((a) => <AnswerView key={a.id} a={a} />)}
          <Panel title={thread.length && task === "answer" ? "Ask a follow-up" : undefined}>
            <form className="grid gap-3" aria-label="Ask a question" onSubmit={(e) => { e.preventDefault(); if (canAsk) ask.mutate(); }}>
              <div role="radiogroup" aria-label="What to do" className="flex w-fit flex-wrap rounded-xl border border-line p-0.5">
                {(Object.keys(TASK_LABEL) as RagTask[]).map((t) => (
                  <button key={t} type="button" role="radio" aria-checked={task === t} onClick={() => setTask(t)}
                          className={`h-8 rounded-lg px-3 text-sm ${task === t ? "bg-brand font-semibold text-brand-fg" : "text-muted hover:text-fg"}`}>
                    {TASK_LABEL[t]}
                  </button>
                ))}
              </div>
              <label htmlFor="question" className="text-sm font-medium">
                {task === "answer" ? (thread.length ? "Your follow-up question" : "Your question") : task === "summary" ? "What to focus on (optional)" : "What to compare"}
              </label>
              <textarea id="question" rows={3} maxLength={1000} value={question} onChange={(e) => setQuestion(e.target.value)}
                        placeholder={task === "compare" ? "For example: what do they say about sleep?" : "For example: what does my discharge letter say about follow-up appointments?"}
                        className="w-full rounded-xl border border-line bg-bg px-3 py-2 text-sm text-fg placeholder:text-muted" />
              {(task !== "answer" || chosen.length > 0) && (
                <fieldset className="grid gap-1 text-sm">
                  <legend className="mb-1 font-medium">
                    Documents {task === "compare" ? "(choose two or more)" : task === "summary" ? "(choose one or more)" : "(only these)"}
                  </legend>
                  <div className="grid max-h-40 gap-1 overflow-auto rounded-xl border border-line p-2">
                    {docs.data?.items.map((d) => (
                      <label key={d.id} className="flex items-center gap-2">
                        <input type="checkbox" className="accent-trace" checked={chosen.includes(d.id)}
                               onChange={(e) => setChosen((c) => (e.target.checked ? [...c, d.id] : c.filter((x) => x !== d.id)))} />
                        {d.title}
                      </label>
                    ))}
                    {docs.data?.items.length === 0 && <span className="text-muted">No processed documents yet.</span>}
                  </div>
                </fieldset>
              )}
              <div className="flex flex-wrap items-end gap-3">
                {!isAdmin && task === "answer" && (
                  <label className="grid gap-1.5 text-sm font-medium">
                    Search
                    <Select className="w-60" value={where} onChange={(e) => setWhere(e.target.value as typeof where)} disabled={chosen.length > 0}>
                      <option value="all">{scope.isPatient ? "My records and the library" : "Patient records and the library"}</option>
                      <option value="library">Reference library only</option>
                      <option value="patient">{scope.isPatient ? "My records only" : "Patient records only"}</option>
                    </Select>
                  </label>
                )}
                {options.data && options.data.answer_models.length > 1 && (
                  <label className="grid gap-1.5 text-sm font-medium">
                    Answer model
                    <Select className="w-48" value={model} onChange={(e) => setModel(e.target.value)}>
                      {options.data.answer_models.map((m) => <option key={m} value={m === options.data!.default_model ? "" : m}>{m}{m === options.data!.default_model ? " (default)" : ""}</option>)}
                    </Select>
                  </label>
                )}
                {!scope.isPatient && !isAdmin && scope.patients.length > 0 && <PatientPicker patients={scope.patients} value={scope.patientId} />}
                <Button type="submit" loading={ask.isPending} disabled={!canAsk}>{task === "answer" ? "Ask" : task === "summary" ? "Summarise" : "Compare"}</Button>
                {thread.length > 0 && <Button type="button" variant="ghost" onClick={() => setThread([])}>New conversation</Button>}
              </div>
              {docFilter && (
                <p className="flex flex-wrap items-center gap-2 text-sm">
                  Started from one document.
                  <button type="button" className="text-trace hover:underline" onClick={() => { setChosen([]); router.replace(pathname); }}>Search everything</button>
                </p>
              )}
              {ask.isPending && (
                <p role="status" className="flex items-center gap-2 text-sm text-muted">
                  <Loader2 className="size-4 animate-spin" aria-hidden /> Searching documents and checking every citation. The first answer can take up to a minute while the local model loads.
                </p>
              )}
              <FormError message={ask.error ? (ask.error instanceof ApiError ? ask.error.message : "The question could not be answered.") : null} />
            </form>
          </Panel>
          {thread.length === 0 && !ask.isPending && <EmptyState title="Ask a question to see a cited answer" />}
        </div>
        <Panel title="Previous questions">
          {history.data && history.data.items.length === 0 && <p className="text-sm text-muted">None yet.</p>}
          <ul className="grid gap-1">
            {history.data?.items.map((h) => (
              <li key={h.id}>
                <button className="w-full rounded-lg px-2 py-1.5 text-left text-sm hover:bg-surface" onClick={() => void openConversation(h.id, h.conversation_id)}>
                  <span className="line-clamp-2">{h.question}</span>
                  <span className="block text-xs text-muted">{h.task !== "answer" ? `${TASK_LABEL[h.task]}, ` : ""}{formatDateTime(h.created_at)}</span>
                </button>
              </li>
            ))}
          </ul>
        </Panel>
      </div>
    </>
  );
}

function SourceCard({ s, open, onToggle, prefix }: { s: RagSource; open: boolean; onToggle: () => void; prefix: string }) {
  return (
    <li id={`${prefix}-source-${s.id}`} className="scroll-mt-6 rounded-xl border border-line p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <p className="flex items-start gap-2 font-medium">
          <span className="rounded-lg bg-surface px-1.5 text-sm tabular-nums">{s.id}</span>
          <Link href={s.viewer_url} className="inline-flex items-center gap-1 text-trace hover:underline">
            {s.document_title}, page {s.page}{s.kind === "table" ? " (table)" : ""} <ExternalLink className="size-3.5" aria-hidden />
          </Link>
        </p>
        <span className="flex flex-wrap gap-2">
          {s.page_verified && <Badge tone="ok">Page verified</Badge>}
          {s.extraction_method === "ocr" && <Badge tone="warn"><ScanText className="mr-1 size-3.5" aria-hidden />OCR</Badge>}
          <Badge tone="neutral">{CATEGORY_LABEL[s.category]}</Badge>
          <Badge tone={s.visibility === "private" ? "trace" : "neutral"}>{s.visibility === "private" ? "Personal record" : "Library"}</Badge>
        </span>
      </div>
      {s.section_heading && <p className="mt-1 text-xs text-muted">Section: {s.section_heading}</p>}
      {s.source_note && <p className="mt-1 text-xs text-muted">{s.source_note}</p>}
      {s.injection_suspected && (
        <p className="mt-2 flex items-center gap-1 text-xs text-warn"><ShieldAlert className="size-3.5" aria-hidden /> This passage contains text that looks like instructions to an AI. It was treated as data only.</p>
      )}
      <blockquote className="mt-3 border-l-2 border-trace pl-3 text-sm whitespace-pre-line">{s.quote}</blockquote>
      <button className="mt-2 text-sm font-medium text-trace hover:underline" onClick={onToggle} aria-expanded={open}>
        {open ? "Hide full passage" : "Show full passage"}
      </button>
      {open && <p className="mt-2 rounded-lg bg-surface p-3 text-sm whitespace-pre-line">{s.text}</p>}
      <p className="mt-2 text-xs text-muted">Relevance: <RelevanceLine r={s.relevance} /></p>
    </li>
  );
}

export function AnswerView({ a }: { a: RagAnswer }) {
  const [openSources, setOpenSources] = useState<Set<string>>(new Set());
  const prefix = a.id.slice(0, 8);
  const toggle = (id: string) => setOpenSources((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const jump = (id: string) => { setOpenSources((s) => new Set(s).add(id)); document.getElementById(`${prefix}-source-${id}`)?.scrollIntoView({ behavior: "smooth", block: "start" }); };
  const mode = MODE_LABEL[a.mode];

  return (
    <div className="grid gap-6">
      {a.urgent_notice && (
        <div role="alert" className="flex gap-3 rounded-xl border border-danger/50 bg-danger/10 px-4 py-3 text-sm">
          <AlertTriangle className="mt-0.5 size-5 shrink-0 text-danger" aria-hidden />
          <p className="font-medium">{a.urgent_notice}</p>
        </div>
      )}
      <Panel title={a.question} description={a.task && a.task !== "answer" ? TASK_LABEL[a.task] : undefined} actions={<Badge tone={mode.tone}>{mode.text}</Badge>}>
        {a.mode === "insufficient_evidence" ? (
          <div className="grid gap-2 text-sm">
            <p className="font-medium">{a.message ?? "The uploaded documents do not contain enough information to answer this question reliably."}</p>
            <p className="text-muted">Nothing is shown rather than a guess. Try rephrasing, searching more documents, or ask a clinician.</p>
          </div>
        ) : (
          <div className="grid gap-5">
            {a.coverage === "partly" && <p className="text-sm text-warn">The documents answer this question only in part.</p>}
            <section aria-label="From the documents">
              <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold"><BookOpen className="size-4" aria-hidden /> From the documents</h3>
              <ul className="grid gap-2">
                {a.facts.map((f, i) => (
                  <li key={i} className="text-sm leading-relaxed">
                    {f.text}{" "}
                    {f.citations.map((c) => (
                      <button key={c} onClick={() => jump(c)} className="mx-0.5 rounded-lg bg-surface px-1.5 text-xs font-semibold text-trace hover:underline" aria-label={`Show source ${c}`}>
                        {c}
                      </button>
                    ))}
                  </li>
                ))}
              </ul>
            </section>
            {a.explanation && (
              <section aria-label="Explanation" className="rounded-xl border border-line bg-surface px-4 py-3">
                <h3 className="mb-1 text-sm font-semibold">Explanation <span className="font-normal text-muted">(AI-generated interpretation, may simplify)</span></h3>
                <p className="text-sm leading-relaxed">{a.explanation}</p>
              </section>
            )}
            {a.explanation_note && <p className="text-sm text-muted">{a.explanation_note}</p>}
          </div>
        )}
        {a.unsupported_removed.length > 0 && (
          <details className="mt-4 text-sm">
            <summary className="cursor-pointer text-muted">
              {a.unsupported_removed.length} {a.unsupported_removed.length === 1 ? "statement was" : "statements were"} removed because {a.unsupported_removed.length === 1 ? "it" : "they"} could not be checked against the documents
            </summary>
            <ul className="mt-2 grid gap-1 text-muted">
              {a.unsupported_removed.map((r, i) => <li key={i}><s>{r.text}</s> ({r.reason})</li>)}
            </ul>
          </details>
        )}
        <p className="mt-4 text-xs text-muted">
          {a.model ? `Written by ${a.model.name} (${a.model.external ? "external service" : "runs on HealthMax"})` : "No AI text generation"}; {a.retrieval_method ?? "semantic"} search with {a.embedding_model}; {(a.latency_ms / 1000).toFixed(1)} s.
        </p>
        <p className="mt-1 text-xs text-muted">{a.notice}</p>
      </Panel>
      {a.sources.length > 0 && (
        <Panel title="Sources" description="The passages this answer relies on, with the exact sentence quoted. Open a source to see it highlighted on its page.">
          <ul className="grid gap-3">
            {a.sources.map((s) => <SourceCard key={s.id} s={s} prefix={prefix} open={openSources.has(s.id)} onToggle={() => toggle(s.id)} />)}
          </ul>
          <p className="mt-3 text-xs text-muted">{a.score_note}</p>
        </Panel>
      )}
    </div>
  );
}
