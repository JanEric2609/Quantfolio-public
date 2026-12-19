import { describe, expect, it } from "vitest";
import { ROUTE_ENTRIES } from "./routeManifest";
import { groupLabel, mobileLabel, navLabel } from "./navLabels";

describe("navLabels", () => {
  it("falls back to English for unknown ids and keeps English as is", () => {
    expect(navLabel("home", "Home", "en")).toBe("Home");
    expect(navLabel("home", "Home", "de")).toBe("Start");
    expect(navLabel("nope", "Nope", "de")).toBe("Nope");
    expect(groupLabel("money", "My money", "de")).toBe("Mein Geld");
    expect(mobileLabel("Holdings", "de")).toBe("Bestand");
  });

  it("has a German name for every sidebar destination", () => {
    for (const e of ROUTE_ENTRIES.filter((r) => r.sidebar !== false)) {
      expect(navLabel(e.id, "\u0000", "de"), e.id).not.toBe("\u0000");
    }
  });
});
