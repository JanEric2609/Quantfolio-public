import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { PooledModelCard } from "./PooledModelCard";

vi.mock("../../../lib/api", () => ({
  api: async () => ({
    trained: true,
    status: "rejected_below_gate",
    served: false,
    trained_at: "2026-11-29T03:00:00Z",
    reason: "out-of-sample rank IC 0.0040 (min 0.02)",
    study: {
      served_model: "gbm",
      models: { gbm: { ic: 0.004, nw_t: 0.6, passed: false } },
      baseline_mom_12_1: { ic: 0.01, nw_t: 1.1, passed: false },
      incremental: { parent: "-ret_21d", diff_ic: -0.002, diff_nw_t: -0.4 },
      gate: { min_ic: 0.02, min_nw_t: 3, min_incremental_t: 2 },
    },
  }),
}));

describe("PooledModelCard", () => {
  it("shows the study against its gates", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <PooledModelCard />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByText("not served")).toBeInTheDocument();
    expect(screen.getByText("0.004")).toBeInTheDocument();
    expect(screen.getByText(/Edge t vs -ret_21d/)).toBeInTheDocument();
  });
});
