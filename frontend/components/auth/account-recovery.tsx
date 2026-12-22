"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { useForm } from "react-hook-form";
import { Button } from "@/components/ui/button";
import { Field, FormError, Input } from "@/components/ui/form";
import { ApiError, fieldErrors } from "@/lib/api-client";
import { clearLinkToken, noSubscription, readLinkToken } from "@/lib/link-token";
import {
  emailOnlySchema,
  passwordResetSchema,
  type EmailOnlyValues,
  type PasswordResetValues,
} from "@/lib/validation";
import { authService } from "@/services/auth";

const OFFLINE = "Could not reach the server. Check your connection.";

function Notice({ children }: { children: React.ReactNode }) {
  return (
    <p role="status" className="rounded-xl border border-line bg-surface px-4 py-3 text-sm">
      {children}
    </p>
  );
}

/** "Send me a link" form, shared by password reset and resending the confirmation link. The answer never reveals
 *  whether an account exists. */
export function EmailLinkForm({ purpose }: { purpose: "reset" | "verify" }) {
  const [sent, setSent] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<EmailOnlyValues>({ resolver: zodResolver(emailOnlySchema) });

  async function onSubmit({ email }: EmailOnlyValues) {
    setFormError(null);
    try {
      const r =
        purpose === "reset"
          ? await authService.requestPasswordReset(email)
          : await authService.requestVerification(email);
      setSent(r.message);
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : OFFLINE);
    }
  }

  if (sent) return <Notice>{sent}</Notice>;
  return (
    <form
      onSubmit={handleSubmit(onSubmit)}
      noValidate
      className="grid gap-4"
      aria-label={purpose === "reset" ? "Request a password reset link" : "Resend the confirmation link"}
    >
      <FormError message={formError} />
      <Field id="email" label="Email" error={errors.email?.message}>
        <Input id="email" type="email" autoComplete="email" aria-invalid={!!errors.email}
               aria-describedby={errors.email ? "email-error" : undefined} {...register("email")} />
      </Field>
      <Button type="submit" loading={isSubmitting} className="w-full">
        {purpose === "reset" ? "Send reset link" : "Send a new link"}
      </Button>
    </form>
  );
}

/** The link's token: undefined while server-rendering, then the token from the fragment (or null). */
function useLinkToken(): string | null | undefined {
  return useSyncExternalStore<string | null | undefined>(noSubscription, readLinkToken, () => undefined);
}

export function ResetPasswordForm() {
  const fromLink = useLinkToken();
  const [used, setUsed] = useState<string | null>(null); // kept after the fragment is cleared on submit
  const token = used ?? fromLink;
  const [done, setDone] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<PasswordResetValues>({ resolver: zodResolver(passwordResetSchema) });

  async function onSubmit(values: PasswordResetValues) {
    if (!token) return;
    setUsed(token);
    clearLinkToken(); // single use: drop it from the address bar and history
    setFormError(null);
    try {
      setDone((await authService.confirmPasswordReset(token, values.new_password)).message);
    } catch (err) {
      const fields = fieldErrors(err);
      if (fields.new_password) setError("new_password", { message: fields.new_password });
      else setFormError(err instanceof ApiError ? err.message : OFFLINE);
    }
  }

  if (token === undefined) return null;
  if (done)
    return (
      <div className="grid gap-4">
        <Notice>{done}</Notice>
        <Link href="/login" className="font-medium text-trace hover:underline">Sign in</Link>
      </div>
    );
  if (token === null)
    return (
      <div className="grid gap-4">
        <FormError message="This link is incomplete or invalid. Request a new one." />
        <EmailLinkForm purpose="reset" />
      </div>
    );
  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate className="grid gap-4" aria-label="Choose a new password">
      <FormError message={formError} />
      {formError && (
        <Link href="/forgot-password" className="text-sm font-medium text-trace hover:underline">
          Request a new link
        </Link>
      )}
      <Field id="new_password" label="New password" error={errors.new_password?.message}
             hint="At least 12 characters, with a letter and a number.">
        <Input id="new_password" type="password" autoComplete="new-password" aria-invalid={!!errors.new_password}
               aria-describedby="new_password-hint" {...register("new_password")} />
      </Field>
      <Field id="confirm_password" label="Confirm new password" error={errors.confirm_password?.message}>
        <Input id="confirm_password" type="password" autoComplete="new-password"
               aria-invalid={!!errors.confirm_password} {...register("confirm_password")} />
      </Field>
      <p className="text-sm text-muted">Changing your password signs you out on every device.</p>
      <Button type="submit" loading={isSubmitting} className="w-full">
        Set new password
      </Button>
    </form>
  );
}

/** Confirms an e-mail change. Unlike address verification this needs a click: confirming signs out every device,
 *  so a link preview or scanner that runs the page must not trigger it. */
export function ConfirmEmailChange() {
  const fromLink = useLinkToken();
  const [used, setUsed] = useState<string | null>(null);
  const token = used ?? fromLink;
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; message: string } | null>(null);

  async function confirm() {
    if (!token) return;
    setUsed(token);
    clearLinkToken();
    setBusy(true);
    try {
      setResult({ ok: true, message: (await authService.confirmEmailChange(token)).message });
    } catch (err) {
      setResult({ ok: false, message: err instanceof ApiError ? err.message : OFFLINE });
    } finally {
      setBusy(false);
    }
  }

  if (token === undefined) return null;
  if (result?.ok)
    return (
      <div className="grid gap-4">
        <Notice>{result.message}</Notice>
        <Link href="/login" className="font-medium text-trace hover:underline">Sign in</Link>
      </div>
    );
  if (token === null || result)
    return (
      <div className="grid gap-4">
        <FormError message={result?.message ?? "This link is incomplete or invalid."} />
        <p className="text-sm text-muted">Sign in with your current address and request the change again in Settings.</p>
        <Link href="/login" className="font-medium text-trace hover:underline">Sign in</Link>
      </div>
    );
  return (
    <div className="grid gap-4">
      <p className="text-sm text-muted">
        Confirming moves your account to this address and signs you out on every device.
      </p>
      <Button type="button" onClick={confirm} loading={busy} className="w-full">
        Confirm new address
      </Button>
    </div>
  );
}

export function VerifyEmail() {
  const token = useLinkToken();
  const started = useRef(false); // one confirmation per page load, also under StrictMode's double effects
  const [result, setResult] = useState<{ ok: boolean; message: string } | null>(null);

  useEffect(() => {
    if (!token || started.current) return;
    started.current = true;
    clearLinkToken();
    authService
      .confirmEmail(token)
      .then((r) => setResult({ ok: true, message: r.message }))
      .catch((err) => setResult({ ok: false, message: err instanceof ApiError ? err.message : OFFLINE }));
  }, [token]);

  if (token === undefined) return null;
  if (result?.ok)
    return (
      <div className="grid gap-4">
        <Notice>{result.message}</Notice>
        <Link href="/login" className="font-medium text-trace hover:underline">Sign in</Link>
      </div>
    );
  if (token && !result) return <Notice>Confirming your e-mail address…</Notice>;
  return (
    <div className="grid gap-4">
      {result ? (
        <FormError message={result.message} />
      ) : (
        <Notice>
          We sent a confirmation link to your e-mail address. Open it to activate your account. The link works once
          and expires; you can ask for a new one below.
        </Notice>
      )}
      <EmailLinkForm purpose="verify" />
    </div>
  );
}
