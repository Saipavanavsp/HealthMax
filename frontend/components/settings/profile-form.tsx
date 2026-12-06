"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useAuth } from "@/components/providers/auth-provider";
import { Button } from "@/components/ui/button";
import { Field, FormError, FormSuccess, Input, Select } from "@/components/ui/form";
import { Panel } from "@/components/ui/panel";
import { ApiError, fieldErrors } from "@/lib/api-client";
import { userService, type UserUpdate } from "@/services/users";
import type { User } from "@/types/api";

export function ProfileForm({ user }: { user: User }) {
  const { setUser } = useAuth();
  const qc = useQueryClient();
  const p = user.patient_profile;
  const pro = user.professional_profile;
  const [form, setForm] = useState({
    full_name: user.full_name,
    date_of_birth: p?.date_of_birth ?? "",
    sex_at_birth: p?.sex_at_birth ?? "",
    height_cm: p?.height_cm?.toString() ?? "",
    timezone: p?.timezone ?? Intl.DateTimeFormat().resolvedOptions().timeZone,
    consent_ai_processing: p?.consent_ai_processing ?? false,
    consent_ai_memory: p?.consent_ai_memory ?? false,
    consent_data_sharing: p?.consent_data_sharing ?? false,
    specialty: pro?.specialty ?? "",
    organization: pro?.organization ?? "",
    license_number: pro?.license_number ?? "",
  });
  const [errors, setErrors] = useState<Record<string, string>>({});

  const mutation = useMutation({
    mutationFn: (data: UserUpdate) => userService.update(data),
    onSuccess: (u) => {
      setUser(u);
      setErrors({});
      void qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
    onError: (err) => setErrors(fieldErrors(err)),
  });

  function set<K extends keyof typeof form>(key: K, value: (typeof form)[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const data: UserUpdate = { full_name: form.full_name };
    if (p) {
      data.patient_profile = {
        date_of_birth: form.date_of_birth || null,
        sex_at_birth: form.sex_at_birth || null,
        height_cm: form.height_cm ? Number(form.height_cm) : null,
        timezone: form.timezone,
        consent_ai_processing: form.consent_ai_processing,
        consent_ai_memory: form.consent_ai_memory,
        consent_data_sharing: form.consent_data_sharing,
      };
    }
    if (pro) {
      data.professional_profile = {
        specialty: form.specialty || null,
        organization: form.organization || null,
        license_number: form.license_number || null,
      };
    }
    mutation.mutate(data);
  }

  const err = (k: string) => errors[k] ?? errors[`patient_profile.${k}`] ?? errors[`professional_profile.${k}`];
  const genericError =
    mutation.error && !Object.keys(errors).length
      ? mutation.error instanceof ApiError
        ? mutation.error.message
        : "Your changes could not be saved."
      : null;

  return (
    <Panel title="Profile" description="Used to put measurements and reports in context. Only people you grant access can see it.">
      <form onSubmit={submit} className="grid gap-4" noValidate>
        <FormError message={genericError} />
        <FormSuccess message={mutation.isSuccess ? "Profile saved." : null} />
        <Field id="full_name" label="Full name" error={err("full_name")}>
          <Input id="full_name" value={form.full_name} onChange={(e) => set("full_name", e.target.value)} required />
        </Field>
        <Field id="email" label="Email" hint="Contact an administrator to change your sign-in email.">
          <Input id="email" value={user.email} disabled />
        </Field>

        {p && (
          <>
            <div className="grid gap-4 sm:grid-cols-3">
              <Field id="date_of_birth" label="Date of birth" error={err("date_of_birth")}>
                <Input id="date_of_birth" type="date" value={form.date_of_birth} onChange={(e) => set("date_of_birth", e.target.value)} />
              </Field>
              <Field id="sex_at_birth" label="Sex at birth" error={err("sex_at_birth")}>
                <Select id="sex_at_birth" value={form.sex_at_birth} onChange={(e) => set("sex_at_birth", e.target.value)}>
                  <option value="">Not set</option>
                  <option value="female">Female</option>
                  <option value="male">Male</option>
                  <option value="intersex">Intersex</option>
                  <option value="prefer_not_to_say">Prefer not to say</option>
                </Select>
              </Field>
              <Field id="height_cm" label="Height (cm)" error={err("height_cm")}>
                <Input id="height_cm" type="number" inputMode="decimal" min={30} max={272} step="0.1" value={form.height_cm} onChange={(e) => set("height_cm", e.target.value)} />
              </Field>
            </div>
            <Field id="timezone" label="Time zone" error={err("timezone")} hint="IANA name, for example Europe/London. Used to group daily summaries.">
              <Input id="timezone" value={form.timezone} onChange={(e) => set("timezone", e.target.value)} />
            </Field>
            <fieldset className="grid gap-3 rounded-xl border border-line p-4">
              <legend className="px-1 text-sm font-medium">Consent</legend>
              <Consent id="consent_ai_processing" checked={form.consent_ai_processing} onChange={(v) => set("consent_ai_processing", v)}
                label="Let AI features analyse my data" hint="Runs on HealthMax servers. Needed for activity recognition, the learned fall and anomaly models, and later the AI assistant. Without it, only rule-based and statistical checks run." />
              <Consent id="consent_ai_memory" checked={form.consent_ai_memory} onChange={(v) => set("consent_ai_memory", v)}
                label="Let the assistant remember past conversations" hint="Off by default. You can clear memory at any time." />
              <Consent id="consent_data_sharing" checked={form.consent_data_sharing} onChange={(v) => set("consent_data_sharing", v)}
                label="Include my de-identified data in aggregate statistics" hint="Never includes your name, email or documents." />
            </fieldset>
          </>
        )}

        {pro && (
          <div className="grid gap-4 sm:grid-cols-3">
            <Field id="specialty" label="Specialty" error={err("specialty")}>
              <Input id="specialty" value={form.specialty} onChange={(e) => set("specialty", e.target.value)} />
            </Field>
            <Field id="organization" label="Organisation" error={err("organization")}>
              <Input id="organization" value={form.organization} onChange={(e) => set("organization", e.target.value)} />
            </Field>
            <Field id="license_number" label="Licence number" error={err("license_number")} hint="Changing this resets verification.">
              <Input id="license_number" value={form.license_number} onChange={(e) => set("license_number", e.target.value)} />
            </Field>
          </div>
        )}
        <div>
          <Button type="submit" loading={mutation.isPending}>Save profile</Button>
        </div>
      </form>
    </Panel>
  );
}

function Consent({ id, label, hint, checked, onChange }: { id: string; label: string; hint: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label htmlFor={id} className="flex gap-3 text-sm">
      <input id={id} type="checkbox" className="mt-1 accent-trace" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>
        <span className="font-medium">{label}</span>
        <span className="block text-muted">{hint}</span>
      </span>
    </label>
  );
}
