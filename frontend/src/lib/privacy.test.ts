import { describe, expect, it } from "vitest";
import { isPrivateText } from "./privacy";

describe("isPrivateText", () => {
  it("blurs amounts", () => {
    for (const t of ["1.234,56 €", "€ 12", "$1,234.50", "35.900 EUR", "12.345"]) expect(isPrivateText(t)).toBe(true);
  });
  it("keeps percentages, dates and plain numbers", () => {
    for (const t of ["+3,2 %", "12 %", "05.12.2026", "Sharpe 0,85", "2026", "(€120, 3%)"]) expect(isPrivateText(t)).toBe(false);
  });
});
