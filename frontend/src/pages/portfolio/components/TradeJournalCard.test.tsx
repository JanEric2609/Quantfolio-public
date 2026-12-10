import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { TradeJournalCard } from "./TradeJournalCard";

const apiMock = vi.fn();
vi.mock("../../../lib/api", () => ({ api: (...a: unknown[]) => apiMock(...a) }));

const JOURNAL = {
  benchmark: "EUNL.DE", pending: 1, horizons: [3, 6, 12, 24, 60],
  entries: [
    { activity_id: "a1", date: "2026-12-01", side: "buy", name: "SAP", why: null, horizon_months: null, return_pct: null, benchmark_pct: null, excess_pct: null, running: null },
    { activity_id: "a2", date: "2026-06-01", side: "buy", name: "ASML", why: "cheap", horizon_months: 6, return_pct: 20, benchmark_pct: 10, excess_pct: 10, running: false },
  ],
};

function renderCard() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><TradeJournalCard /></QueryClientProvider>);
}

describe("TradeJournalCard", () => {
  it("shows the score of a noted trade and a Why? button on one without a note", async () => {
    apiMock.mockResolvedValue(JOURNAL);
    renderCard();
    expect(await screen.findByText(/\+20,0 % vs EUNL\.DE \+10,0 %/)).toBeInTheDocument();
    expect(screen.getByText("cheap", { exact: false })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Why?" })).toBeInTheDocument();
  });

  it("saves one line with the chosen horizon", async () => {
    apiMock.mockImplementation(async (path: string, init?: { method?: string }) => (init?.method === "PUT" ? {} : JOURNAL));
    renderCard();
    await userEvent.click(await screen.findByRole("button", { name: "Why?" }));
    await userEvent.type(screen.getByLabelText("Why this trade"), "momentum and a clean balance sheet");
    await userEvent.selectOptions(screen.getByLabelText("How long you mean to hold"), "24");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    const put = apiMock.mock.calls.find((c) => c[1]?.method === "PUT");
    expect(put?.[0]).toBe("/api/portfolio/journal/a1");
    expect(JSON.parse(put?.[1].body)).toEqual({ why: "momentum and a clean balance sheet", horizon_months: 24 });
  });
});
