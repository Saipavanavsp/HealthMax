"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, FormError, FormSuccess, Input, Select } from "@/components/ui/form";
import { Badge, EmptyState, Panel, Skeleton } from "@/components/ui/panel";
import { ApiError } from "@/lib/api-client";
import { formatDate, roleLabel } from "@/lib/utils";
import { userService } from "@/services/users";
import type { RelationshipType, User } from "@/types/api";

export function CareTeamPanel({ user }: { user: User }) {
  const qc = useQueryClient();
  const isPatient = user.role === "patient";
  const { data, isLoading } = useQuery({ queryKey: ["care-team"], queryFn: userService.careTeam });
  const [email, setEmail] = useState("");
  const [type, setType] = useState<RelationshipType>("caregiver");

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["care-team"] });
    void qc.invalidateQueries({ queryKey: ["dashboard"] });
  };
  const grant = useMutation({
    mutationFn: () => userService.grantAccess(email.trim(), type),
    onSuccess: () => {
      setEmail("");
      refresh();
    },
  });
  const revoke = useMutation({ mutationFn: userService.revokeAccess, onSuccess: refresh });

  const active = (data ?? []).filter((r) => r.status === "active");

  return (
    <Panel
      title={isPatient ? "Care team access" : "Patients sharing with you"}
      description={
        isPatient
          ? "Caregivers and clinicians you add here can view your health data until you remove them."
          : "You can stop receiving a patient's data at any time."
      }
    >
      <div id="care-team" className="scroll-mt-8" />
      {isPatient && (
        <form
          className="mb-5 grid gap-3 sm:grid-cols-[1fr_14rem_auto] sm:items-end"
          onSubmit={(e) => {
            e.preventDefault();
            grant.mutate();
          }}
        >
          <Field id="grant-email" label="Their account email">
            <Input id="grant-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </Field>
          <Field id="grant-type" label="Role">
            <Select id="grant-type" value={type} onChange={(e) => setType(e.target.value as RelationshipType)}>
              <option value="caregiver">Caregiver</option>
              <option value="healthcare_professional">Healthcare professional</option>
            </Select>
          </Field>
          <Button type="submit" loading={grant.isPending}>Give access</Button>
          <div className="sm:col-span-3">
            <FormError message={grant.error instanceof ApiError ? grant.error.message : grant.error ? "Access could not be granted." : null} />
            <FormSuccess message={grant.isSuccess ? "Access granted." : null} />
          </div>
        </form>
      )}
      {isLoading && <Skeleton className="h-16" />}
      {data && active.length === 0 && (
        <EmptyState title={isPatient ? "Nobody else can see your data" : "No patients are sharing data with you"} />
      )}
      {active.length > 0 && (
        <ul className="divide-y divide-line text-sm">
          {active.map((r) => {
            const person = isPatient ? r.member : r.patient;
            return (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div>
                  <p className="font-medium">{person.full_name}</p>
                  <p className="text-muted">
                    {person.email}. Since {formatDate(r.created_at)}.
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <Badge tone="trace">{roleLabel(r.relationship_type)}</Badge>
                  <Button variant="secondary" size="sm" loading={revoke.isPending && revoke.variables === r.id}
                          onClick={() => revoke.mutate(r.id)}>
                    {isPatient ? "Remove access" : "Stop following"}
                  </Button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}
