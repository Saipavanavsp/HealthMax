"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useAuth } from "@/components/providers/auth-provider";
import { Button } from "@/components/ui/button";
import { Field, FormError, Input } from "@/components/ui/form";
import { ApiError } from "@/lib/api-client";
import { loginSchema, type LoginValues } from "@/lib/validation";

export function LoginForm() {
  const { login } = useAuth();
  const router = useRouter();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginValues>({ resolver: zodResolver(loginSchema) });

  async function onSubmit(values: LoginValues) {
    setFormError(null);
    try {
      await login(values.email, values.password);
      router.replace("/dashboard");
    } catch (err) {
      if (err instanceof ApiError && err.code === "email_not_verified") {
        router.replace("/verify-email");
        return;
      }
      setFormError(err instanceof ApiError ? err.message : "Could not reach the server. Check your connection.");
    }
  }

  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate className="grid gap-4" aria-label="Sign in">
      <FormError message={formError} />
      <Field id="email" label="Email" error={errors.email?.message}>
        <Input id="email" type="email" autoComplete="email" aria-invalid={!!errors.email}
               aria-describedby={errors.email ? "email-error" : undefined} {...register("email")} />
      </Field>
      <Field id="password" label="Password" error={errors.password?.message}>
        <Input id="password" type="password" autoComplete="current-password" aria-invalid={!!errors.password}
               aria-describedby={errors.password ? "password-error" : undefined} {...register("password")} />
      </Field>
      <Button type="submit" loading={isSubmitting} className="mt-2 w-full">
        Sign in
      </Button>
      <Link href="/forgot-password" className="text-sm font-medium text-trace hover:underline">
        Forgot your password?
      </Link>
      <p className="text-sm text-muted">
        New to HealthMax AI?{" "}
        <Link href="/register" className="font-medium text-trace hover:underline">
          Create an account
        </Link>
      </p>
    </form>
  );
}
