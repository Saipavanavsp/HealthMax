import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Phase 7 Stage 10: the Models page showed "\u00e2\u20ac\u201d" (a UTF-8 em dash decoded as Windows-1252) for missing values.
// Guard every UI source file against that kind of mis-encoded text.
const ROOTS = ["app", "components", "lib", "services", "types"];
const MOJIBAKE = /[\u00c2\u00c3\u00e2][\u0080-\u00bf\u2010-\u203a\u20ac\u2122\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u0192\u02c6\u02dc]/;

function sources(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) return sources(p);
    return /\.(tsx?|css)$/.test(e.name) ? [p] : [];
  });
}

describe("source text encoding", () => {
  it("contains no mis-encoded (mojibake) characters", () => {
    const files = ROOTS.flatMap((r) => sources(path.resolve(__dirname, "..", "..", r)));
    expect(files.length).toBeGreaterThan(50);
    const bad = files.filter((f) => MOJIBAKE.test(fs.readFileSync(f, "utf8"))).map((f) => path.relative(process.cwd(), f));
    expect(bad).toEqual([]);
  });
});
