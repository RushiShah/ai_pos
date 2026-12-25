import { describe, expect, it } from "vitest";
import { code128, PATTERNS } from "./barcode";

describe("Code 128 for labels", () => {
  it("has a complete symbol table", () => {
    expect(new Set(PATTERNS).size).toBe(107);
    const width = (p: string) => [...p].reduce((a, b) => a + Number(b), 0);
    expect(PATTERNS.slice(0, 106).every((p) => width(p) === 11 && p.length === 6)).toBe(true);
    expect(width(PATTERNS[106])).toBe(13);
  });
  it("frames the text with start, checksum and stop", () => {
    // A is value 33: checksum (104 + 33) % 103 = 34
    expect(code128("A")).toBe(PATTERNS[104] + PATTERNS[33] + PATTERNS[34] + PATTERNS[106]);
  });
  it("refuses text it cannot draw", () => {
    expect(code128("né")).toBeNull();
    expect(code128("")).toBeNull();
  });
});
