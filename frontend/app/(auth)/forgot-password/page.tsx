import type { Metadata } from "next";
import Link from "next/link";
import { EmailLinkForm } from "@/components/auth/account-recovery";

export const metadata: Metadata = { title: "Reset your password" };

export default function ForgotPasswordPage() {
  return (
    <>
      <h1 className="text-3xl font-semibold tracking-tight">Reset your password</h1>
      <p className="mt-2 mb-8 text-muted">
        Enter the email you registered with. If it belongs to an account, we will send a single-use link that expires
        after a short time.
      </p>
      <EmailLinkForm purpose="reset" />
      <p className="mt-6 text-sm text-muted">
        Remembered it?{" "}
        <Link href="/login" className="font-medium text-trace hover:underline">
          Sign in
        </Link>
      </p>
    </>
  );
}
