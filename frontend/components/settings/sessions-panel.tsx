"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/form";
import { Badge, Panel, Skeleton } from "@/components/ui/panel";
import { formatDateTime } from "@/lib/utils";
import { authService } from "@/services/auth";

function describeAgent(ua: string | null): string {
  if (!ua) return "Unknown device";
  const browser = /Edg\//.test(ua) ? "Edge" : /Chrome\//.test(ua) ? "Chrome" : /Firefox\//.test(ua) ? "Firefox" : /Safari\//.test(ua) ? "Safari" : null;
  const os = /Windows/.test(ua) ? "Windows" : /Mac OS X/.test(ua) ? "macOS" : /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Linux/.test(ua) ? "Linux" : null;
  return browser && os ? `${browser} on ${os}` : ua.slice(0, 60);
}

export function SessionsPanel() {
  const qc = useQueryClient();
  const { data, isLoading, error } = useQuery({ queryKey: ["sessions"], queryFn: authService.sessions });
  const revoke = useMutation({
    mutationFn: authService.revokeSession,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sessions"] });
      void qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
  });

  return (
    <Panel title="Signed-in devices" description="Sign out any device you do not recognise.">
      <div id="sessions" className="scroll-mt-8" />
      {isLoading && <Skeleton className="h-20" />}
      {error && <FormError message="Sessions could not be loaded." />}
      {revoke.error && <FormError message="That session could not be signed out. Try again." />}
      {data && (
        <ul className="divide-y divide-line text-sm">
          {data.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div>
                <p className="flex items-center gap-2 font-medium">
                  {describeAgent(s.user_agent)} {s.current && <Badge tone="ok">This device</Badge>}
                </p>
                <p className="text-muted">
                  Signed in {formatDateTime(s.started_at)}
                  {s.ip_address ? `, from ${s.ip_address}` : ""}. Expires {formatDateTime(s.expires_at)}.
                </p>
              </div>
              {!s.current && (
                <Button variant="secondary" size="sm" loading={revoke.isPending && revoke.variables === s.id}
                        onClick={() => revoke.mutate(s.id)}>
                  Sign out device
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
