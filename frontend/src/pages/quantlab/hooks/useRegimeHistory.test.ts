import { describe, expect, it } from "vitest";
import { regimeRuns } from "./useRegimeHistory";

const e = (ts: string, label: string) => ({ ts, label, score: 0, source: "jump" });

describe("regimeRuns", () => {
  it("collapses consecutive days of one state into a run", () => {
    const runs = regimeRuns([
      e("2026-01-01T00:00:00Z", "bull"),
      e("2026-01-02T00:00:00Z", "bull"),
      e("2026-01-05T00:00:00Z", "bear"),
      e("2026-01-06T00:00:00Z", "bull"),
    ]);
    expect(runs.map((r) => [r.label, r.days])).toEqual([["bull", 2], ["bear", 1], ["bull", 1]]);
  });

  it("is empty for no history", () => {
    expect(regimeRuns([])).toEqual([]);
  });
});
