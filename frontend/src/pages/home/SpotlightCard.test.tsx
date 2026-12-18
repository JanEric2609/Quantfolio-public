import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { SpotlightCard, positionRange, type Spotlight } from "./SpotlightCard";

const mocks = vi.hoisted(() => ({ api: vi.fn() }));
vi.mock("../../lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("../../lib/api")>()), ...mocks }));

const FULL: Spotlight = {
  generated_at: "2026-12-18T10:00:00Z",
  footer: "Model-generated, for information only. Nothing in this page places an order or changes a plan.",
  market: { available: true, regime: "calm", regime_since: "2026-10-01", vix: 14.2, stress_level: "calm", stress_percentile: 0.31 },
  discover: {
    available: true, open_calls: 4, up_since_call: 1, down_since_call: 1,
    top_calls: [{ symbol: "AAA", conviction: 0.9, move: 0.1, resolve_at: null }],
    track_record: { benchmark: "EUNL.DE", resolved: 0, hit_rate: null, mean_excess_return: null, independent_windows: 0, min_independent_windows: 12, next_resolve_at: null, enough: false },
  },
  book: { available: true, top_currency: { name: "USD", weight: 0.6 }, top_country: null, top_sector: null },
  context: {
    available: true, month: 12,
    seasonality: [{ index: "S&P 500", month: 12, years: 30, up_share: 0.73, median: 0.014 }],
    positioning: [{ key: "eur", label: "Euro", group: "leveraged funds", side: "net long", net_share: 0.1, percentile: 0.8, as_of: "2026-12-15", weeks: 156 }],
  },
};

function renderCard() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter><SpotlightCard /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("SpotlightCard", () => {
  beforeEach(() => { mocks.api.mockReset(); vi.restoreAllMocks(); });

  it("shows the three blocks, the track record beside the calls and the context-only line", async () => {
    mocks.api.mockResolvedValue(FULL);
    renderCard();
    expect(await screen.findByText("Weekly spotlight")).toBeInTheDocument();
    expect(screen.getByText(/Regime:/)).toBeInTheDocument();
    expect(screen.getByText("AAA")).toBeInTheDocument();
    expect(screen.getByText(/no call has finished yet/)).toBeInTheDocument();
    expect(screen.getByText(/Too early to tell skill from luck \(0 of 12/)).toBeInTheDocument();
    expect(screen.getByText(/Biggest exposures: USD 60 %/)).toBeInTheDocument();
    expect(screen.getByText(/Context only: nothing here places an order/)).toBeInTheDocument();
  });

  it("lists the calendar and positioning lines as context, not as a signal", async () => {
    mocks.api.mockResolvedValue(FULL);
    renderCard();
    expect(await screen.findByText(/Context only \(describes the past, not a forecast\)/)).toBeInTheDocument();
    expect(screen.getByText(/S&P 500: December rose in 73 % of the last 30 years, median \+1[.,]4/)).toBeInTheDocument();
    expect(screen.getByText(/Euro: leveraged funds net long, 10[.,]0 % of open interest, in the middle of its 3-year range \(80th percentile\)/)).toBeInTheDocument();
  });

  it("leaves the context out when it could not be read", async () => {
    mocks.api.mockResolvedValue({ ...FULL, context: { available: false } });
    renderCard();
    await screen.findByText("Weekly spotlight");
    expect(screen.queryByText(/Context only \(/)).toBeNull();
  });

  it("says so when a block could not be read", async () => {
    mocks.api.mockResolvedValue({ ...FULL, market: { ...FULL.market, available: false }, discover: { available: false }, book: { available: false } });
    renderCard();
    expect(await screen.findByText("The market state could not be read.")).toBeInTheDocument();
    expect(screen.getByText("Discover could not be read.")).toBeInTheDocument();
    expect(screen.getByText("No book to read yet.")).toBeInTheDocument();
  });

  it("prints only the card: marks the page, opens the print dialog, unmarks afterwards", async () => {
    mocks.api.mockResolvedValue(FULL);
    const print = vi.spyOn(window, "print").mockImplementation(() => undefined);
    renderCard();
    fireEvent.click(await screen.findByRole("button", { name: /Download PDF/ }));
    expect(print).toHaveBeenCalledTimes(1);
    expect(document.documentElement.classList.contains("printing-spotlight")).toBe(true);
    window.dispatchEvent(new Event("afterprint"));
    await waitFor(() => expect(document.documentElement.classList.contains("printing-spotlight")).toBe(false));
  });

  it("renders nothing for a reply that lacks its blocks", async () => {
    mocks.api.mockResolvedValue({ items: [], total: 0 });
    const { container } = renderCard();
    await waitFor(() => expect(mocks.api).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("renders nothing while there is no answer", () => {
    mocks.api.mockReturnValue(new Promise(() => undefined));
    const { container } = renderCard();
    expect(container).toBeEmptyDOMElement();
  });
});

describe("positionRange", () => {
  const at = (side: string, percentile: number) => positionRange({ side, percentile, weeks: 156 });
  it("names the extreme in plain words and the middle as the middle", () => {
    expect(at("net short", 0.01)).toBe("near the most short in 3 years (1st percentile)");
    expect(at("net short", 0.95)).toBe("near the least short in 3 years (95th percentile)");
    expect(at("net long", 0.97)).toBe("near the most long in 3 years (97th percentile)");
    expect(at("net long", 0.05)).toBe("near the least long in 3 years (5th percentile)");
    expect(at("net long", 0.5)).toBe("in the middle of its 3-year range (50th percentile)");
    expect(at("net long", 0.12)).toBe("in the middle of its 3-year range (12th percentile)");
    expect(at("net short", 0.11)).toBe("in the middle of its 3-year range (11th percentile)");
  });
});
