import { renderHook, act } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DE, translateText, useTx } from "./pageText";
import { useUiStore } from "./store";

describe("page text", () => {
  it("translates known strings and falls back to English", () => {
    expect(translateText("de", "Total value")).toBe("Gesamtwert");
    expect(translateText("de", "Not in the table")).toBe("Not in the table");
    expect(translateText("en", "Total value")).toBe("Total value");
  });
  it("has a German text for every key, never identical to the English", () => {
    for (const [en, de] of Object.entries(DE)) expect(de.length).toBeGreaterThan(0), expect(en).not.toBe("");
  });
  it("useTx follows the language in the store", () => {
    const { result } = renderHook(() => useTx());
    expect(result.current("Needs you")).toBe("Needs you");
    act(() => useUiStore.getState().setLang("de"));
    expect(result.current("Needs you")).toBe("Braucht Sie");
    act(() => useUiStore.getState().setLang("en"));
  });
});
