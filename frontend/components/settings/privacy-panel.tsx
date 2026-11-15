"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useAuth } from "@/components/providers/auth-provider";
import { Button } from "@/components/ui/button";
import { Field, FormError, Input } from "@/components/ui/form";
import { Panel } from "@/components/ui/panel";
import { ApiError, setAccessToken } from "@/lib/api-client";
import { userService } from "@/services/users";

export function PrivacyPanel() {
  const router = useRouter();
  const { logout } = useAuth();
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [password, setPassword] = useState("");
  const [typed, setTyped] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  async function exportData() {
    setExporting(true);
    setExportError(null);
    try {
      await userService.exportData();
    } catch {
      setExportError("Your data could not be exported. Try again.");
    } finally {
      setExporting(false);
    }
  }

  async function deleteAccount(e: React.FormEvent) {
    e.preventDefault();
    setDeleting(true);
    setDeleteError(null);
    try {
      await userService.deleteAccount(password);
      setAccessToken(null);
      await logout().catch(() => undefined);
      router.replace("/");
    } catch (err) {
      setDeleteError(err instanceof ApiError ? err.message : "The account could not be deleted.");
    } finally {
      setDeleting(false);
    }
  }

  return (
    <Panel title="Your data" description="Download a copy of everything stored about you, or delete your account.">
      <div className="grid gap-6">
        <div>
          <Button variant="secondary" onClick={exportData} loading={exporting}>Download my data (JSON)</Button>
          <FormError message={exportError} />
        </div>
        <div className="border-t border-line pt-5">
          <h3 className="font-semibold text-danger">Delete account</h3>
          <p className="mt-1 max-w-prose text-sm text-muted">
            Your profile, care team links and personal details are erased and you are signed out everywhere. Security
            audit entries are kept without your name or email. This cannot be undone.
          </p>
          {!confirming ? (
            <Button variant="danger" className="mt-3" onClick={() => setConfirming(true)}>Delete my account</Button>
          ) : (
            <form onSubmit={deleteAccount} className="mt-4 grid max-w-md gap-3">
              <FormError message={deleteError} />
              <Field id="delete-password" label="Your password">
                <Input id="delete-password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
              </Field>
              <Field id="delete-confirm" label="Type DELETE to confirm">
                <Input id="delete-confirm" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
              </Field>
              <div className="flex gap-2">
                <Button type="submit" variant="danger" loading={deleting} disabled={typed !== "DELETE" || !password}>
                  Permanently delete account
                </Button>
                <Button type="button" variant="ghost" onClick={() => setConfirming(false)}>Keep my account</Button>
              </div>
            </form>
          )}
        </div>
      </div>
    </Panel>
  );
}
