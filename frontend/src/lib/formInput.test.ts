import { afterEach, describe, expect, it, vi } from "vitest";
import { comma, decimal, today } from "./formInput";
import { useUiStore } from "./store";

describe("formInput", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    useUiStore.getState().setLang("en");
  });

  it("reads a decimal comma", () => {
    expect(comma(" 12,5 ")).toBe("12.5");
    expect(decimal("0,99")).toBe(0.99);
    expect(decimal("1.234,5")).toBe(1234.5);
  });

  it("reads a thousands dot on the German screen only", () => {
    expect(decimal("1.500")).toBe(1.5);
    useUiStore.getState().setLang("de");
    expect(decimal("1.500")).toBe(1500);
    expect(comma("0.125")).toBe("0.125");
    expect(comma("12.5")).toBe("12.5");
  });

  it("gives the local day just after midnight", () => {
    vi.useFakeTimers();
    vi.spyOn(Date.prototype, "getTimezoneOffset").mockReturnValue(-60); // Berlin in winter
    vi.setSystemTime(Date.UTC(2026, 11, 23, 23, 30));
    expect(today()).toBe("2026-12-24");
  });
});
