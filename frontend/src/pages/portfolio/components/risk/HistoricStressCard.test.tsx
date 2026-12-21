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

beforeEach(() => api.mockReset());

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
