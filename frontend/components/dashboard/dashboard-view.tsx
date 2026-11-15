"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Badge, EmptyState, Panel, Skeleton } from "@/components/ui/panel";
import { FormError } from "@/components/ui/form";
import { actionLabel, formatDateTime, roleLabel } from "@/lib/utils";
import { userService } from "@/services/users";
import { InsightsPanel } from "./insights-panel";
import { MeasurementsPanel } from "./measurements-panel";
import { CareSummaryPanel, TodayPanel } from "./today-panel";
import type { DashboardSummary } from "@/types/api";

const FIELD_LABELS: Record<string, string> = {
  date_of_birth: "date of birth",
  sex_at_birth: "sex at birth",
  height_cm: "height",
  specialty: "specialty",
  organization: "organisation",
  license_number: "licence number",
};

const listFormat = new Intl.ListFormat("en", { style: "long", type: "conjunction" });

function greeting(date: Date) {
  const h = date.getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

export function DashboardView() {
  const { data, isLoading, error } = useQuery({ queryKey: ["dashboard"], queryFn: userService.dashboard });

  if (isLoading) {
    return (
      <div className="grid gap-6" aria-busy>
        <Skeleton className="h-10 w-72" />
        <div className="grid gap-6 md:grid-cols-2">
          <Skeleton className="h-48" />
          <Skeleton className="h-48" />
        </div>
      </div>
    );
  }
  if (error || !data) return <FormError message="The dashboard could not be loaded. Refresh the page to try again." />;

  const firstName = data.user.full_name.split(" ")[0];
  return (
    <>
      <PageHeader
        title={`${greeting(new Date())}, ${firstName}`}
        description={`Signed in as ${roleLabel(data.user.role).toLowerCase()}. Data last loaded ${formatDateTime(data.generated_at)}.`}
      />
      <div className="grid gap-6 lg:grid-cols-[1.3fr_1fr]">
        {data.user.role === "patient" && <TodayPanel />}
        {data.user.role === "patient" && <MeasurementsPanel />}
        {(data.user.role === "caregiver" || data.user.role === "healthcare_professional") && <CareSummaryPanel />}
        {data.user.role === "patient" && <InsightsPanel />}
        <ProfilePanel data={data} />
        <CareTeamPanel data={data} />
        <SecurityPanel data={data} />
      </div>
    </>
  );
}

function ProfilePanel({ data }: { data: DashboardSummary }) {
  const pct = data.profile_completion;
  const showProfile = data.user.role === "patient" || data.user.role === "healthcare_professional";
  const pro = data.user.professional_profile;
  return (
    <Panel title="Your profile" actions={<Button asChild variant="secondary" size="sm"><Link href="/settings">Edit profile</Link></Button>}>
      {showProfile ? (
        <>
          <div className="flex items-baseline gap-3">
            <span className="text-4xl font-semibold">{pct}%</span>
            <span className="text-sm text-muted">complete</span>
          </div>
          <div className="mt-3 h-2 rounded-full bg-surface" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Profile completion">
            <div className="h-2 rounded-full bg-trace" style={{ width: `${pct}%` }} />
          </div>
          {data.missing_profile_fields.length > 0 ? (
            <p className="mt-3 text-sm text-muted">
              Add your {listFormat.format(data.missing_profile_fields.map((f) => FIELD_LABELS[f] ?? f))} so trends and
              reports can be put in context.
            </p>
          ) : (
            <p className="mt-3 text-sm text-muted">Your profile has everything reports need.</p>
          )}
          {pro && (
            <p className="mt-3 flex items-center gap-2 text-sm">
              Credential status:
              <Badge tone={pro.verification_status === "verified" ? "ok" : pro.verification_status === "rejected" ? "danger" : "warn"}>
                {pro.verification_status === "verified" ? "Verified by administrator" : pro.verification_status === "pending" ? "Awaiting verification" : pro.verification_status === "rejected" ? "Not verified" : "Self-reported"}
              </Badge>
            </p>
          )}
        </>
      ) : (
        <dl className="grid gap-2 text-sm">
          <div className="flex justify-between gap-4"><dt className="text-muted">Name</dt><dd>{data.user.full_name}</dd></div>
          <div className="flex justify-between gap-4"><dt className="text-muted">Email</dt><dd>{data.user.email}</dd></div>
          <div className="flex justify-between gap-4"><dt className="text-muted">Member since</dt><dd>{formatDateTime(data.user.created_at)}</dd></div>
        </dl>
      )}
    </Panel>
  );
}

function SecurityPanel({ data }: { data: DashboardSummary }) {
  return (
    <Panel
      title="Account activity"
      description={`${data.active_sessions} active ${data.active_sessions === 1 ? "session" : "sessions"}`}
      actions={<Button asChild variant="secondary" size="sm"><Link href="/settings#sessions">Manage sessions</Link></Button>}
    >
      {data.recent_security_events.length === 0 ? (
        <EmptyState title="No recent activity" />
      ) : (
        <ul className="divide-y divide-line text-sm">
          {data.recent_security_events.map((e, i) => (
            <li key={i} className="flex items-center justify-between gap-3 py-2">
              <span className={e.status === "failure" ? "text-danger" : undefined}>{actionLabel(e.action, e.status)}</span>
              <time className="text-muted" dateTime={e.created_at}>{formatDateTime(e.created_at)}</time>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function CareTeamPanel({ data }: { data: DashboardSummary }) {
  const isPatient = data.user.role === "patient";
  const active = data.care_team.filter((r) => r.status === "active");
  return (
    <Panel
      title={isPatient ? "Your care team" : "People you support"}
      description={isPatient ? "People you have allowed to see your health data." : "Patients who have shared their data with you."}
      actions={isPatient ? <Button asChild variant="secondary" size="sm"><Link href="/settings#care-team">Manage access</Link></Button> : undefined}
    >
      {active.length === 0 ? (
        <EmptyState title={isPatient ? "Nobody has access to your data" : "No patients have shared data with you yet"}>
          {isPatient
            ? "Add a caregiver or clinician by email when you want them to follow your trends."
            : "A patient can grant you access from their settings using your account email."}
        </EmptyState>
      ) : (
        <ul className="divide-y divide-line text-sm">
          {active.map((r) => {
            const person = isPatient ? r.member : r.patient;
            return (
              <li key={r.id} className="flex items-center justify-between gap-3 py-2">
                <span>
                  {isPatient ? (
                    <span className="font-medium">{person.full_name}</span>
                  ) : (
                    <Link href={`/monitoring?patient=${person.id}`} className="font-medium text-trace hover:underline">
                      {person.full_name}
                    </Link>
                  )}
                  <span className="block text-muted">{person.email}</span>
                </span>
                <Badge tone="trace">{roleLabel(r.relationship_type)}</Badge>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}
