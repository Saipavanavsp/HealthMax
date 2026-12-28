import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { ImportPreview, ImportResult } from "@/types/devices";

const previewImport = vi.fn();
const runImport = vi.fn();
const linked = vi.fn();
const link = vi.fn();
const unlink = vi.fn();
const deleteReadings = vi.fn();
const toCanvas = vi.fn(async () => undefined);
vi.mock("qrcode", () => ({ default: { toCanvas: (...a: unknown[]) => toCanvas(...(a as [])) } }));
vi.mock("@/services/devices", () => ({
  deviceService: {
    previewImport: (...a: unknown[]) => previewImport(...a),
    runImport: (...a: unknown[]) => runImport(...a),
    linked: (...a: unknown[]) => linked(...a),
    link: (...a: unknown[]) => link(...a),
    unlink: (...a: unknown[]) => unlink(...a),
    deleteReadings: (...a: unknown[]) => deleteReadings(...a),
  },
  linkPayload: (origin: string, key: string) => `healthmax://link?v=1&server=${encodeURIComponent(origin)}&key=${key}`,
}));

import { ImportPanel } from "@/components/devices/import-panel";
import { LinkedDevicesPanel } from "@/components/devices/linked-devices-panel";
import type { LinkedDevice } from "@/types/devices";

const device: LinkedDevice = {
  id: "d1", name: "Demo phone", key_prefix: "hmd_abcdef", created_at: "2026-12-28T03:00:00Z",
  last_sync_at: null, last_sync_count: null, revoked_at: null, active: true, readings: 3,
};

describe("LinkedDevicesPanel", () => {
  it("shows the new key once, as text and as a QR code", async () => {
    linked.mockResolvedValue([]);
    link.mockResolvedValueOnce({ device, key: "hmd_fictional-test-key", ingest_path: "/api/v1/devices/ingest" });
    wrap(<LinkedDevicesPanel />);
    expect(await screen.findByText("No linked devices yet")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Device name"), "Demo phone");
    await userEvent.click(screen.getByRole("button", { name: "Link a device" }));
    expect(await screen.findByTestId("device-key")).toHaveTextContent("hmd_fictional-test-key");
    expect(screen.getByRole("img", { name: "QR code with the device key" })).toBeInTheDocument();
    expect(toCanvas).toHaveBeenCalled();
    expect(String((toCanvas.mock.calls[0] as unknown[])[1])).toContain("key=hmd_fictional-test-key");
    await userEvent.click(screen.getByRole("button", { name: "I have saved the key" }));
    expect(screen.queryByTestId("device-key")).not.toBeInTheDocument();
  });

  it("unlinks, then asks separately before deleting old readings", async () => {
    linked.mockResolvedValue([device]);
    unlink.mockResolvedValueOnce({ ...device, active: false, revoked_at: "2026-12-28T04:00:00Z" });
    deleteReadings.mockResolvedValueOnce({ deleted: 3 });
    wrap(<LinkedDevicesPanel />);
    expect(await screen.findByText(/Last sync: never/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Unlink" }));
    const ask = await screen.findByRole("alertdialog", { name: "Delete old readings" });
    expect(ask).toHaveTextContent("delete the 3 readings it sent");
    expect(deleteReadings).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Delete its readings" }));
    expect(deleteReadings).toHaveBeenCalledWith("d1");
  });
});

const preview: ImportPreview = {
  file_type: "zip",
  total: 11,
  metrics: [{ metric_type: "heart_rate", label: "Heart rate", count: 2, first: "2026-12-20T02:55:00Z", last: "2026-12-20T03:00:00Z" }],
  unsupported: 1,
  unsupported_types: [{ type: "HKCategoryTypeIdentifierSleepAnalysis", count: 1 }],
  rejected: 1,
  errors: [{ row: 10, error: "Heart rate of 900 bpm is outside the accepted range" }],
  notes: ["Sleep and other Apple Health types are not imported (not supported in HealthMax)."],
  will_skip_other_app: 0,
};
const result: ImportResult = { ...preview, import_id: "i1", added: 2, skipped: 1, duplicates: 0, skipped_other_app: 0 };

function wrap(ui: React.ReactNode) {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);
}

describe("ImportPanel", () => {
  it("previews first, saves nothing until asked, then shows added / skipped / rejected", async () => {
    previewImport.mockResolvedValueOnce(preview);
    runImport.mockResolvedValueOnce(result);
    wrap(<ImportPanel />);
    const file = new File(["PK"], "export.zip", { type: "application/zip" });
    await userEvent.upload(screen.getByLabelText(/Choose a file/), file);
    expect(await screen.findByText("Preview - nothing is saved yet")).toBeInTheDocument();
    expect(screen.getByText("Heart rate")).toBeInTheDocument();
    expect(screen.getByText("1 rejected")).toBeInTheDocument();
    expect(runImport).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "Import these readings" }));
    expect(await screen.findByText("Import finished")).toBeInTheDocument();
    expect(runImport).toHaveBeenCalledWith(file);
    const box = screen.getByLabelText("Import result");
    expect(box).toHaveTextContent("Added2");
    expect(box).toHaveTextContent("Skipped1");
    expect(box).toHaveTextContent("Rejected1");
  });

  it("shows the server's reason when a file is refused", async () => {
    previewImport.mockRejectedValueOnce(new Error("The zip file contains an unsafe file path and was refused."));
    wrap(<ImportPanel />);
    await userEvent.upload(screen.getByLabelText(/Choose a file/), new File(["x"], "export.zip"));
    expect(await screen.findByText("The zip file contains an unsafe file path and was refused.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Import these readings" })).not.toBeInTheDocument();
  });
});
