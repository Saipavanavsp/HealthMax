"use client";

import { useQuery } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import Link from "next/link";
import { useLive } from "@/components/providers/live-provider";
import { cn } from "@/lib/utils";
import { notificationService } from "@/services/notifications";

const LIVE_LABEL = { live: "Live updates on", connecting: "Connecting live updates", reconnecting: "Reconnecting live updates", off: "Live updates off" } as const;

/** Unread count (kept current by live events; polled every minute only while the live stream is down). */
export function NotificationBell({ className }: { className?: string }) {
  const { status } = useLive();
  const q = useQuery({
    queryKey: ["notifications-unread"],
    queryFn: notificationService.unread,
    refetchInterval: status === "live" ? false : 60_000,
  });
  const n = q.data?.unread ?? 0;
  return (
    <Link
      href="/notifications"
      className={cn("relative inline-flex size-9 items-center justify-center rounded-full hover:bg-surface", className)}
      aria-label={`Notifications: ${n} unread. ${LIVE_LABEL[status]}.`}
      title={LIVE_LABEL[status]}
    >
      <Bell className="size-4" aria-hidden />
      {n > 0 && (
        <span className="absolute -right-0.5 -top-0.5 min-w-4 rounded-full bg-danger px-1 text-center text-[10px] font-semibold leading-4 text-white">
          {n > 99 ? "99+" : n}
        </span>
      )}
      <span
        aria-hidden
        className={cn("absolute bottom-1 right-1 size-1.5 rounded-full", status === "live" ? "bg-ok" : status === "off" ? "bg-transparent" : "bg-warn")}
      />
    </Link>
  );
}
