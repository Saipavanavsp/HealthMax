"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { useAuth } from "@/components/providers/auth-provider";
import { Button } from "@/components/ui/button";
import { Field, FormError, Input } from "@/components/ui/form";
import { ApiError, fieldErrors } from "@/lib/api-client";
import { cn } from "@/lib/utils";
import { registerSchema, type RegisterValues } from "@/lib/validation";

const roles: { value: RegisterValues["role"]; label: string; hint: string }[] = [
  { value: "patient", label: "Patient", hint: "Track your own measurements and decide who can see them." },
  { value: "caregiver", label: "Caregiver", hint: "Support someone who has given you access to their data." },
  {
    value: "healthcare_professional",
    label: "Healthcare professional",
    hint: "Review data patients share with you. Credentials are self-reported until an administrator verifies them.",
  },
];

export function RegisterForm() {
  const { register: registerAccount } = useAuth();
  const router = useRouter();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    control,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<RegisterValues>({ resolver: zodResolver(registerSchema), defaultValues: { role: "patient" } });
  const role = useWatch({ control, name: "role" });

  async function onSubmit(values: RegisterValues) {
    setFormError(null);
    try {
      await registerAccount({
        email: values.email,
        password: values.password,
        full_name: values.full_name,
        role: values.role,
      });
      router.replace("/dashboard");
    } catch (err) {
      // The account exists but must confirm its address first (REQUIRE_EMAIL_VERIFICATION): check-your-inbox page.
      if (err instanceof ApiError && err.code === "email_not_verified") {
        router.replace("/verify-email");
        return;
      }
      const fields = fieldErrors(err);
      for (const [name, message] of Object.entries(fields)) setError(name as keyof RegisterValues, { message });
      if (!Object.keys(fields).length)
        setFormError(err instanceof ApiError ? err.message : "Could not reach the server. Check your connection.");
    }
  }

  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate className="grid gap-4" aria-label="Create account">
      <FormError message={formError} />

      <fieldset className="grid gap-2">
        <legend className="mb-1 text-sm font-medium">I am joining as</legend>
        {roles.map((r) => (
          <label
            key={r.value}
            className={cn(
              "flex cursor-pointer gap-3 rounded-xl border px-3 py-2.5 text-sm",
              role === r.value ? "border-trace bg-trace/5" : "border-line hover:bg-surface",
            )}
          >
            <input type="radio" value={r.value} className="mt-1 accent-trace" {...register("role")} />
            <span>
              <span className="font-medium">{r.label}</span>
              <span className="block text-muted">{r.hint}</span>
            </span>
          </label>
        ))}
      </fieldset>

      <Field id="full_name" label="Full name" error={errors.full_name?.message}>
        <Input id="full_name" autoComplete="name" aria-invalid={!!errors.full_name} {...register("full_name")} />
      </Field>
      <Field id="email" label="Email" error={errors.email?.message}>
        <Input id="email" type="email" autoComplete="email" aria-invalid={!!errors.email} {...register("email")} />
      </Field>
      <Field id="password" label="Password" error={errors.password?.message}
             hint="At least 12 characters, with a letter and a number.">
        <Input id="password" type="password" autoComplete="new-password" aria-invalid={!!errors.password}
               aria-describedby="password-hint" {...register("password")} />
      </Field>
      <Field id="confirm_password" label="Confirm password" error={errors.confirm_password?.message}>
        <Input id="confirm_password" type="password" autoComplete="new-password"
               aria-invalid={!!errors.confirm_password} {...register("confirm_password")} />
      </Field>

      <label className="flex gap-3 text-sm">
        <input type="checkbox" className="mt-1 accent-trace" {...register("accept")} />
        <span className="text-muted">
          I understand HealthMax AI gives informational decision support only. It does not diagnose or treat, and I
          should contact a clinician or emergency services about urgent concerns.
        </span>
      </label>
      {errors.accept && (
        <p role="alert" className="-mt-2 text-xs font-medium text-danger">
          {errors.accept.message}
        </p>
      )}

      <Button type="submit" loading={isSubmitting} className="mt-2 w-full">
        Create account
      </Button>
      <p className="text-sm text-muted">
        Already have an account?{" "}
        <Link href="/login" className="font-medium text-trace hover:underline">
          Sign in
        </Link>
      </p>
    </form>
  );
}
