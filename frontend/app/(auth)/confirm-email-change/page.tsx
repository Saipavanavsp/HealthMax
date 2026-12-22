import type { Metadata } from "next";
import { ConfirmEmailChange } from "@/components/auth/account-recovery";

export const metadata: Metadata = { title: "Confirm your new email", referrer: "no-referrer" };

export default function ConfirmEmailChangePage() {
  return (
    <>
      <h1 className="text-3xl font-semibold tracking-tight">Confirm your new email</h1>
      <p className="mt-2 mb-8 text-muted">Your account moves to this address once you confirm.</p>
      <ConfirmEmailChange />
    </>
  );
}
