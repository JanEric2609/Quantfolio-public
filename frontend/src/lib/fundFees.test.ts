import { describe, expect, it } from "vitest";
import { feesOver, fundFees } from "./fundFees";

describe("fund fees", () => {
  it("compounds the difference the fee makes", () => {
    expect(feesOver(1000, 0, 10)).toBeCloseTo(0);
    expect(feesOver(1000, 0.2, 1)).toBeCloseTo(2);
    expect(feesOver(1000, 0.2, 10)).toBeCloseTo(1000 * (1.05 ** 10 - 1.048 ** 10));
  });

  it("sums known funds and counts funds whose cost is unknown, not shares", () => {
    const out = fundFees([
      { current_value: 1000, asset_type: "etf", ter_pct: 0.2 },
      { current_value: 500, asset_type: "etf", ter_pct: null },
      { current_value: 500, asset_type: "stock", ter_pct: null },
    ]);
    expect(out?.perYear).toBeCloseTo(2);
    expect(out?.unknown).toBe(1);
    expect(fundFees([{ current_value: 100, asset_type: "stock" }])).toBeNull();
  });
});
