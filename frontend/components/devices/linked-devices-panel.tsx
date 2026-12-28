"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import QRCode from "qrcode";
import { useEffect, useId, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { FormError, Input, Label } from "@/components/ui/form";
import { Badge, EmptyState, LoadingState, Panel } from "@/components/ui/panel";
import { useToast } from "@/components/ui/toast";
import { formatDateTime } from "@/lib/utils";
import { deviceService, linkPayload } from "@/services/devices";
import type { LinkedDevice, LinkedDeviceCreated } from "@/types/devices";

/**
 * Link a device: the server makes a key that can only ADD readings to this account. It is shown once, as text and
 * as a QR code for the HealthMax Sync app; only its hash is stored. Unlinking stops the key at once; deleting the
 * readings it sent is a separate question.
 */
export function LinkedDevicesPanel() {
  const qc = useQueryClient();
  const toast = useToast();
  const nameId = useId();
  const [name, setName] = useState("");
  const [created, setCreated] = useState<LinkedDeviceCreated | null>(null);
  const [askDelete, setAskDelete] = useState<LinkedDevice | null>(null);
  const [error, setError] = useState<string | null>(null);
  const list = useQuery({ queryKey: ["linked-devices"], queryFn: deviceService.linked });
  const refresh = () => qc.invalidateQueries({ queryKey: ["linked-devices"] });

  const link = useMutation({
    mutationFn: () => deviceService.link(name.trim()),
    onSuccess: (c) => {
      setCreated(c);
      setName("");
      setError(null);
      refresh();
    },
    onError: (e: Error) => setError(e.message),
  });
  const unlink = useMutation({
    mutationFn: (d: LinkedDevice) => deviceService.unlink(d.id),
    onSuccess: (d) => {
      toast(`${d.name} unlinked. Its key no longer works.`);
      setAskDelete(d.readings > 0 ? d : null);
      refresh();
    },
    onError: (e: Error) => setError(e.message),
  });
  const remove = useMutation({
    mutationFn: (d: LinkedDevice) => deviceService.deleteReadings(d.id),
    onSuccess: (r) => {
      toast(`${r.deleted} readings deleted`);
      setAskDelete(null);
      refresh();
      qc.invalidateQueries({ queryKey: ["overview"] });
      qc.invalidateQueries({ queryKey: ["measurements"] });
    },
    onError: (e: Error) => setError(e.message),
  });

  return (
    <Panel title="Linked devices" description="A linked device can only add readings to your account. It cannot read, change or delete anything.">
      <div className="grid gap-5">
        {created ? (
          <KeyOnce created={created} onDone={() => setCreated(null)} />
        ) : (
          <form
            className="grid gap-2 sm:grid-cols-[1fr_auto] sm:items-end"
            onSubmit={(e) => {
              e.preventDefault();
              if (name.trim()) link.mutate();
            }}
          >
            <div>
              <Label htmlFor={nameId}>Device name</Label>
              <Input id={nameId} value={name} maxLength={80} placeholder="e.g. My Android phone" onChange={(e) => setName(e.target.value)} />
            </div>
            <Button type="submit" loading={link.isPending} disabled={!name.trim()} className="w-full sm:w-auto">
              Link a device
            </Button>
          </form>
        )}
        <FormError message={error} />

        {askDelete && (
          <div role="alertdialog" aria-label="Delete old readings" className="grid gap-3 rounded-xl border border-line p-4 text-sm">
            <p>
              <strong>{askDelete.name}</strong> is unlinked. Do you also want to delete the {askDelete.readings} readings it sent?
              This cannot be undone.
            </p>
            <div className="flex flex-wrap gap-2">
              <Button variant="danger" size="sm" loading={remove.isPending} onClick={() => remove.mutate(askDelete)}>
                Delete its readings
              </Button>
              <Button variant="secondary" size="sm" onClick={() => setAskDelete(null)}>
                Keep the readings
              </Button>
            </div>
          </div>
        )}

        {list.isLoading ? (
          <LoadingState label="Loading devices" />
        ) : (list.data ?? []).length === 0 ? (
          <EmptyState title="No linked devices yet" />
        ) : (
          <ul className="grid gap-2">
            {(list.data ?? []).map((d) => (
              <li key={d.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line px-4 py-3 text-sm">
                <div className="min-w-0">
                  <p className="font-medium">
                    {d.name} {d.active ? <Badge tone="ok">Linked</Badge> : <Badge>Unlinked</Badge>}
                  </p>
                  <p className="text-xs text-muted">
                    Last sync: {d.last_sync_at ? formatDateTime(d.last_sync_at) : "never"} · {d.readings} readings · key {d.key_prefix}…
                  </p>
                </div>
                {d.active ? (
                  <Button variant="secondary" size="sm" loading={unlink.isPending && unlink.variables?.id === d.id} onClick={() => unlink.mutate(d)}>
                    Unlink
                  </Button>
                ) : (
                  d.readings > 0 && (
                    <Button variant="ghost" size="sm" onClick={() => setAskDelete(d)}>
                      Delete its readings…
                    </Button>
                  )
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </Panel>
  );
}

function KeyOnce({ created, onDone }: { created: LinkedDeviceCreated; onDone: () => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const toast = useToast();
  const payload = linkPayload(typeof window === "undefined" ? "" : window.location.origin, created.key);
  useEffect(() => {
    if (canvas.current) void QRCode.toCanvas(canvas.current, payload, { width: 220, margin: 2, errorCorrectionLevel: "M" });
  }, [payload]);
  return (
    <div className="grid gap-3 rounded-xl border border-line p-4" aria-label="New device key">
      <p className="text-sm font-semibold">Key for {created.device.name}: shown only once</p>
      <p className="text-xs text-muted">
        Scan the QR code in the HealthMax Sync app, or paste the key. It cannot be shown again; if you lose it, unlink
        the device and link it again.
      </p>
      <canvas ref={canvas} className="size-[220px] self-center rounded-lg bg-white" role="img" aria-label="QR code with the device key" />
      <code className="break-all rounded-lg bg-surface px-3 py-2 text-xs" data-testid="device-key">
        {created.key}
      </code>
      <div className="flex flex-wrap gap-2">
        <Button
          variant="secondary"
          size="sm"
          onClick={() => void navigator.clipboard?.writeText(created.key).then(() => toast("Key copied"))}
        >
          Copy key
        </Button>
        <Button size="sm" onClick={onDone}>
          I have saved the key
        </Button>
      </div>
    </div>
  );
}
