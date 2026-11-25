import type { Metadata } from "next";
import { VerifyEmail } from "@/components/auth/account-recovery";

export const metadata: Metadata = { title: "Confirm your email", referrer: "no-referrer" };

export default function VerifyEmailPage() {
  return (
    <>
      <h1 className="text-3xl font-semibold tracking-tight">Confirm your email</h1>
      <p className="mt-2 mb-8 text-muted">Your account becomes usable once you open the link we sent you.</p>
      <VerifyEmail />
    </>
  );
}
