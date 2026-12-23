import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { FamilyDownturn } from "./FamilyDownturn";

/** A year of flat prices, a 30 % fall, then the old high again. */
const history = Array.from({ length: 300 }, (_, i) => ({
  date: new Date(Date.UTC(2022, 0, 1 + i)).toISOString().slice(0, 10),
  close: i >= 100 && i < 150 ? 70 : 100,
}));

vi.mock("../../lib/api", () => ({
  api: async (path: string) =>
    path.startsWith("/api/market/history")
      ? history
      : path === "/api/portfolio/wealth"
        ? { total_value: 12000, security_value: 10000, positions: [] }
        : { username: "x", role: "family", preferences: { language: "en" } },
}));

describe("FamilyDownturn", () => {
  it("says what each past fall would be in the person's own money", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><FamilyDownturn /></QueryClientProvider>);
    expect(await screen.findByText(/that would be about 3[.,]000/)).toBeInTheDocument();
  });
});
