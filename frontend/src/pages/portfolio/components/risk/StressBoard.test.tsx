import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, expect, it, vi } from "vitest";
import { StressBoard } from "./StressBoard";

const api = vi.fn();
vi.mock("../../../../lib/api", () => ({ api: (...a: unknown[]) => api(...a) }));

const wrap = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <StressBoard />
  </QueryClientProvider>,
);

const stress = {
  available: true, value_eur: 10000,
  scenarios: [
    { id: "rates_2022", label: "2022 rate shock", shock: -0.17, loss_eur: 1700, value_after_eur: 8300, source: "measured",
      rounded_shock: -0.25, series: "EUNL.DE (benchmark)", peak: "2022-01-04", trough: "2022-10-12" },
    { id: "gfc_2008", label: "2008 financial crisis", shock: -0.5, loss_eur: 5000, value_after_eur: 5000, source: "rounded", rounded_shock: -0.5 },
    { id: "mild", label: "An ordinary bad year", shock: -0.15, loss_eur: 1500, value_after_eur: 8500, source: "rounded" },
  ],
  fx: [{ id: "eur_down", label: "Euro 10 % weaker against the dollar", change_eur: 300 }],
  concentration: { available: true, shocks: [{ id: "largest_holding", label: "x", weight: 0.96, shock: -0.5, loss_eur: 4800, kind: "holding", name: "World fund" }] },
};
const whatIf = {
  available: true, rows: [
    { id: "tech", factor: "QQQ", shock: -0.3, move: -0.21, link: 0.8, days: 500, change_eur: -2100 },
    { id: "gold", factor: "4GLD.DE", shock: -0.2, move: -0.01, link: 0.05, days: 500, change_eur: -100 },
  ],
};

beforeEach(() => {
  api.mockReset();
  api.mockImplementation(async (url: string) => (url.endsWith("/what-if") ? whatIf : stress));
});

it("lists every lens with the worst first and marks how each was measured", async () => {
  wrap();
  await screen.findByText(/World fund/);
  await screen.findByText(/US technology falls 30/);
  const text = screen.getByTestId("stress-board").textContent ?? "";
  expect(text.indexOf("2008 financial crisis")).toBeLessThan(text.indexOf("Largest holding (World fund)"));
  expect(text.indexOf("Largest holding (World fund)")).toBeLessThan(text.indexOf("US technology"));
  expect(text).toMatch(/Measured on EUNL.DE.*2022-01-04 to 2022-10-12.*old rounded figure was/);
  expect(text.match(/Rounded figure: our history does not reach back/g)).toHaveLength(1);
});

it("flags a weak link, filters by kind and can show everything", async () => {
  wrap();
  await screen.findByText(/US technology/);
  fireEvent.click(screen.getByRole("button", { name: "What if" }));
  expect(screen.getByText(/Weak link to your book/)).toBeTruthy();
  expect(screen.queryByText(/2008 financial crisis/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "All" }));
  expect(screen.getByText(/Euro 10 % weaker/)).toBeTruthy();
});

it("shows only the worst eight until asked", async () => {
  api.mockImplementation(async (url: string) => (url.endsWith("/what-if") ? { available: false } : {
    ...stress, concentration: { available: false }, fx: [],
    scenarios: Array.from({ length: 10 }, (_, i) => ({ id: `s${i}`, label: `Episode ${i}`, shock: -0.1 - i / 100, loss_eur: 1000 + i, value_after_eur: 1 })),
  }));
  wrap();
  await screen.findByText("Episode 9");
  expect(screen.queryByText("Episode 0")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Show all 10" }));
  expect(screen.getByText("Episode 0")).toBeTruthy();
});

it("says why when there is nothing to stress, and when loading fails", async () => {
  api.mockResolvedValue({ available: false, reason: "No synced positions yet." });
  const { unmount } = wrap();
  expect(await screen.findByText("No synced positions yet.")).toBeTruthy();
  unmount();
  api.mockRejectedValue(new Error("x"));
  wrap();
  expect(await screen.findByRole("alert")).toBeTruthy();
});
