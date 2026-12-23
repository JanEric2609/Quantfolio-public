/**
 * German coverage gate. Two checks over the app's source:
 *  1. every literal passed to tx()/trNow() has a German entry;
 *  2. English written straight into the screen (JSX text, or a title, label, placeholder or
 *     aria-label) may not increase. untranslated.ledger.json lists what is left; it only shrinks.
 * Regenerate the ledger after removing entries: UPDATE_LEDGER=1 npx vitest run src/lib/untranslated.test.ts
 */
import { writeFileSync } from "node:fs";
import ts from "typescript";
import { describe, expect, it } from "vitest";
import { DE } from "./pageText";
import ledger from "./untranslated.ledger.json";

const sources = import.meta.glob("/src/{pages,components}/**/*.tsx", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
const scripts = import.meta.glob("/src/{pages,components,lib,hooks}/**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;

/** Words that read the same in German, or are names. */
const SAME = /^(Quantfolio|Trading 212|Scalable|DKB|Interactive Brokers|MSCI World|Telegram|Discover|ISIN|WKN|TER|ETF|LLM|CFD|IBKR|SEC|CSV|PDF|API|URL|Home|Name|Status|Ticker|Start|Version|Code|Scalable Capital|Quant Lab)$/;
const english = (s: string) => /[A-Za-z]{3,}/.test(s) && !SAME.test(s.trim()) && !/^[a-z0-9_./:?=&#-]+$/.test(s.trim()) && !/^(\/|https?:)/.test(s);
const ATTRS = new Set(["title", "label", "placeholder", "aria-label", "ariaLabel", "description", "emptyText", "subtitle", "hint"]);
const parse = (file: string, text: string) => ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true, file.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
// Wording of pages that exist in one deployment only registers itself on import.
import.meta.glob("/src/lib/de/private.ts", { eager: true });

const isTest = (file: string) => /\.test\.|\/test\//.test(file);

function missingKeys(): string[] {
  const missing: string[] = [];
  for (const [file, text] of Object.entries(scripts)) {
    if (isTest(file)) continue;
    const walk = (n: ts.Node) => {
      if (ts.isCallExpression(n) && /^(tx|txt|trNow)$/.test(n.expression.getText())) {
        const arg = n.arguments[0];
        if (arg && ts.isStringLiteralLike(arg) && /[A-Za-z]{3,}/.test(arg.text) && !SAME.test(arg.text.trim()) && !(arg.text in DE)) missing.push(`${file.slice(5)}: ${arg.text}`);
      }
      ts.forEachChild(n, walk);
    };
    walk(parse(file, text));
  }
  return missing.sort();
}

function bareText(): string[] {
  const found = new Set<string>();
  for (const [file, text] of Object.entries(sources)) {
    // Member pages keep their own two-language table (lib/i18n.ts).
    if (isTest(file) || file.startsWith("/src/components/ui/")) continue;
    const add = (s: string) => {
      const clean = s.replace(/\s+/g, " ").trim();
      if (english(clean)) found.add(`${file.slice(5)}: ${clean}`);
    };
    const walk = (n: ts.Node) => {
      if (ts.isJsxText(n)) add(n.text);
      else if (ts.isJsxAttribute(n) && ATTRS.has(n.name.getText()) && n.initializer && ts.isStringLiteral(n.initializer)) add(n.initializer.text);
      ts.forEachChild(n, walk);
    };
    walk(parse(file, text));
  }
  return [...found].sort();
}

describe("German coverage", () => {
  it("has a German entry for every tx() and trNow() key", () => {
    expect(missingKeys()).toEqual([]);
  });

  it("adds no new English written straight into the screen", () => {
    const now = bareText();
    if (process.env.UPDATE_LEDGER) {
      writeFileSync("src/lib/untranslated.ledger.json", JSON.stringify(now, null, 1) + "\n");
      return;
    }
    const known = new Set<string>(ledger);
    expect(now.filter((s) => !known.has(s)), "wrap new text in tx() (lib/pageText) and add the German entry").toEqual([]);
    expect([...known].filter((s) => !now.includes(s)), "entries no longer in the source: remove them from the ledger").toEqual([]);
  });
});
