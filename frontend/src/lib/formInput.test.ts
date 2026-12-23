import { afterEach, describe, expect, it, vi } from "vitest";
import { comma, decimal, today } from "./formInput";

describe("formInput", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("reads a decimal comma", () => {
    expect(comma(" 12,5 ")).toBe("12.5");
    expect(decimal("0,99")).toBe(0.99);
    expect(decimal("1.234,5")).toBeNaN(); // ambiguous thousands separator: the form stays disabled
  });

  it("gives the local day just after midnight", () => {
    vi.useFakeTimers();
    vi.spyOn(Date.prototype, "getTimezoneOffset").mockReturnValue(-60); // Berlin in winter
    vi.setSystemTime(Date.UTC(2026, 11, 23, 23, 30));
    expect(today()).toBe("2026-12-24");
  });
});
