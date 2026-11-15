"use client";

import { useQuery } from "@tanstack/react-query";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/components/providers/auth-provider";
import { Select } from "@/components/ui/form";
import { EmptyState } from "@/components/ui/panel";
import { healthService } from "@/services/health";
import type { UserBrief } from "@/types/api";

/** Which patient a page acts on. Patients: themselves (null). Others: ?patient= or the first shared patient. */
export function usePatientScope() {
  const { user } = useAuth();
  const search = useSearchParams();
  const isPatient = user?.role === "patient";
  const patients = useQuery({ queryKey: ["patients"], queryFn: healthService.patients, enabled: !!user && !isPatient });
  const requested = search.get("patient");
  const patientId = isPatient ? null : (patients.data?.find((p) => p.id === requested)?.id ?? patients.data?.[0]?.id ?? null);
  return {
    user,
    isPatient,
    patientId,
    patients: patients.data ?? [],
    ready: isPatient || patients.isSuccess,
    noPatients: !isPatient && patients.isSuccess && patients.data.length === 0,
    canWrite: user?.role === "patient" || user?.role === "healthcare_professional",
    consent: isPatient ? !!user?.patient_profile?.consent_ai_processing : null,
  };
}

export function PatientPicker({ patients, value }: { patients: UserBrief[]; value: string | null }) {
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  return (
    <label className="grid gap-1.5 text-sm font-medium">
      Patient
      <Select
        className="w-64"
        value={value ?? ""}
        onChange={(e) => {
          const next = new URLSearchParams(search.toString());
          next.set("patient", e.target.value);
          router.replace(`${pathname}?${next.toString()}`, { scroll: false });
        }}
      >
        {patients.map((p) => (
          <option key={p.id} value={p.id}>
            {p.full_name}
          </option>
        ))}
      </Select>
    </label>
  );
}

export function NoPatients() {
  return (
    <EmptyState title="No patients have shared data with you yet">
      A patient can grant access from their settings using your account email.
    </EmptyState>
  );
}
