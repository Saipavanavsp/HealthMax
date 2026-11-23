"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { AgentOpsPanel } from "@/components/admin/agent-ops-panel";
import { PageHeader } from "@/components/page-header";
import { useAuth } from "@/components/providers/auth-provider";
import { Button } from "@/components/ui/button";
import { FormError, Input, Select } from "@/components/ui/form";
import { Badge, EmptyState, Panel, Skeleton } from "@/components/ui/panel";
import { formatDateTime, roleLabel } from "@/lib/utils";
import { adminService } from "@/services/users";
import type { Role, User } from "@/types/api";

export function AdminView() {
  const { user } = useAuth();
  if (user?.role !== "admin") {
    return <FormError message="Administration is only available to administrators." />;
  }
  return (
    <>
      <PageHeader title="Administration" description="Accounts, professional verification and the security audit trail." />
      <div className="grid gap-6">
        <StatsRow />
        <UsersPanel currentUserId={user.id} />
        <AgentOpsPanel />
        <AuditPanel />
      </div>
    </>
  );
}

function StatsRow() {
  const { data } = useQuery({ queryKey: ["admin", "stats"], queryFn: adminService.stats });
  if (!data) return <Skeleton className="h-20" />;
  const stats: [string, number][] = [
    ["Patients", data.users_by_role.patient],
    ["Caregivers", data.users_by_role.caregiver],
    ["Professionals", data.users_by_role.healthcare_professional],
    ["Active sessions", data.active_sessions],
    ["Awaiting verification", data.pending_professional_verifications],
    ["Audit events, last 24 h", data.audit_events_last_24h],
  ];
  return (
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-line bg-line sm:grid-cols-3 lg:grid-cols-6">
      {stats.map(([label, value]) => (
        <div key={label} className="bg-bg px-4 py-3">
          <dt className="text-xs text-muted">{label}</dt>
          <dd className="mt-1 text-2xl font-semibold">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function UsersPanel({ currentUserId }: { currentUserId: string }) {
  const qc = useQueryClient();
  const [page, setPage] = useState(1);
  const [role, setRole] = useState<Role | "">("");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const { data, isLoading, error } = useQuery({
    queryKey: ["admin", "users", page, role, search],
    queryFn: () => adminService.users({ page, page_size: 20, role, q: search }),
    placeholderData: keepPreviousData,
  });
  const update = useMutation({
    mutationFn: (v: { id: string; data: Parameters<typeof adminService.updateUser>[1] }) => adminService.updateUser(v.id, v.data),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["admin"] }),
  });
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <Panel title="Accounts">
      <form className="mb-4 flex flex-wrap gap-3" onSubmit={(e) => { e.preventDefault(); setPage(1); setSearch(q); }}>
        <Input aria-label="Search by name or email" placeholder="Search by name or email" className="max-w-xs" value={q} onChange={(e) => setQ(e.target.value)} />
        <Select aria-label="Filter by role" className="max-w-[14rem]" value={role} onChange={(e) => { setRole(e.target.value as Role | ""); setPage(1); }}>
          <option value="">All roles</option>
          <option value="patient">Patients</option>
          <option value="caregiver">Caregivers</option>
          <option value="healthcare_professional">Healthcare professionals</option>
          <option value="admin">Administrators</option>
        </Select>
        <Button type="submit" variant="secondary">Search</Button>
      </form>
      {error && <FormError message="Accounts could not be loaded." />}
      {update.error && <FormError message={update.error.message} />}
      {isLoading && <Skeleton className="h-40" />}
      {data && data.items.length === 0 && <EmptyState title="No accounts match these filters" />}
      {data && data.items.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-muted">
              <tr className="border-b border-line">
                <th className="py-2 pr-4 font-medium">Name</th>
                <th className="py-2 pr-4 font-medium">Role</th>
                <th className="py-2 pr-4 font-medium">Last sign-in</th>
                <th className="py-2 pr-4 font-medium">Status</th>
                <th className="py-2 font-medium"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {data.items.map((u) => (
                <UserRow key={u.id} u={u} self={u.id === currentUserId} busy={update.isPending && update.variables?.id === u.id}
                         onUpdate={(d) => update.mutate({ id: u.id, data: d })} />
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && pages > 1 && (
        <div className="mt-4 flex items-center gap-3 text-sm">
          <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
          <span className="text-muted">Page {page} of {pages}</span>
          <Button variant="secondary" size="sm" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>Next</Button>
        </div>
      )}
    </Panel>
  );
}

function UserRow({ u, self, busy, onUpdate }: { u: User; self: boolean; busy: boolean; onUpdate: (d: { is_active?: boolean; verification_status?: "verified" | "rejected" }) => void }) {
  const vs = u.professional_profile?.verification_status;
  return (
    <tr>
      <td className="py-2.5 pr-4">
        <span className="font-medium">{u.full_name}</span>
        <span className="block text-muted">{u.email}</span>
      </td>
      <td className="py-2.5 pr-4">
        {roleLabel(u.role)}
        {vs && (
          <span className="ml-2">
            <Badge tone={vs === "verified" ? "ok" : vs === "pending" ? "warn" : vs === "rejected" ? "danger" : "neutral"}>{vs}</Badge>
          </span>
        )}
      </td>
      <td className="py-2.5 pr-4 text-muted">{formatDateTime(u.last_login_at)}</td>
      <td className="py-2.5 pr-4">{u.is_active ? <Badge tone="ok">Active</Badge> : <Badge tone="danger">Disabled</Badge>}</td>
      <td className="py-2.5 text-right whitespace-nowrap">
        {vs && vs !== "verified" && (
          <Button size="sm" variant="secondary" className="mr-2" disabled={busy} onClick={() => onUpdate({ verification_status: "verified" })}>Verify</Button>
        )}
        {vs === "pending" && (
          <Button size="sm" variant="ghost" className="mr-2" disabled={busy} onClick={() => onUpdate({ verification_status: "rejected" })}>Reject</Button>
        )}
        {!self && (
          <Button size="sm" variant={u.is_active ? "ghost" : "secondary"} disabled={busy} onClick={() => onUpdate({ is_active: !u.is_active })}>
            {u.is_active ? "Disable" : "Enable"}
          </Button>
        )}
      </td>
    </tr>
  );
}

function AuditPanel() {
  const [page, setPage] = useState(1);
  const [action, setAction] = useState("");
  const { data, error } = useQuery({
    queryKey: ["admin", "audit", page, action],
    queryFn: () => adminService.auditLogs({ page, page_size: 25, action }),
    placeholderData: keepPreviousData,
  });
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  return (
    <Panel title="Audit trail" description="Security-relevant events. Entries never contain passwords, tokens or health values.">
      <Select aria-label="Filter events" className="mb-4 max-w-xs" value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }}>
        <option value="">All events</option>
        <option value="auth.">Sign-in and sessions</option>
        <option value="user.">Profile and privacy</option>
        <option value="care_team.">Care team access</option>
        <option value="patient.">Patient record views</option>
        <option value="admin.">Administrator actions</option>
      </Select>
      {error && <FormError message="The audit trail could not be loaded." />}
      {data && data.items.length === 0 && <EmptyState title="No events recorded for this filter" />}
      {data && data.items.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-muted">
              <tr className="border-b border-line">
                <th className="py-2 pr-4 font-medium">Time</th>
                <th className="py-2 pr-4 font-medium">Event</th>
                <th className="py-2 pr-4 font-medium">Outcome</th>
                <th className="py-2 pr-4 font-medium">Actor</th>
                <th className="py-2 font-medium">IP address</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {data.items.map((a) => (
                <tr key={a.id}>
                  <td className="py-2 pr-4 whitespace-nowrap text-muted">{formatDateTime(a.created_at)}</td>
                  <td className="py-2 pr-4">{a.action}</td>
                  <td className="py-2 pr-4">{a.status === "success" ? <Badge tone="ok">success</Badge> : <Badge tone="danger">{a.status}</Badge>}</td>
                  <td className="py-2 pr-4 text-muted">{a.actor_id ? a.actor_id.slice(0, 8) : "anonymous"}</td>
                  <td className="py-2 text-muted">{a.ip_address ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && pages > 1 && (
        <div className="mt-4 flex items-center gap-3 text-sm">
          <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
          <span className="text-muted">Page {page} of {pages}</span>
          <Button variant="secondary" size="sm" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>Next</Button>
        </div>
      )}
    </Panel>
  );
}
