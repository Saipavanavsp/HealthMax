"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Plus } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { OrganStage, type StageSelection } from "@/components/body-explorer/organ-stage";
import { AnatomyCredit } from "@/components/body-explorer/viewer-controls";
import { partById } from "@/components/body-explorer/parts";
import { useLive } from "@/components/providers/live-provider";
import { Button } from "@/components/ui/button";
import { Badge, EmptyState, ErrorState, Panel, Skeleton } from "@/components/ui/panel";
import { actionLabel, formatDateTime, roleLabel } from "@/lib/utils";
import { userService } from "@/services/users";
import { InsightsPanel } from "./insights-panel";
import { MeasurementsPanel, useOverview } from "./measurements-panel";
import { CareSummaryPanel, TodayPanel } from "./today-panel";
import { DashboardTitle, VitalsTable, VitalsTrends } from "./vitals-overview";
import type { DashboardSummary } from "@/types/api";
import type { OverviewItem } from "@/types/health";

const FIELD_LABELS: Record<string, string> = {
  date_of_birth: "date of birth",
  sex_at_birth: "sex at birth",
  height_cm: "height",
  specialty: "specialty",
  organization: "organisation",
  license_number: "licence number",
};

const listFormat = new Intl.ListFormat("en", { style: "long", type: "conjunction" });
const longDate = new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });

function greeting(date: Date) {
  const h = date.getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

export function DashboardView() {
  const { data, isLoading, error } = useQuery({ queryKey: ["dashboard"], queryFn: userService.dashboard });

  if (isLoading) {
    return (
      <div className="grid gap-6" aria-busy role="status">
        <span className="sr-only">Loading your dashboard…</span>
        <Skeleton className="h-14 w-96 max-w-full" />
        <div className="grid gap-6 lg:grid-cols-2">
          <Skeleton className="h-72" />
          <Skeleton className="h-72" />
        </div>
      </div>
    );
  }
  if (error || !data) return <ErrorState title="The dashboard could not be loaded">Refresh the page to try again.</ErrorState>;

  const role = data.user.role;
  const isPatient = role === "patient";
  const isCarer = role === "caregiver" || role === "healthcare_professional";
  return (
    <div className="grid gap-6 lg:gap-8">
      {isPatient ? <PatientOverview data={data} /> : <Welcome data={data} />}

      {isCarer && (
        <div className="grid gap-6 lg:grid-cols-2">
          <CareSummaryPanel />
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <ProfilePanel data={data} />
        <CareTeamPanel data={data} />
        <SecurityPanel data={data} />
      </div>
    </div>
  );
}

/** Patient dashboard top half: hero, vital trends and table, insights, measurement cards, body explorer. */
function PatientOverview({ data }: { data: DashboardSummary }) {
  const overview = useOverview();
  const byType = new Map<string, OverviewItem>((overview.data?.items ?? []).map((i) => [i.metric.type, i]));
  // The figure on the stage (defaults to the full-body overview); its floating cards and the trends panel follow it.
  const [part, setPart] = useState<StageSelection>("body");
  const trendPart = partById(part === "body" ? "heart" : part);
  return (
    <>
      {/* Phones: title, figure, panels. Large screens: the figure fills the left column and stays in view. */}
      <div className="grid gap-6 lg:grid-cols-[minmax(0,0.88fr)_minmax(0,1fr)] lg:gap-x-10 lg:gap-y-7">
        <DashboardTitle data={data} byType={byType} className="lg:col-start-2 lg:row-start-1" />
        <div className="lg:col-start-1 lg:row-span-2 lg:row-start-1">
          <OrganStage
            selected={part}
            onSelect={setPart}
            byType={byType}
            loading={overview.isLoading}
            className="sm:h-144 lg:sticky lg:top-24 lg:h-[calc(100dvh-7.5rem)] lg:max-h-208 lg:min-h-140"
          />
        </div>
        <div className="grid min-w-0 content-start gap-6 lg:col-start-2 lg:row-start-2">
          <VitalsTrends part={trendPart} />
          <VitalsTable />
        </div>
      </div>
      <p className="text-xs text-muted">
        Informational only. Not a medical diagnosis. 3D anatomy is an educational visualization and does not represent a personalized
        medical scan. <AnatomyCredit />
      </p>
      {/* Measured values first; model output sits in its own labelled panel beside recent activity. */}
      <MeasurementsPanel />
      <div className="grid gap-6 lg:gap-8 xl:grid-cols-3">
        <TodayPanel />
        <InsightsPanel />
      </div>
    </>
  );
}

/** Greeting, today's date and the two most common next steps. */
function Welcome({ data }: { data: DashboardSummary }) {
  const { status } = useLive();
  const firstName = data.user.full_name.split(" ")[0];
  const now = new Date();
  const isPatient = data.user.role === "patient";
  return (
    <section className="flex min-w-0 flex-col justify-between gap-8 py-2 lg:py-6" aria-labelledby="welcome-heading">
      <div>
        <p className="flex flex-wrap items-center gap-2 text-sm text-muted">
          <time dateTime={now.toISOString().slice(0, 10)}>{longDate.format(now)}</time>
          <span aria-hidden>·</span>
          <span className="inline-flex items-center gap-1.5">
            <span aria-hidden className={status === "live" ? "size-1.5 rounded-full bg-ok" : "size-1.5 rounded-full bg-muted"} />
            {status === "live" ? "Live" : "Reconnecting"}
          </span>
        </p>
        <h1 id="welcome-heading" className="mt-4 text-4xl leading-[1.05] font-medium tracking-tight sm:text-5xl xl:text-6xl">
          {greeting(now)},<br />
          {firstName}
        </h1>
        <p className="mt-4 max-w-md text-muted">
          {isPatient
            ? "Your latest readings, how they are trending, and anything that is waiting for you."
            : `Signed in as ${roleLabel(data.user.role).toLowerCase()}. Shared patient data appears in the care centre and health monitoring.`}
        </p>
        <p className="mt-1 text-xs text-muted">Data last loaded {formatDateTime(data.generated_at)}.</p>
      </div>
      <div className="flex flex-wrap gap-2">
        {isPatient ? (
          <>
            <Button asChild>
              <Link href="/monitoring#readings"><Plus className="size-4" aria-hidden /> Add a reading</Link>
            </Button>
            <Button asChild variant="secondary">
              <Link href="/assistant">Ask the assistant <ArrowUpRight className="size-4" aria-hidden /></Link>
            </Button>
          </>
        ) : data.user.role === "admin" ? (
          <Button asChild><Link href="/admin">Open administration</Link></Button>
        ) : (
          <>
            <Button asChild><Link href="/care">Open care centre</Link></Button>
            <Button asChild variant="secondary"><Link href="/monitoring">Health monitoring</Link></Button>
          </>
        )}
      </div>
    </section>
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
            <span className="font-display text-4xl font-semibold tracking-tight">{pct}%</span>
            <span className="text-sm text-muted">complete</span>
          </div>
          <div className="mt-3 h-1.5 rounded-full bg-surface" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Profile completion">
            <div className="h-1.5 rounded-full bg-fg" style={{ width: `${pct}%` }} />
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
          <div className="flex justify-between gap-4"><dt className="text-muted">Email</dt><dd className="truncate">{data.user.email}</dd></div>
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
              <time className="shrink-0 text-xs text-muted" dateTime={e.created_at}>{formatDateTime(e.created_at)}</time>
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
                <span className="min-w-0">
                  {isPatient ? (
                    <span className="font-medium">{person.full_name}</span>
                  ) : (
                    <Link href={`/monitoring?patient=${person.id}`} className="font-medium text-trace hover:underline">
                      {person.full_name}
                    </Link>
                  )}
                  <span className="block truncate text-muted">{person.email}</span>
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
