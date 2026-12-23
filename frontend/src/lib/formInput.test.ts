import { afterEach, describe, expect, it, vi } from "vitest";
import { comma, decimal, today } from "./formInput";

describe("formInput", () => {
  afterEach(() => vi.useRealTimers());

  it("reads a decimal comma", () => {
    expect(comma(" 12,5 ")).toBe("12.5");
    expect(decimal("0,99")).toBe(0.99);
    expect(decimal("1.234,5")).toBeNaN(); // ambiguous thousands separator: the form stays disabled
  });

  it("gives the local day just after midnight", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2026, 11, 24, 0, 30));
    expect(today()).toBe("2026-12-24");
  });
});
