import { describe, expect, it } from "vitest";
import { shortRows } from "./riskRows";

const rows = [
  { name: "USD", weight: 0.5 }, { name: "EUR", weight: 0.3 }, { name: "JPY", weight: 0.1 },
  { name: "GBP", weight: 0.05 }, { name: "Other", weight: 0.03 }, { name: "Not classified", weight: 0.02 },
];

describe("shortRows", () => {
  it("keeps the largest entries and adds the rest to Other", () => {
    const short = shortRows(rows, 2);
    expect(short.map((r) => r.name)).toEqual(["USD", "EUR", "Other", "Not classified"]);
    expect(short[2].weight).toBeCloseTo(0.18);
  });
  it("leaves a short list alone", () => {
    expect(shortRows(rows, 10)).toBe(rows);
  });
});
