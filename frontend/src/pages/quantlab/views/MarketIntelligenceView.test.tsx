import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MarketIntelligenceView } from "./MarketIntelligenceView";

const api = vi.fn();
vi.mock("../../../lib/api", () => ({ api: (...a: unknown[]) => api(...a) }));

const consensus = {
  symbol: "AAPL", target_low: 200, target_mean: 250, target_high: 300, current_price: 240,
  recommendation: "strong_buy", number_analysts: 41, currency: "USD",
};

beforeEach(() => {
  api.mockReset();
  api.mockImplementation(async (path: string) => {
    if (path.includes("/analyst/")) return { available: true, provider: "yfinance", estimates: consensus, summary: {}, warnings: [] };
    return { available: false, warnings: [] };
  });
});

const view = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MarketIntelligenceView />
    </QueryClientProvider>,
  );

const lookedUp = () => new Set(api.mock.calls.map(([path]) => String(path)).filter((path) => path.includes("/analyst/")));

describe("Market intelligence", () => {
  it("shows the analysts' consensus the server sends", async () => {
    view();
    expect(await screen.findByText("Strong buy")).toBeInTheDocument();
    expect(screen.getByText(/250,00/)).toBeInTheDocument();
    expect(screen.getByText("From 41 analysts.")).toBeInTheDocument();
  });

  it("looks a ticker up once it is typed, not at every letter", async () => {
    view();
    const field = await screen.findByPlaceholderText("AAPL");
    await userEvent.clear(field);
    await userEvent.type(field, "msft");
    expect(lookedUp()).toEqual(new Set(["/api/quant/market/analyst/AAPL"]));
    await userEvent.type(field, "{Enter}");
    await waitFor(() => expect(lookedUp()).toContain("/api/quant/market/analyst/MSFT"));
    expect(lookedUp().size).toBe(2);
  });
});
