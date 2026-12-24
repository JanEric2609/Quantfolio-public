import { describe, expect, it } from "vitest";
import { drawdowns, worstFalls } from "./FamilyDownturn";

const series = (closes: number[]) => closes.map((close, i) => ({ date: `2020-01-${String(i + 1).padStart(2, "0")}`, close, stale: false }));

describe("worstFalls", () => {
  it("measures drawdown from the running high", () => {
    const dd = drawdowns([{ close: 100 }, { close: 80 }, { close: 120 }]);
    expect(dd[1]).toBeCloseTo(-0.2, 10);
    expect(dd[2]).toBe(0);
  });
  it("finds a fall, its trough and the day the old high came back", () => {
    const falls = worstFalls(series([100, 90, 70, 85, 100, 105]));
    expect(falls).toHaveLength(1);
    expect(falls[0]).toMatchObject({ peak: "2020-01-01", trough: "2020-01-03", recovered: "2020-01-05" });
    expect(falls[0].depth).toBeCloseTo(-0.3, 10);
  });
  it("leaves an unrecovered fall open and drops small dips", () => {
    expect(worstFalls(series([100, 95, 100]))).toEqual([]);
    expect(worstFalls(series([100, 80, 85]))[0].recovered).toBeNull();
  });
});

import { render, screen, fireEvent } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { vi } from "vitest";
import { FamilyDownturn, FamilyFallQuestion } from "./FamilyDownturn";

const HISTORY = Array.from({ length: 300 }, (_, i) => ({ date: i === 0 ? "2019-04-01" : "2020-01-02", close: 100, stale: false }));

vi.mock("../../lib/api", () => ({
  api: async (path: string) => (path.startsWith("/api/market/history") ? HISTORY : path === "/api/portfolio/wealth" ? { total_value: 10000, positions: [] } : { username: "x", role: "family", preferences: { language: "en" } }),
}));

describe("FamilyFallQuestion", () => {
  it("shows the euro amount of each fall and answers the choice", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><FamilyFallQuestion /></QueryClientProvider>);
    const big = await screen.findByRole("radio", { name: /35/ });
    expect(big.textContent).toMatch(/3[.,]500/);
    fireEvent.click(big);
    expect(big).toHaveAttribute("aria-checked", "true");
  });
});

describe("FamilyDownturn", () => {
  it("says from which year the record runs", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><FamilyDownturn /></QueryClientProvider>);
    expect(await screen.findByText(/2019/)).toBeTruthy();
  });
});
