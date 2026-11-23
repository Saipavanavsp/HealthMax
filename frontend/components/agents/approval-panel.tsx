"use client";

import { useMutation } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import { useState } from "react";
import { ACTION_LABEL } from "@/components/agents/labels";
import { useAuth } from "@/components/providers/auth-provider";
import { Button } from "@/components/ui/button";
import { Field, FormError, Input } from "@/components/ui/form";
import { formatDateTime } from "@/lib/utils";
import { agentService } from "@/services/agents";
import type { AgentApproval, AgentRun } from "@/types/agents";

/** The decision for one bound approval. Approving sends the fingerprint of the content shown, so the server can
 *  refuse if the content changed since it was reviewed. */
export function ApprovalPanel({ runId, approval, onDone }: { runId: string; approval: AgentApproval; onDone: (r: AgentRun) => void }) {
  const { user } = useAuth();
  const [note, setNote] = useState("");
  const approve = useMutation({ mutationFn: () => agentService.approve(runId, approval.data_hash ?? "", note), onSuccess: onDone });
  const reject = useMutation({ mutationFn: () => agentService.reject(runId, note), onSuccess: onDone });
  const err = approve.error ?? reject.error;
  const you = user?.id === approval.approver_user_id;
  return (
    <section aria-labelledby={`approval-${runId}`} className="rounded-2xl border border-warn/50 bg-warn/5 px-5 py-4">
      <h2 id={`approval-${runId}`} className="flex items-center gap-2 text-base font-semibold">
        <ShieldCheck className="size-4 text-warn" aria-hidden /> Approval needed: {ACTION_LABEL[approval.action] ?? approval.action}
      </h2>
      <ul className="mt-2 list-inside list-disc text-sm">{approval.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
      <dl className="mt-3 grid gap-x-6 gap-y-1 text-sm sm:grid-cols-[auto_1fr]">
        <dt className="text-muted">Who decides</dt>
        <dd>{you ? "You" : approval.approver_user_id === approval.patient_id ? "The patient" : "The healthcare professional who asked"}</dd>
        <dt className="text-muted">Expires</dt>
        <dd>{approval.expires_at ? formatDateTime(approval.expires_at) : "–"} (an expired request is closed, never approved)</dd>
        {approval.data_hash && (
          <>
            <dt className="text-muted">Content fingerprint</dt>
            <dd><code className="text-xs">{approval.data_hash.slice(0, 16)}…</code></dd>
          </>
        )}
      </dl>
      {approval.can_decide ? (
        <div className="mt-4 grid gap-3">
          <Field id={`note-${runId}`} label="Note (optional)">
            <Input id={`note-${runId}`} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" loading={approve.isPending} disabled={reject.isPending} onClick={() => approve.mutate()}>Approve</Button>
            <Button size="sm" variant="secondary" loading={reject.isPending} disabled={approve.isPending} onClick={() => reject.mutate()}>Reject</Button>
          </div>
          <FormError message={err?.message ?? null} />
        </div>
      ) : (
        <p className="mt-3 text-sm text-muted">Only the person named above can decide. The draft stays private until then.</p>
      )}
    </section>
  );
}
