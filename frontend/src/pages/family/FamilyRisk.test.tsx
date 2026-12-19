import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FamilyRisk } from "./FamilyRisk";

let available = true;
vi.mock("../../lib/api", () => ({
  api: async (path: string) => {
    if (path === "/api/me") return { username: "mum", role: "family", preferences: { language: "de", ui_mode: "simple", sections: ["overview", "risk"], knowledge_level: "beginner", onboarded: true } };
    if (path === "/api/portfolio/xray")
      return available
        ? { available: true, currency_view: { rows: [{ name: "USD", weight: 0.6 }, { name: "Not classified", weight: 0.4 }], covered: 1 }, country_view: null, sector_view: null }
        : { available: false, currency_view: null, country_view: null, sector_view: null };
    if (path === "/api/portfolio/stress")
      return { scenarios: [{ id: "m20", label: "Market -20 %", shock: -0.2, loss_eur: 200 }], fx: [{ id: "eur_up", label: "x", change_eur: -50 }] };
    return {};
  },
}));

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><FamilyRisk /></QueryClientProvider>);
}

describe("FamilyRisk", () => {
  it("shows exposure and bad-market numbers in German", async () => {
    available = true;
    show();
    expect(await screen.findByText("Währung")).toBeInTheDocument();
    expect(screen.getByText("Nicht zugeordnet")).toBeInTheDocument();
    expect(await screen.findByText(/Wenn der Markt fällt/)).toBeInTheDocument();
    expect(screen.getByText(/Dollar/)).toBeInTheDocument();
    expect(screen.getByText(/200/).textContent).toMatch(/[-−]/);
  });
  it("says what is missing when there are no securities", async () => {
    available = false;
    show();
    expect(await screen.findByText(/Wertpapiere/)).toBeInTheDocument();
  });
});
