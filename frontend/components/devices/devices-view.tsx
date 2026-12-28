"use client";

import { ImportPanel } from "@/components/devices/import-panel";
import { LinkedDevicesPanel } from "@/components/devices/linked-devices-panel";
import { PageHeader } from "@/components/page-header";
import { useAuth } from "@/components/providers/auth-provider";
import { PermissionDenied } from "@/components/ui/panel";

/** My Devices: bring readings from your own devices into your own account. Patients only. */
export function DevicesView() {
  const { user } = useAuth();
  return (
    <div className="mx-auto w-full max-w-3xl">
      <PageHeader title="My Devices" description="Add readings from your phone, watch or other devices to your own account." />
      {user && user.role !== "patient" ? (
        <PermissionDenied>Only a patient can add device readings, and only to their own account.</PermissionDenied>
      ) : (
        <div className="grid gap-6">
          <LinkedDevicesPanel />
          <ImportPanel />
        </div>
      )}
    </div>
  );
}
