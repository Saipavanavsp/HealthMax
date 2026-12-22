"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Button } from "@/components/ui/button";
import { Field, FormError, FormSuccess, Input } from "@/components/ui/form";
import { Panel } from "@/components/ui/panel";
import { ApiError } from "@/lib/api-client";
import { emailChangeSchema, type EmailChangeValues } from "@/lib/validation";
import { authService } from "@/services/auth";

/** Ask to move the account to a new address. Nothing changes until the link sent to the new address is opened. */
export function EmailForm({ currentEmail }: { currentEmail: string }) {
  const [status, setStatus] = useState<{ ok?: string; error?: string }>({});
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<EmailChangeValues>({ resolver: zodResolver(emailChangeSchema) });

  async function onSubmit(v: EmailChangeValues) {
    setStatus({});
    try {
      const res = await authService.requestEmailChange(v.new_email, v.current_password);
      reset();
      setStatus({ ok: res.message });
    } catch (err) {
      setStatus({ error: err instanceof ApiError ? err.message : "The request could not be sent." });
    }
  }

  return (
    <Panel
      title="E-mail address"
      description="We send a confirmation link to the new address. Confirming it signs out every device."
    >
      <form onSubmit={handleSubmit(onSubmit)} className="grid gap-4 sm:max-w-md" noValidate
            aria-label="Change your e-mail address">
        <p className="text-sm">
          Current address: <span className="font-medium">{currentEmail}</span>
        </p>
        <FormError message={status.error} />
        <FormSuccess message={status.ok} />
        <Field id="new_email" label="New e-mail address" error={errors.new_email?.message}>
          <Input id="new_email" type="email" autoComplete="email" aria-invalid={!!errors.new_email}
                 {...register("new_email")} />
        </Field>
        <Field id="email_current_password" label="Current password" error={errors.current_password?.message}>
          <Input id="email_current_password" type="password" autoComplete="current-password"
                 aria-invalid={!!errors.current_password} {...register("current_password")} />
        </Field>
        <div>
          <Button type="submit" loading={isSubmitting}>Send confirmation link</Button>
        </div>
      </form>
    </Panel>
  );
}
