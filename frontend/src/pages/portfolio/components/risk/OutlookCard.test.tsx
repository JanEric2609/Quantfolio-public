import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { OutlookCard } from "./OutlookCard";

const api = vi.fn();
vi.mock("../../../../lib/api", () => ({ api: (...a: unknown[]) => api(...a) }));

const wrap = () => render(
  <MemoryRouter>
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <OutlookCard />
    </QueryClientProvider>
  </MemoryRouter>,
);

const summary = (p50: number, goal: number | null) => ({ p5: p50 / 2, p50, p95: p50 * 2, p_below_paid_in: 0.1, goal_probability: goal });
const data = (goal: number | null) => ({
  available: true, goal_eur: goal === null ? null : 50000, crash: -0.55, monthly_contribution_eur: 500, real_return: 0.042, volatility: 0.15,
  horizons: [1, 10].map((years) => ({
    years, paid_in: 1000 * years, base: summary(years * 2000, goal),
    falls: [{ fall: 0.2, probability: 0.4 }, { fall: 0.35, probability: 0.1 }],
    stresses: [{ id: "crash_now", ...summary(years * 1000, goal) }],
  })),
});

beforeEach(() => { api.mockReset(); });

it("shows the ten-year view with the goal and switches horizon", async () => {
  api.mockResolvedValue(data(0.6));
  wrap();
  expect(await screen.findByText(/Chance of reaching/)).toBeTruthy();
  expect(screen.getByTestId("plan-stress").textContent).toMatch(/A fall like 2008 right away/);
  expect(screen.getByTestId("plan-stress").textContent).toMatch(/20\.000/);
  fireEvent.click(screen.getByRole("button", { name: "1 y" }));
  expect(screen.getByTestId("plan-stress").textContent).toMatch(/2\.000/);
});

it("shows the deeper fall instead when no goal is set", async () => {
  api.mockResolvedValue(data(null));
  wrap();
  expect(await screen.findByText(/35.*fall along the way/)).toBeTruthy();
  expect(screen.queryByText(/Chance of reaching/)).toBeNull();
});

it("explains an empty book and an error", async () => {
  api.mockResolvedValue({ available: false, reason: "No synced securities yet." });
  const { unmount } = wrap();
  expect(await screen.findByText("No synced securities yet.")).toBeTruthy();
  unmount();
  api.mockRejectedValue(new Error("x"));
  wrap();
  expect(await screen.findByRole("alert")).toBeTruthy();
});
