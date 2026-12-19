import { describe, expect, it } from "vitest";
import { glossary, lookupGlossary } from "./glossary";
import { localise, LOCALISED } from "./glossaryLocal";

describe("glossary by language and level", () => {
  const en = glossary.max_drawdown;
  it("beginner gets the plain sentence in the chosen language", () => {
    expect(localise("max_drawdown", en, "en", "beginner").body).toBe(LOCALISED.max_drawdown.plain!.en);
    const de = localise("max_drawdown", en, "de", "beginner");
    expect(de.label).toBe("Maximaler Rückgang");
    expect(de.body).toBe(LOCALISED.max_drawdown.plain!.de);
  });
  it("informed gets plain plus precise", () => {
    const r = localise("max_drawdown", en, "en", "informed");
    expect(r.body).toContain(LOCALISED.max_drawdown.plain!.en);
    expect(r.body).toContain(en.body);
  });
  it("expert keeps the precise text", () => {
    expect(localise("max_drawdown", en, "en", "expert").body).toBe(en.body);
    expect(localise("max_drawdown", en, "de", "expert").body).toBe(LOCALISED.max_drawdown.de!.body);
  });
  it("terms without a local version fall back to English", () => {
    expect(localise("kest", glossary.kest, "de", "beginner")).toEqual(glossary.kest);
  });
  it("lookupGlossary without options is unchanged, with options is localised", () => {
    expect(lookupGlossary("etf")?.body).toBe(glossary.etf.body);
    expect(lookupGlossary("etf", { lang: "de", level: "beginner" })?.body).toBe(LOCALISED.etf.plain!.de);
    expect(lookupGlossary("nope", { lang: "de", level: "beginner" })).toBeUndefined();
  });
});
