import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn() }),
  usePathname: () => "/fall-detection",
  useSearchParams: () => new URLSearchParams(),
}));

import { Criteria } from "@/components/ml/fall-view";
import { binaryMatrix, ConfusionMatrix } from "@/components/ml/model-metrics";
import { parseSensorCsv } from "@/services/ml";
import type { FallCriterion } from "@/types/ml";

describe("parseSensorCsv", () => {
  it("reads accelerometer and gyroscope columns in any order", () => {
    const csv = "time,gyro_x,acc_z,acc_x,acc_y,gyro_y,gyro_z\n0,0.1,1,0,0,0.2,0.3\n1,0.1,0.98,0.01,0,0.2,0.3\n";
    const { acc, gyro } = parseSensorCsv(csv);
    expect(acc).toEqual([[0, 0, 1], [0.01, 0, 0.98]]);
    expect(gyro?.[0]).toEqual([0.1, 0.2, 0.3]);
  });

  it("allows accelerometer-only files", () => {
    expect(parseSensorCsv("acc_x,acc_y,acc_z\n0,0,1\n").gyro).toBeNull();
  });

  it("reports missing columns and bad numbers with the row", () => {
    expect(() => parseSensorCsv("x,y,z\n1,2,3\n")).toThrow(/acc_x/);
    expect(() => parseSensorCsv("acc_x,acc_y,acc_z\n0,0,1\n0,oops,1\n")).toThrow(/Row 3/);
    expect(() => parseSensorCsv("acc_x,acc_y,acc_z\n")).toThrow(/at least one data row/);
  });
});

describe("ConfusionMatrix", () => {
  it("prints every count, labels rows and columns, and shades by share of the true class", () => {
    render(<ConfusionMatrix matrix={[[8, 2], [1, 9]]} labels={["sitting", "standing"]} caption="20 test windows" />);
    const table = screen.getByRole("table", { name: "20 test windows" });
    expect(within(table).getAllByRole("rowheader").map((h) => h.textContent)).toEqual(["Sitting", "Standing"]);
    const cell = within(table).getByText("8");
    expect(cell).toHaveAttribute("title", "True Sitting, predicted Sitting: 8 (80.0% of Sitting)");
    // Shading = share of the true class * 42 % (the cap keeps the label at 4.5:1 in the dark theme; Phase 8).
    expect(cell.getAttribute("style")).toContain("34%"); // 0.8 share
    expect(within(table).getByText("2").getAttribute("style")).toContain("8%"); // 0.2 share
  });

  it("builds the 2x2 fall matrix from window counts", () => {
    expect(binaryMatrix({ n: 10, accuracy: 0.8, tp: 3, fn: 1, fp: 1, tn: 5 })).toEqual({
      matrix: [[5, 1], [1, 3]],
      labels: ["not a fall", "fall"],
    });
    expect(binaryMatrix({ n: 1, accuracy: 1 })).toBeNull();
  });
});

describe("Criteria", () => {
  it("explains each phase in words with its measured value and threshold", () => {
    const criteria: FallCriterion[] = [
      { name: "impact", description: "", value: 4.21, threshold: 2.5, met: true, weight: 0.4, strength: 1 },
      { name: "free_fall", description: "", value: 0.3, threshold: 0.06, met: true, weight: 0.2, strength: 1 },
      { name: "stillness", description: "", value: 0.4, threshold: 0.25, met: false, weight: 0.2, strength: 0 },
      { name: "posture", description: "", value: 88, threshold: 45, met: true, weight: 0.2, strength: 1 },
    ];
    render(<Criteria criteria={criteria} />);
    expect(screen.getByText(/Peak acceleration 4\.2 g \(threshold 2\.5 g\)/)).toBeInTheDocument();
    expect(screen.getByText(/Free-fall phase 300 ms/)).toBeInTheDocument();
    expect(screen.getAllByText("Present:")).toHaveLength(3);
    expect(screen.getByText("Not present:")).toBeInTheDocument();
  });
});
