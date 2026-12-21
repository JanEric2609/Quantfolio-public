import { describe, expect, it } from "vitest";
import { euroWeights, resolveLatestPrice } from "./HoldingsTable";

describe("resolveLatestPrice", () => {
  it("prefers the live quote price when available", () => {
    expect(resolveLatestPrice(190.5, "150.00")).toBe(190.5);
  });

  it("falls back to avg_buy_price when no live quote", () => {
    expect(resolveLatestPrice(undefined, "150.00")).toBe(150.0);
  });

  it("returns null when neither a quote nor a known avg_buy_price exists", () => {
    expect(resolveLatestPrice(undefined, null)).toBeNull();
  });
});

describe("euroWeights", () => {
  it("weighs a foreign-quoted line by its euro value, not its quote-currency value", () => {
    const rows = [
      { isin: "A", marketValue: 100, valueCurrency: "EUR" },
      { isin: "B", marketValue: 150, valueCurrency: "CAD" },
    ];
    const weights = euroWeights(rows, new Map([["A", 100], ["B", 100]]));
    expect(weights[0]).toBeCloseTo(0.5);
    expect(weights[1]).toBeCloseTo(0.5);
  });

  it("falls back to a euro line's own value and leaves an unconvertible foreign line out", () => {
    const rows = [
      { isin: null, marketValue: 30, valueCurrency: "EUR" },
      { isin: "X", marketValue: 70, valueCurrency: "USD" },
    ];
    expect(euroWeights(rows, new Map())).toEqual([1, 0]);
  });

  it("returns zeros for an empty book", () => {
    expect(euroWeights([{ isin: "A", marketValue: null, valueCurrency: "EUR" }], new Map())).toEqual([0]);
  });
});
