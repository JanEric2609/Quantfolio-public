import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { XrayCard } from "./XrayCard";

const apiMock = vi.fn();
vi.mock("../../../../lib/api", () => ({ api: (...a: unknown[]) => apiMock(...a) }));

describe("XrayCard", () => {
  it("shows the three views and keeps the unclassified share visible", async () => {
    apiMock.mockResolvedValue({
      available: true, securities_value: 10000,
      currency_view: { covered: 1, rows: [{ name: "USD", weight: 0.7 }, { name: "EUR", weight: 0.3 }] },
      country_view: { covered: 0.9, rows: [{ name: "United States", weight: 0.9 }, { name: "Not classified", weight: 0.1 }] },
      sector_view: { covered: 0.9, rows: [{ name: "Information Technology", weight: 0.9 }, { name: "Not classified", weight: 0.1 }] },
    });
    render(<MemoryRouter><QueryClientProvider client={new QueryClient()}><XrayCard /></QueryClientProvider></MemoryRouter>);
    expect(await screen.findByRole("region", { name: "Sector" })).toBeInTheDocument();
    expect(screen.getAllByText("Not classified")).toHaveLength(2);
    expect(screen.getByText("Information Technology")).toBeInTheDocument();
    expect(apiMock).toHaveBeenCalledWith("/api/portfolio/xray");
    expect(screen.getByRole("link", { name: "This month" })).toHaveAttribute("href", "/plan");
  });
});
