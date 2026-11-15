"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Button } from "@/components/ui/button";
import { Field, FormError, FormSuccess, Input } from "@/components/ui/form";
import { Panel } from "@/components/ui/panel";
import { ApiError } from "@/lib/api-client";
import { passwordChangeSchema, type PasswordChangeValues } from "@/lib/validation";
import { userService } from "@/services/users";

export function PasswordForm() {
  const [status, setStatus] = useState<{ ok?: string; error?: string }>({});
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<PasswordChangeValues>({ resolver: zodResolver(passwordChangeSchema) });

  async function onSubmit(v: PasswordChangeValues) {
    setStatus({});
    try {
      const res = await userService.changePassword(v.current_password, v.new_password);
      reset();
      setStatus({ ok: res.message });
    } catch (err) {
      setStatus({ error: err instanceof ApiError ? err.message : "The password could not be changed." });
    }
  }

  return (
    <Panel title="Password" description="Changing your password signs out every other device.">
      <form onSubmit={handleSubmit(onSubmit)} className="grid gap-4 sm:max-w-md" noValidate>
        <FormError message={status.error} />
        <FormSuccess message={status.ok} />
        <Field id="current_password" label="Current password" error={errors.current_password?.message}>
          <Input id="current_password" type="password" autoComplete="current-password" {...register("current_password")} />
        </Field>
        <Field id="new_password" label="New password" error={errors.new_password?.message} hint="At least 12 characters, with a letter and a number.">
          <Input id="new_password" type="password" autoComplete="new-password" {...register("new_password")} />
        </Field>
        <Field id="confirm_new_password" label="Confirm new password" error={errors.confirm_password?.message}>
          <Input id="confirm_new_password" type="password" autoComplete="new-password" {...register("confirm_password")} />
        </Field>
        <div>
          <Button type="submit" loading={isSubmitting}>Change password</Button>
        </div>
      </form>
    </Panel>
  );
}
