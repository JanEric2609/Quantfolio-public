import { describe, expect, it } from "vitest";
import { parseAmount } from "./FamilyRetirement";

describe("parseAmount", () => {
  it("reads German and plain ways of writing an amount", () => {
    expect(["1500", "1.500", "1.500,50", "900,5", "1500.5", " 2 000 € "].map(parseAmount)).toEqual([1500, 1500, 1500.5, 900.5, 1500.5, 2000]);
  });
  it("is null for nothing or nonsense", () => {
    expect(["", "abc", "-5"].map(parseAmount)).toEqual([null, null, null]);
  });
});
