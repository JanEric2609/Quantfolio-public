import { describe, expect, it } from "vitest";
import { skippedAreTooSmall } from "./skippedAreTooSmall";

describe("skippedAreTooSmall", () => {
  it("collapses tiny drifts and unfundable buys", () => {
    expect(skippedAreTooSmall([{ reason: "below minimum ticket (€4 < €362)" }, { reason: "unfundable — €0" }])).toBe(true);
  });
  it("keeps real failures open", () => {
    expect(skippedAreTooSmall([{ reason: "no current price" }])).toBe(false);
  });
});
