import { describe, expect, it } from "vitest";
import { summariseMonths } from "./EarlierMonths";
import type { StoredPlanAction } from "../../lib/api";

const a = (month: string, status: string, amount_eur = 100, kind = "savings_plan"): StoredPlanAction => ({
  id: `${month}-${status}-${amount_eur}-${kind}`, month, sleeve: "core", kind, amount_eur, instrument: "X", status,
});

describe("summariseMonths", () => {
  it("counts fulfilled steps per month, newest first, without the current month or one-offs", () => {
    const out = summariseMonths(
      [a("2026-09", "fulfilled"), a("2026-09", "open"), a("2026-10", "open"), a("2026-08", "fulfilled", 50), a("2026-09", "open", 999, "one_off")],
      "2026-10",
    );
    expect(out).toEqual([
      { month: "2026-09", done: 1, total: 2, amountEur: 200 },
      { month: "2026-08", done: 1, total: 1, amountEur: 50 },
    ]);
  });
});
