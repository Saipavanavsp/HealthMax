import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { LabReview } from "@/types/lab";

const labReview = vi.fn();
const confirmLabReview = vi.fn();
vi.mock("@/services/documents", () => ({
  documentService: {
    labReview: (...a: unknown[]) => labReview(...a),
    confirmLabReview: (...a: unknown[]) => confirmLabReview(...a),
    extractLabReview: vi.fn(),
    labTests: async () => [{ test_key: "blood_glucose", label: "Blood glucose", kind: "compare", units: ["mg/dL", "mmol/L"], device_unit: "mg/dL" }],
  },
}));

import { LabReviewPanel } from "@/components/documents/lab-review-panel";

const value = {
  test_key: "blood_glucose", label: "Blood glucose", kind: "compare" as const,
  extracted_value: 110, extracted_unit: "mg/dL", reference_range: "70 - 99", source_page: 1, note: null,
  value: null, unit: null, measured_at: null, accepted_units: ["mg/dL", "mmol/L"],
  description: null, description_source: null, description_checked_on: null,
};

const pending: LabReview = {
  document_id: "d1", available: true, processing: false, can_confirm: true,
  review: { status: "needs_review", is_demo: false, collected_at_extracted: "2026-12-28T02:45:00Z", collected_at_text: "Sample collected: 28/12/2026 08:15", collected_at: null, extraction_note: null, confirmed_at: null },
  values: [value], comparisons: [],
  settings: { window_minutes: 30, note: "These are display settings that decide when a difference is pointed out. They are not medical limits.", rules: {} },
  timezone: "Asia/Kolkata", collected_local: "2026-12-28T08:15",
  primary_label: "Lab report (primary)", disclaimer: "The lab report is used as the primary value. Ask your doctor if you are unsure.",
};

function wrap(ui: React.ReactNode) {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);
}

describe("LabReviewPanel", () => {
  it("shows the values read from the report for confirmation and compares nothing yet", async () => {
    labReview.mockResolvedValueOnce(pending);
    wrap(<LabReviewPanel documentId="d1" />);
    expect(await screen.findByText("Needs your confirmation")).toBeInTheDocument();
    expect(screen.getByLabelText("Blood glucose value")).toHaveValue("110");
    expect(screen.getByText("Reference range printed on the report: 70 - 99")).toBeInTheDocument();
    expect(screen.getByLabelText(/Sample collected/)).toHaveValue("2026-12-28T08:15");
    expect(screen.queryByText("Lab report (primary)")).not.toBeInTheDocument();
  });

  it("confirms and then shows the lab report first as the primary value", async () => {
    labReview.mockResolvedValueOnce(pending);
    confirmLabReview.mockResolvedValueOnce({
      ...pending,
      review: { ...pending.review!, status: "confirmed", collected_at: "2026-12-28T02:45:00Z" },
      values: [{ ...value, value: 110, unit: "mg/dL" }],
      comparisons: [{
        test_key: "blood_glucose", label: "Blood glucose", unit: "mg/dL", status: "matched", message: null,
        report_value: 110, measured_at: "2026-12-28T02:45:00Z", device_value: 132, device_measured_at: "2026-12-28T02:55:00Z",
        device_source: "device", difference: 22, percent: 20, at_or_above_setting: true,
        summary: "Lab report: 110 mg/dL. Device: 132 mg/dL. Difference: 22 mg/dL (20%).",
      }],
    });
    wrap(<LabReviewPanel documentId="d1" />);
    await userEvent.click(await screen.findByRole("button", { name: "Confirm values" }));
    expect(confirmLabReview).toHaveBeenCalledWith("d1", {
      collected_at: "2026-12-28T08:15", is_demo: false, values: [{ test_key: "blood_glucose", value: 110, unit: "mg/dL" }],
    });
    const primary = await screen.findByText("Lab report (primary)");
    const device = screen.getByText("Device");
    expect(primary.compareDocumentPosition(device) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByText(/\+22 mg\/dL \(20\.0%\)/)).toBeInTheDocument();
    expect(screen.getByText("At or above the display setting")).toBeInTheDocument();
  });

  it("says when no device reading is near and labels demo data", async () => {
    labReview.mockResolvedValueOnce({
      ...pending,
      review: { ...pending.review!, status: "confirmed", is_demo: true },
      comparisons: [{
        test_key: "blood_glucose", label: "Blood glucose", unit: "mg/dL", status: "no_match", message: "No device reading found near this time",
        report_value: 110, measured_at: "2026-12-28T02:45:00Z", device_value: null, device_measured_at: null, device_source: null,
        difference: null, percent: null, at_or_above_setting: false, summary: null,
      }],
    });
    wrap(<LabReviewPanel documentId="d1" />);
    expect(await screen.findByText("No device reading found near this time")).toBeInTheDocument();
    expect(screen.getAllByText("Demo data").length).toBeGreaterThan(0);
    expect(screen.getByText("Device (simulated)")).toBeInTheDocument();
  });

  it("labels lab-only tests and says when no range is printed", async () => {
    labReview.mockResolvedValueOnce({
      ...pending,
      values: [{ ...value, test_key: "tsh", label: "TSH (thyroid-stimulating hormone)", kind: "lab_only", extracted_value: 2.1, extracted_unit: "mIU/L", reference_range: null, accepted_units: ["mIU/L"], description: "Measures thyroid-stimulating hormone.", description_source: "https://medlineplus.gov/lab-tests/tsh-thyroid-stimulating-hormone-test/", description_checked_on: "2026-12-28" }],
    });
    wrap(<LabReviewPanel documentId="d1" />);
    expect(await screen.findByText("Lab report only - no device reading to compare")).toBeInTheDocument();
    expect(screen.getByText("Range not given in this report")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Source: MedlinePlus" })).toHaveAttribute("href", "https://medlineplus.gov/lab-tests/tsh-thyroid-stimulating-hormone-test/");
    expect(screen.queryByLabelText(/Measured at/)).not.toBeInTheDocument();
  });

  it("is read-only for someone who cannot confirm", async () => {
    labReview.mockResolvedValueOnce({ ...pending, can_confirm: false });
    wrap(<LabReviewPanel documentId="d1" />);
    expect(await screen.findByText("Only the patient can confirm these values.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm values" })).not.toBeInTheDocument();
    expect(screen.getByLabelText("Blood glucose value")).toBeDisabled();
  });
});
