import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { PaperBooksPage } from "./PaperBooksPage";

const card = (over: Record<string, unknown>) => ({ tone: "good", available: true, stat: null, line: null, data: {}, ...over });

const BOOKS = [
  card({ key: "paper", title: "Paper portfolio", to: "/paper/portfolio", status: "Running",
    stat: { label: "Since start", kind: "percent_delta", value: 0.05 }, line: "10,500 EUR, ahead of MSCI World by 1.2 pts" }),
  card({ key: "llm", title: "LLM advisor", to: "/advisor", tone: "watch", status: "Tuition",
    stat: { label: "Real weight earned", kind: "percent_points", value: 0 } }),
  card({ key: "mandates", title: "Mandates", to: "/mandates", tone: "watch", status: "Comparing" }),
  card({ key: "desk", title: "Derivatives desk", to: "/desk", status: "Running", stat: { label: "Open now", kind: "ratio", value: "1 / 3" } }),
  card({ key: "algo", title: "Algo (research)", to: "/algo", tone: "watch", status: "Paper only", stat: { label: "Paper cells", kind: "count", value: 1 } }),
];

const getBooks = vi.fn();
vi.mock("../lib/api", () => ({
  getBooks: () => getBooks(),
  getRecentSignals: async () => ({ signals: [{ id: "s1", strategy_id: "strong_event:cfd", strategy_label: "strong event cfd", instrument_key: "sym:SPX", instrument_name: "S&P 500", symbols: {}, direction: "long", conviction: 0, stop_price: null, target_price: null, ts: "2026-12-01T10:00:00Z" }] }),
}));

function renderPage() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter><PaperBooksPage /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("PaperBooksPage", () => {
  it("lists every book the server sends with the same card", async () => {
    getBooks.mockResolvedValue({ books: BOOKS });
    renderPage();
    expect(await screen.findByRole("link", { name: "Derivatives desk" })).toHaveAttribute("href", "/desk");
    for (const t of ["Paper portfolio", "LLM advisor", "Mandates", "Algo (research)"]) {
      expect(screen.getByRole("link", { name: t })).toBeInTheDocument();
    }
    expect(await screen.findAllByTestId("paper-book")).toHaveLength(5);
    expect(await screen.findByText("S&P 500")).toBeInTheDocument();
    expect(screen.getByText("1 / 3")).toBeInTheDocument();
    expect(screen.getByText("0 %")).toBeInTheDocument();
    expect(screen.getByText(/ahead of MSCI World by 1\.2 pts/)).toBeInTheDocument();
  });

  it("says so when the books cannot be loaded", async () => {
    getBooks.mockRejectedValue(new Error("down"));
    renderPage();
    expect(await screen.findByText(/could not be loaded right now/i)).toBeInTheDocument();
  });
});
