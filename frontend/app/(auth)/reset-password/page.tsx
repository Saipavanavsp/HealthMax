import type { Metadata } from "next";
import { ResetPasswordForm } from "@/components/auth/account-recovery";

export const metadata: Metadata = { title: "Choose a new password", referrer: "no-referrer" };

export default function ResetPasswordPage() {
  return (
    <>
      <h1 className="text-3xl font-semibold tracking-tight">Choose a new password</h1>
      <p className="mt-2 mb-8 text-muted">The link from your email works once.</p>
      <ResetPasswordForm />
    </>
  );
}
