import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { RecentDossiers } from "./RecentDossiers";

vi.mock("../../../lib/api", () => ({
  api: async () => [
    { id: "1", ts: "2026-11-30T10:00:00Z", conviction: 0.7, dossier_json: JSON.stringify({ symbol: "AAPL", verdict: "buy", rationale: "Strong momentum" }) },
    { id: "2", ts: "2026-11-29T10:00:00Z", conviction: 0.2, dossier_json: "not json" },
  ],
}));

describe("RecentDossiers", () => {
  it("shows parsable dossiers and skips broken ones", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <RecentDossiers />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("AAPL")).toBeInTheDocument();
    expect(screen.getByText("Strong momentum")).toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
  });
});
