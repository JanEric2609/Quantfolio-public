import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { LearnPage } from "./LearnPage";
import { READINGS } from "./Lesson";
import { CV_BULLETS, FACTS, INTERVIEW, PILLARS, PITCH } from "./pitchData";
import { DE } from "../../lib/pageText";
import { useUiStore } from "../../lib/store";

// A year of book and benchmark prices, so every lesson has enough days to show its result.
const series = Array.from({ length: 300 }, (_, i) => ({ unit_value: 100 + i * 0.1 + (i % 7), benchmark: 200 + i * 0.15 + (i % 5) }));
vi.mock("../quantlab/hooks/useBookPerformance", () => ({ useBookPerformance: () => ({ data: { available: true, series }, isLoading: false }) }));
vi.mock("../quantlab/hooks/useProjection", () => ({
  useProjection: () => ({ data: { terminal: { median: 50000, p5: 30000, contributed: 24000, start_value: 1000 } }, isError: false }),
}));
vi.mock("../trust/useTrust", () => ({
  useTrustVerdict: () => ({ data: { types: [{ type: "ideas", hit_rate: 0.46, hits: 46, n: 100 }] }, isLoading: false }),
}));
vi.mock("../../lib/api", () => ({
  api: (path: string) => {
    if (path.startsWith("/api/learn/source")) return Promise.resolve({ name: "x", file: "app/x.py", line: 1, source: "def x(): pass" });
    if (path.startsWith("/api/learn/sale-tax")) return Promise.resolve({ tax_eur: 369, gain_eur: 2000, taxable_gain_eur: 1400, kest_rate: 0.25, teilfreistellung_pct: 0.3, note: "Hinweis" });
    if (path === "/api/discover/runs") return Promise.resolve([{ id: "r", status: "completed" }]);
    return Promise.resolve({ shortlisted: [{ symbol: "ASML", scores: { composite_inputs: [{ signal: "momentum", score: 0.9, weight: 1 }] } }] });
  },
  getMonthlyPlan: () => Promise.resolve({
    book_eur: 36000, has_holdings: true, contribution_eur: 1000,
    sleeves: [{ key: "core", label: "Kern", current_pct: 80, current_eur: 28800, target_pct: 100, unlocked: true }],
  }),
  getCrashGuard: () => Promise.resolve({ market: { drawdown: 0.12, level_label: "Korrektur" }, plan_note: "Halten" }),
  getLadderState: () => Promise.resolve({ candidates: [{ stage_name: "Paper", e_skill: 1.2, thresholds: { earned: 20 }, days_of_evidence: 30, next_step: "Weiter." }] }),
}));

// Words that only an English sentence would contain. Paper titles stay in their own language.
const ENGLISH = /\b(the|and|is|are|of|to|with|this|that|your|you|what|how|it|not)\b/i;

function englishLeft(): string[] {
  const root = document.body.cloneNode(true) as HTMLElement;
  root.querySelectorAll(".katex, pre, [data-testid^='lesson-reading-'] a").forEach((n) => n.remove());
  const found: string[] = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) if (ENGLISH.test(n.textContent ?? "")) found.push(n.textContent ?? "");
  root.querySelectorAll("[aria-label], [title]").forEach((el) => {
    for (const a of [el.getAttribute("aria-label"), el.getAttribute("title")]) if (a && ENGLISH.test(a)) found.push(a);
  });
  return found;
}

function renderPage(tab: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[`/learn?tab=${tab}`]}><LearnPage /></MemoryRouter></QueryClientProvider>);
}

describe("Learn in German", () => {
  beforeAll(() => useUiStore.setState({ lang: "de" }));
  afterAll(() => useUiStore.setState({ lang: "en" }));
  beforeEach(() => window.localStorage.clear());

  it("has a German entry for every table of copy", () => {
    const words = [
      ...Object.values(PITCH), ...CV_BULLETS, ...FACTS.flatMap((f) => [f.value, f.label]), ...PILLARS.flatMap((p) => [p.title, p.text]),
      ...INTERVIEW.flatMap((q) => [q.q, q.a]), ...Object.values(READINGS).map((r) => r.label),
    ].filter((s) => /[A-Za-z]{3,}/.test(s));
    expect(words.filter((s) => !(s in DE))).toEqual([]);
  });

  it.each(["story", "system", "evidence", "interview"])("leaves no English on the %s tab", (tab) => {
    renderPage(tab);
    expect(englishLeft()).toEqual([]);
  });

  it("leaves no English in the stations, lessons, answers and quizzes", async () => {
    renderPage("try");
    await screen.findByText(/Es sind|Wo mein Geld liegt/);
    for (const slider of screen.getAllByRole("slider")) {
      fireEvent.change(slider, { target: { value: String(Number(slider.getAttribute("max")) / 2) } });
    }
    // Sliders that appear only after a first answer, then one answer per quiz.
    for (const quiz of screen.getAllByTestId(/^quiz-/)) fireEvent.click(quiz.querySelector("button")!);
    await screen.findByText(/Aus dem Steuermodul/);
    await screen.findByText(/Mit diesen Gewichten/);
    expect(screen.getAllByTestId("lesson-formula")).toHaveLength(11);
    expect(screen.queryByTestId("lesson-empty")).toBeNull();
    expect(englishLeft()).toEqual([]);
    cleanup();
  });
});
