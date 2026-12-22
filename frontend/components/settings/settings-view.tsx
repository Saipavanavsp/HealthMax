"use client";

import { NotificationPreferencesPanel } from "@/components/notifications/notifications-view";
import { PageHeader } from "@/components/page-header";
import { useAuth } from "@/components/providers/auth-provider";
import { CareTeamPanel } from "./care-team-panel";
import { EmailForm } from "./email-form";
import { PasswordForm } from "./password-form";
import { PrivacyPanel } from "./privacy-panel";
import { ProfileForm } from "./profile-form";
import { SessionsPanel } from "./sessions-panel";

export function SettingsView() {
  const { user } = useAuth();
  if (!user) return null;
  return (
    <>
      <PageHeader title="Settings" description="Your profile, who can see your data, and how you sign in." />
      <div className="grid gap-6">
        <ProfileForm key={user.id} user={user} />
        {user.role !== "admin" && <CareTeamPanel user={user} />}
        <div id="notifications" className="scroll-mt-20"><NotificationPreferencesPanel /></div>
        <SessionsPanel />
        <EmailForm currentEmail={user.email} />
        <PasswordForm />
        <PrivacyPanel />
      </div>
    </>
  );
}
