import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { CissCard } from "./CissCard";

const getCiss = vi.fn();
vi.mock("../../lib/api", () => ({ getCiss: () => getCiss() }));

function renderCard() {
  render(<QueryClientProvider client={new QueryClient()}><CissCard /></QueryClientProvider>);
}

describe("CissCard", () => {
  it("shows the level word, value, rank and 20-day change", async () => {
    getCiss.mockResolvedValue({ available: true, as_of: "2026-12-17", value: 0.31, percentile: 0.72, level: "raised", change_20d: -0.05, window_days: 1300 });
    renderCard();
    expect(await screen.findByText(/Euro-area stress \(ECB CISS\): Raised/)).toBeInTheDocument();
    expect(screen.getByTestId("ciss-card").textContent).toMatch(/0[.,]310 on 2026-12-17, at or above 72 % of the last 1300 days; down 0[.,]050 in 20 days\./);
  });

  it("says so, quietly, when the feed is unavailable", async () => {
    getCiss.mockResolvedValue({ available: false, reason: "The ECB stress series could not be read right now." });
    renderCard();
    expect(await screen.findByText(/could not be read right now/)).toBeInTheDocument();
  });

  it("falls back the same way when the request fails", async () => {
    getCiss.mockRejectedValue(new Error("down"));
    renderCard();
    expect(await screen.findByText(/not available right now/)).toBeInTheDocument();
  });

  it("omits the change when there is none", async () => {
    getCiss.mockResolvedValue({ available: true, as_of: "2026-12-17", value: 0.1, percentile: 0.2, level: "calm", change_20d: null, window_days: 300 });
    renderCard();
    expect(await screen.findByText(/Calm/)).toBeInTheDocument();
    expect(screen.queryByText(/in 20 days/)).toBeNull();
  });
});
