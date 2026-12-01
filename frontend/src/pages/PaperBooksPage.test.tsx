import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { PaperBooksPage } from "./PaperBooksPage";

vi.mock("../lib/api", () => ({
  api: async () => ({ id: "p1", name: "Paper", currency: "EUR", total_value: 10500, total_return_pct: 0.05, holding_count: 4,
    benchmark: { available: true, excess_return_pct: 0.012 } }),
  getDeskStatus: async () => ({ halt: { halted: false }, usage_today: { open_live: 1, max_open_live: 3 } }),
  getDeskScorecard: async () => ({ cells: { a: {}, b: {} } }),
  getAlgoOverview: async () => ({ funded_candidates: 0, paper_cells: [{ id: "x" }] }),
  getRecentSignals: async () => ({ signals: [{ id: "s1", strategy_id: "strong_event:cfd", strategy_label: "strong event cfd", instrument_key: "sym:SPX", instrument_name: "S&P 500", symbols: {}, direction: "long", conviction: 0, stop_price: null, target_price: null, ts: "2026-12-01T10:00:00Z" }] }),
  getLadderState: async () => ({ satellite_weight_pct: 0, candidates: [{ slot: "llm", stage: 0, stage_name: "Tuition" }] }),
}));

describe("PaperBooksPage", () => {
  it("lists every paper book with the same card", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter><PaperBooksPage /></MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByRole("link", { name: "Derivatives desk" })).toHaveAttribute("href", "/desk");
    for (const t of ["Paper portfolio", "LLM advisor", "Mandates", "Algo (research)"]) {
      expect(screen.getByRole("link", { name: t })).toBeInTheDocument();
    }
    expect(await screen.findAllByTestId("paper-book")).toHaveLength(5);
    expect(await screen.findByText("S&P 500")).toBeInTheDocument();
    expect(screen.getByText("1 / 3")).toBeInTheDocument();
    expect(screen.getByText(/1,2 pts|1\.2 pts/)).toBeInTheDocument();
  });
});
