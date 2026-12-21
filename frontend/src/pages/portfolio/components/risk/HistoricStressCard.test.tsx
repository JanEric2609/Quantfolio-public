import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, expect, it, vi } from "vitest";
import { HistoricStressCard } from "./HistoricStressCard";

const api = vi.fn();
vi.mock("../../../../lib/api", () => ({ api: (...a: unknown[]) => api(...a) }));

const wrap = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <HistoricStressCard />
  </QueryClientProvider>,
);

beforeEach(() => { api.mockReset(); });

it("shows the scenarios and the fall back to the money put in", async () => {
  api.mockResolvedValue({
    available: true, value_eur: 10000, usd_share: 0.5, note: "Not a forecast.",
    scenarios: [{ id: "gfc_2008", label: "2008 financial crisis", shock: -0.5, loss_eur: 5000, value_after_eur: 5000 }],
    fx: [{ id: "eur_up", label: "Euro 10 % stronger against the dollar", change_eur: -454.55 }],
    reverse: { contributions_eur: 8000, fall_to_money_in: 0.2, already_below: false },
  });
  wrap();
  expect(await screen.findByText(/2008 financial crisis/)).toBeTruthy();
  expect(screen.getByTestId("reverse-stress").textContent).toMatch(/would wipe out everything the book has earned/);
});

it("says when the book is already below the money put in", async () => {
  api.mockResolvedValue({
    available: true, scenarios: [], fx: [],
    reverse: { contributions_eur: 12000, fall_to_money_in: 0, already_below: true },
  });
  wrap();
  expect((await screen.findByTestId("reverse-stress")).textContent).toMatch(/worth less than that today/);
});

it("explains an empty book and an error", async () => {
  api.mockResolvedValueOnce({ available: false, reason: "No synced positions yet." });
  const { unmount } = wrap();
  expect(await screen.findByText("No synced positions yet.")).toBeTruthy();
  unmount();
  api.mockRejectedValueOnce(new Error("x"));
  wrap();
  expect(await screen.findByRole("alert")).toBeTruthy();
});

it("says whether a shock was measured or rounded", async () => {
  api.mockResolvedValue({
    available: true, fx: [], reverse: null,
    scenarios: [
      { id: "rates_2022", label: "2022 rate shock", shock: -0.17, loss_eur: 1700, value_after_eur: 8300, source: "measured",
        rounded_shock: -0.25, series: "EUNL.DE (benchmark)", peak: "2022-01-04", trough: "2022-10-12" },
      { id: "gfc_2008", label: "2008 financial crisis", shock: -0.5, loss_eur: 5000, value_after_eur: 5000, source: "rounded", rounded_shock: -0.5 },
      { id: "mild", label: "An ordinary bad year", shock: -0.15, loss_eur: 1500, value_after_eur: 8500, source: "rounded", rounded_shock: -0.15 },
    ],
  });
  wrap();
  expect((await screen.findByTestId("measured-rates_2022")).textContent).toMatch(/Measured on EUNL.DE.*2022-01-04 to 2022-10-12.*old rounded figure was/);
  expect(screen.getAllByText(/Rounded figure: our history does not reach back/)).toHaveLength(1);
});

it("shows the replay of today's weights with how much of it is the holdings' own prices", async () => {
  api.mockImplementation(async (url: string) => url.endsWith("/replay")
    ? { available: true, note: "Not a forecast.", episodes: [
        { id: "covid_2020", label: "Covid crash", available: true, book_fall: -0.31, worst_day: -0.09, worst_week: -0.18,
          days_peak_to_recovery: 140, own_history_share: 0.7, proxy_share: 0.3, uncovered_share: 0 },
        { id: "gfc_2008", label: "2008", available: false } ] }
    : { available: true, scenarios: [], fx: [], reverse: null });
  wrap();
  const box = await screen.findByTestId("book-replay");
  expect(box.textContent).toMatch(/Covid crash/);
  expect(box.textContent).toMatch(/back at the peak after 140 days/);
  expect(box.textContent).toMatch(/70% on the holdings' own prices, 30% on a stand-in index/);
  expect(box.textContent).not.toMatch(/2008/);
});

it("shows the concentration lens with the effective number of holdings", async () => {
  api.mockImplementation(async (url: string) => url.endsWith("/replay")
    ? { available: false }
    : { available: true, scenarios: [], fx: [], reverse: null, concentration: {
        available: true, holdings: 3, top1_weight: 0.96, top3_weight: 1, effective_holdings: 1.08, largest_is_fund: true,
        shocks: [{ id: "largest_holding", label: "Largest holding (World fund) falls 50%", weight: 0.96, shock: -0.5, loss_eur: 17000 }] } });
  wrap();
  const box = await screen.findByTestId("concentration");
  expect(box.textContent).toMatch(/1\.1 equal-sized holdings/);
  expect(box.textContent).toMatch(/itself spread over many companies/);
  expect(box.textContent).toMatch(/Largest holding \(World fund\) falls 50%/);
});

it("shows the bad-day table with its range and the backtest verdict", async () => {
  api.mockImplementation(async (url: string) => url.endsWith("/tail")
    ? { available: true, history_years: 9.6, own_history_share: 0.6, uncovered_share: 0.1, backtest_95: { days: 2000, breaches: 140, expected: 100, p_value: 0.001 },
        rows: [{ measure: "VaR", confidence: 0.95, one_day: 0.014, low: 0.012, high: 0.016, one_day_eur: 500, low_eur: 430, high_eur: 570 }] }
    : url.endsWith("/replay") ? { available: false } : { available: true, scenarios: [], fx: [], reverse: null });
  wrap();
  const box = await screen.findByTestId("tail-risk");
  expect(box.textContent).toMatch(/9\.6 years/);
  expect(box.textContent).toMatch(/Loss on the worst/);
  expect((await screen.findByTestId("tail-backtest")).textContent).toMatch(/140 of 2000 days.*too low/);
  expect(screen.getByTestId("tail-uncovered").textContent).toMatch(/10% of the book has no price history/);
  expect(screen.getByTestId("tail-coverage").textContent).toMatch(/60% of the book is on its own prices/);
});

it("shows the loss ladder and the fall that equals a year of saving", async () => {
  api.mockImplementation(async (url: string) => url.endsWith("/replay") || url.endsWith("/tail") ? { available: false }
    : { available: true, scenarios: [], fx: [], reverse: null, ladder: [{ fall: 0.1, loss_eur: 1000 }, { fall: 0.2, loss_eur: 2000 }],
        saving_per_year_eur: 1200, fall_equal_to_a_year_of_saving: 0.12 });
  wrap();
  expect((await screen.findByTestId("loss-ladder")).textContent).toMatch(/1\.?\d*.*2.?000/s);
  expect((await screen.findByTestId("year-of-saving")).textContent).toMatch(/as much as a year of your saving/);
});

it("renders the new risk lines in German with the numbers in place", async () => {
  const { useUiStore } = await import("../../../../lib/store");
  useUiStore.setState({ lang: "de" });
  try {
    api.mockImplementation(async (url: string) => url.endsWith("/replay") || url.endsWith("/tail") ? { available: false }
      : { available: true, scenarios: [{ id: "rates_2022", label: "2022 rate shock", shock: -0.17, loss_eur: 1700, value_after_eur: 8300,
          source: "measured", series: "EUNL.DE", peak: "2022-01-04", trough: "2022-10-12", rounded_shock: -0.25 }],
        fx: [], reverse: null, ladder: [{ fall: 0.1, loss_eur: 1000 }], saving_per_year_eur: 1200, fall_equal_to_a_year_of_saving: 0.12,
        concentration: { available: true, top1_weight: 0.96, effective_holdings: 1.08, largest_is_fund: true,
          shocks: [{ id: "largest_holding", label: "x", weight: 0.96, shock: -0.5, loss_eur: 17000, kind: "holding", name: "Welt-ETF" }] } });
    wrap();
    expect(await screen.findByText("Schlechte Märkte in Euro")).toBeTruthy();
    expect((await screen.findByTestId("measured-rates_2022")).textContent).toMatch(/Gemessen an EUNL\.DE, 2022-01-04 bis 2022-10-12/);
    expect((await screen.findByTestId("year-of-saving")).textContent).toMatch(/so viel kosten wie ein Jahr Ihres Sparens/);
    expect((await screen.findByTestId("concentration")).textContent).toMatch(/Größte Position \(Welt-ETF\) fällt um/);
  } finally {
    useUiStore.setState({ lang: "en" });
  }
});

it("shows per-holding market falls and the everything-at-once comparison", async () => {
  api.mockImplementation(async (url: string) => url.endsWith("/factors")
    ? { available: true, market: { book_sensitivity: 0.9, covered_share: 1, rows: [{ fall: 0.2, loss_eur: 6000, loss_pct: 0.18 }] },
        everything_at_once: { together_pct: 0.05, measured_pct: 0.04, together_eur: 1500, measured_eur: 1200, diversification_worth_pct: 0.2 } }
    : url.endsWith("/replay") || url.endsWith("/tail") ? { available: false } : { available: true, scenarios: [], fx: [], reverse: null });
  wrap();
  const box = await screen.findByTestId("factor-stress");
  expect(box.textContent).toMatch(/0\.90 times as much as the benchmark/);
  expect(box.textContent).toMatch(/20.*market.*6.?000/);
  expect(screen.getByTestId("everything-at-once").textContent).toMatch(/same day/);
});
