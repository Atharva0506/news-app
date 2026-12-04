import { describe, expect, it } from "vitest";
import { biasLevel } from "@/lib/bias";

describe("biasLevel", () => {
  it("has no label for articles without a score", () => {
    expect(biasLevel(undefined)).toBeNull();
    expect(biasLevel(null)).toBeNull();
    expect(biasLevel(Number.NaN)).toBeNull();
  });

  it("maps the 0-1 slant score to a level, not a direction", () => {
    expect(biasLevel(0)).toBe("low bias");
    expect(biasLevel(0.5)).toBe("some bias");
    expect(biasLevel(0.9)).toBe("high bias");
  });
});
