import { describe, expect, it } from "vitest";
import { skippedAreTooSmall } from "./skippedAreTooSmall";

describe("skippedAreTooSmall", () => {
  it.each([
    "below minimum ticket (€4 < €362)",
    "unfundable — €0 available",
    "target weight already met (holding €1 ≥ target €1)",
    "nothing held to sell",
    "sell target €1 is at or above the current €1 position — treated as hold",
    "sell cap exhausted (ADR 0013)",
  ])("treats %s as nothing to act on", (reason) => {
    expect(skippedAreTooSmall([{ reason }])).toBe(true);
  });
  it("keeps real failures open", () => {
    expect(skippedAreTooSmall([{ reason: "no current price" }])).toBe(false);
  });
});
