import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FamilyGoal } from "./FamilyGoal";
import { currentMix } from "./familyData";

const calls: { path: string; body?: string }[] = [];
vi.mock("../../lib/api", () => ({
  api: async (path: string, init?: { method?: string; body?: string }) => {
    calls.push({ path, body: init?.body });
    if (path === "/api/me") return { username: "mum", role: "family", preferences: { language: "en", ui_mode: "simple", sections: ["overview", "goal"], knowledge_level: "beginner", onboarded: true } };
    if (path === "/api/portfolio/wealth")
      return { total_value: 100, positions: [{ id: "1", name: "A", symbol: "A", quantity: 1, current_value: 90, asset_type: "etf", asset_class: "equities" }, { id: "2", name: "B", symbol: null, quantity: 1, current_value: 10, asset_type: "cash", asset_class: "cash" }] };
    if (path === "/api/portfolio/target-allocation" && init?.method === "PUT") return { allocations: [] };
    if (path === "/api/portfolio/target-allocation") return { allocations: [{ asset_type: "equities", target_pct: 60, tolerance_pct: 5 }, { asset_type: "bonds", target_pct: 30, tolerance_pct: 5 }, { asset_type: "cash", target_pct: 10, tolerance_pct: 5 }] };
    return {};
  },
}));

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><FamilyGoal /></QueryClientProvider>);
}

describe("FamilyGoal", () => {
  it("computes the current mix and ignores other types", () => {
    const mix = currentMix([
      { id: "1", name: null, symbol: null, quantity: 1, current_value: 60, asset_type: "stock", asset_class: "equities" },
      { id: "2", name: null, symbol: null, quantity: 1, current_value: 40, asset_type: "etf", asset_class: "bonds" },
      { id: "3", name: null, symbol: null, quantity: 1, current_value: 500, asset_type: "other", asset_class: "other" },
    ]);
    expect(mix).toEqual({ equities: 60, bonds: 40, cash: 0 });
    expect(currentMix([])).toEqual({ equities: 0, bonds: 0, cash: 0 });
  });

  it("shows the saved target, says how far off the book is, and saves", async () => {
    show();
    expect(await screen.findByText(/to reach your goal/i)).toBeInTheDocument();
    expect(screen.getByText(/from Shares and funds to Bonds/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Saved."));
    const put = calls.find((c) => c.body);
    expect(JSON.parse(put!.body!)).toEqual([
      { asset_type: "equities", target_pct: 60, tolerance_pct: 5 },
      { asset_type: "bonds", target_pct: 30, tolerance_pct: 5 },
      { asset_type: "cash", target_pct: 10, tolerance_pct: 5 },
    ]);
  });

  it("blocks saving when the total is not 100", async () => {
    show();
    const box = await screen.findByLabelText(/Cash target/);
    await userEvent.clear(box);
    await userEvent.type(box, "20");
    expect(screen.getByRole("alert")).toHaveTextContent("exactly 100");
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("does not warn before anything was typed", async () => {
    show();
    await screen.findByText(/to reach your goal/i);
    for (const name of [/Shares and funds target/, /Bonds target/, /Cash target/]) {
      await userEvent.clear(await screen.findByLabelText(name));
    }
    expect(screen.getByText(/how many percent should go where/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
