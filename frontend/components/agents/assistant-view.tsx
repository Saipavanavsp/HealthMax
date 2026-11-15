"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Send } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { RunDetail } from "@/components/agents/run-detail-view";
import { PageHeader } from "@/components/page-header";
import { NoPatients, PatientPicker, usePatientScope } from "@/components/patient-scope";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/form";
import { EmptyState, Skeleton } from "@/components/ui/panel";
import { ApiError } from "@/lib/api-client";
import { agentService } from "@/services/agents";
import { documentService } from "@/services/documents";

const EXAMPLES = [
  "How has my heart rate been this week?",
  "Generate my weekly report",
  "Were there any fall-like events recently?",
  "What does my discharge letter say about follow-up?",
  "Is there research evidence on sleep and blood pressure?",
];

export function AssistantView() {
  const scope = usePatientScope();
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const qc = useQueryClient();
  const conversationId = search.get("conversation");
  const [text, setText] = useState(() => search.get("q") ?? "");
  const [docIds, setDocIds] = useState<string[]>(() => (search.get("document") ? [search.get("document") as string] : []));
  const end = useRef<HTMLDivElement>(null);
  const turns = useQuery({
    queryKey: ["agent-runs", "conversation", conversationId],
    queryFn: () => agentService.runs({ conversationId, pageSize: 50 }),
    enabled: !!conversationId,
  });
  const send = useMutation({
    mutationFn: (request: string) =>
      agentService.start({
        request,
        patient_id: scope.isPatient ? null : scope.patientId,
        conversation_id: conversationId,
        options: docIds.length ? { document_ids: docIds } : undefined,
      }),
    onSuccess: (run) => {
      setText("");
      qc.setQueryData(["agent-run", run.id], run);
      if (!conversationId && run.conversation_id) {
        const next = new URLSearchParams(search.toString());
        next.set("conversation", run.conversation_id);
        router.replace(`${pathname}?${next.toString()}`, { scroll: false });
      }
      void qc.invalidateQueries({ queryKey: ["agent-runs"] });
    },
  });
  const items = [...(turns.data?.items ?? [])].reverse();
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [items.length]);
  if (!scope.user) return null;
  const isAdmin = scope.user.role === "admin";

  return (
    <>
      <PageHeader
        title="AI assistant"
        description="Ask in your own words. Only the agents your request needs will run: health monitoring, ML models, documents or research. A safety agent checks every answer, and anything that records or shares information waits for a person to approve it."
      />
      <p role="note" className="mb-6 max-w-3xl rounded-md border border-line bg-surface px-4 py-3 text-sm">
        The agents summarise and quote. They do not diagnose, recommend medication or treatment changes, confirm fall-like events,
        or contact anyone. If someone may be in danger, call your local emergency number.
      </p>
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        {!scope.isPatient && !isAdmin && scope.patients.length > 0 ? <PatientPicker patients={scope.patients} value={scope.patientId} /> : <span />}
        <div className="flex gap-3 text-sm">
          {conversationId && <Link href={pathname} className="font-medium text-trace hover:underline">New conversation</Link>}
          <Link href="/assistant/history" className="font-medium text-trace hover:underline">Conversation history</Link>
        </div>
      </div>
      {scope.noPatients && !isAdmin ? (
        <NoPatients />
      ) : (
        <div className="grid gap-6">
          {conversationId && turns.isLoading && <Skeleton className="h-40" />}
          {items.length === 0 && !turns.isLoading && (
            <EmptyState title="Start a conversation">
              <span className="mt-2 flex flex-wrap gap-2">
                {EXAMPLES.map((e) => (
                  <button key={e} type="button" onClick={() => setText(e)} className="rounded-full border border-line px-3 py-1 text-xs hover:bg-surface">
                    {e}
                  </button>
                ))}
              </span>
            </EmptyState>
          )}
          {items.map((r) => (
            <article key={r.id} className="grid gap-3" aria-label={`Request: ${r.request ?? ""}`}>
              <p className="ml-auto max-w-[80%] rounded-lg bg-trace/10 px-4 py-2 text-sm">{r.request ?? r.question}</p>
              <RunDetail id={r.id} compact />
            </article>
          ))}
          <div ref={end} />
          <form
            aria-label="Ask the agents"
            className="sticky bottom-4 grid gap-2 rounded-lg border border-line bg-bg p-3 shadow-sm"
            onSubmit={(e) => { e.preventDefault(); if (text.trim().length >= 3) send.mutate(text.trim()); }}
          >
            <DocumentScope patientId={scope.isPatient ? null : scope.patientId} ready={scope.ready} value={docIds} onChange={setDocIds} />
            <label htmlFor="assistant-input" className="sr-only">Your request</label>
            <div className="flex items-end gap-2">
              <textarea
                id="assistant-input"
                value={text}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }}
                rows={2}
                maxLength={2000}
                placeholder="For example: Generate my weekly report"
                className="min-h-11 flex-1 resize-y rounded-md border border-line bg-bg px-3 py-2 text-sm focus-visible:outline-2 focus-visible:outline-trace"
              />
              <Button type="submit" loading={send.isPending} disabled={text.trim().length < 3} aria-label="Send">
                <Send className="size-4" aria-hidden />
              </Button>
            </div>
            <FormError message={send.error ? (send.error instanceof ApiError ? send.error.message : "The request could not be sent.") : null} />
          </form>
        </div>
      )}
    </>
  );
}

/** Optional: answer only from chosen documents (the server still checks each one may be opened). */
function DocumentScope({ patientId, ready, value, onChange }: { patientId: string | null; ready: boolean; value: string[]; onChange: (v: string[]) => void }) {
  const [open, setOpen] = useState(value.length > 0);
  const docs = useQuery({
    queryKey: ["documents", "completed", patientId],
    queryFn: () => documentService.list({ scope: "all", patientId, status: "completed" }),
    enabled: ready && open,
  });
  const chosen = docs.data?.items.filter((d) => value.includes(d.id)) ?? [];
  return (
    <div className="text-sm">
      <button type="button" className="text-trace hover:underline" aria-expanded={open} onClick={() => setOpen(!open)}>
        {value.length ? `Answering from ${value.length} chosen document${value.length === 1 ? "" : "s"}` : "Answer from specific documents"}
      </button>
      {open && (
        <div className="mt-2 grid gap-2 rounded-md border border-line p-2">
          {docs.isLoading && <p className="text-muted">Loading documents…</p>}
          {docs.data?.items.length === 0 && <p className="text-muted">No processed documents yet. Upload them on the Documents page.</p>}
          <ul className="grid max-h-40 gap-1 overflow-y-auto" aria-label="Documents to answer from">
            {docs.data?.items.map((d) => (
              <li key={d.id}>
                <label className="flex items-center gap-2">
                  <input type="checkbox" className="accent-trace" checked={value.includes(d.id)}
                         onChange={(e) => onChange(e.target.checked ? [...value, d.id].slice(0, 20) : value.filter((x) => x !== d.id))} />
                  <span className="truncate">{d.title}</span>
                  <span className="ml-auto shrink-0 text-xs text-muted">{d.visibility === "library" ? "Library" : "Private"}</span>
                </label>
              </li>
            ))}
          </ul>
          {value.length > 0 && (
            <p className="flex items-center justify-between text-xs text-muted">
              {chosen.length ? chosen.map((d) => d.title).join(", ") : `${value.length} selected`}
              <button type="button" className="text-trace hover:underline" onClick={() => onChange([])}>Clear</button>
            </p>
          )}
        </div>
      )}
    </div>
  );
}