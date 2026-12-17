import { describe, expect, it } from "vitest";
import { fxNote } from "./OverviewView";

describe("fxNote", () => {
  it("says nothing without a rate", () => {
    expect(fxNote(null)).toBe("");
    expect(fxNote(undefined)).toBe("");
  });

  it("names the rate and its age", () => {
    expect(fxNote({ eur_per_usd: 0.8512, as_of: "2026-12-16", age_days: 0 })).toBe("; USD at 0.8512 EUR (today)");
    const old = fxNote({ eur_per_usd: 0.85, as_of: "2026-12-12", age_days: 4 });
    expect(old).toContain("USD at 0.8500 EUR (rate of ");
  });
});
