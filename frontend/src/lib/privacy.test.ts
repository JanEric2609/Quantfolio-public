import { describe, expect, it } from "vitest";
import { isPrivateText, setPrivacyMode } from "./privacy";

describe("isPrivateText", () => {
  it("blurs amounts", () => {
    for (const t of ["1.234,56 €", "€ 12", "$1,234.50", "35.900 EUR", "12.345"]) expect(isPrivateText(t)).toBe(true);
  });
  it("keeps percentages, dates and plain numbers", () => {
    for (const t of ["+3,2 %", "12 %", "05.12.2026", "Sharpe 0,85", "2026", "+3 %"]) expect(isPrivateText(t)).toBe(false);
  });
});

describe("setPrivacyMode DOM", () => {
  it("blurs an amount next to a percentage, keeps a lone percentage, and clears when off", async () => {
    document.body.innerHTML = '<span id="a">1.234,56 € (3 %)</span><span id="b">3 %</span>';
    setPrivacyMode(true);
    expect(document.getElementById("a")!.classList.contains("privacy-blur")).toBe(true);
    expect(document.getElementById("b")!.classList.contains("privacy-blur")).toBe(false);
    setPrivacyMode(false);
    expect(document.getElementById("a")!.classList.contains("privacy-blur")).toBe(false);
  });
});
