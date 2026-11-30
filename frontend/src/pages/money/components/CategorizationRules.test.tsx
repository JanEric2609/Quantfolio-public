import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CategorizationRules } from "./CategorizationRules";

const api = vi.fn();
vi.mock("../../../lib/api", () => ({ api: (...a: unknown[]) => api(...a) }));

const categories = [{ id: "c1", name: "Groceries" }];

function renderIt() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <CategorizationRules categories={categories} />
    </QueryClientProvider>,
  );
}

describe("CategorizationRules", () => {
  beforeEach(() => {
    api.mockReset();
    api.mockImplementation(async (path: string, opts?: { method?: string }) => {
      if (path === "/api/budget/rules" && !opts?.method)
        return [{ id: "r1", pattern: "REWE", match_type: "contains", category_id: "c1", priority: 10, source: "user" }];
      if (path === "/api/budget/categorize/run") return { rule_categorized: 3, llm_categorized: 1 };
      return {};
    });
  });

  it("lists the rules with their category", async () => {
    renderIt();
    await userEvent.click(screen.getByRole("button", { name: /rules/i }));
    expect(await screen.findByText("REWE")).toBeInTheDocument();
    expect(screen.getByText(/Groceries/)).toBeInTheDocument();
  });

  it("offers no delete on seeded rules, which come back on reload", async () => {
    api.mockImplementation(async () => [{ id: "r2", pattern: "GEHALT", match_type: "contains", category_id: "c1", priority: 5, source: "system" }]);
    renderIt();
    await userEvent.click(screen.getByRole("button", { name: /rules/i }));
    expect(await screen.findByText("GEHALT")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Delete rule/ })).toBeNull();
  });

  it("deletes a rule", async () => {
    renderIt();
    await userEvent.click(screen.getByRole("button", { name: /rules/i }));
    await userEvent.click(await screen.findByRole("button", { name: "Delete rule REWE" }));
    expect(api).toHaveBeenCalledWith("/api/budget/rules/r1", { method: "DELETE" });
  });

  it("runs the categoriser", async () => {
    renderIt();
    await userEvent.click(screen.getByRole("button", { name: /rules/i }));
    await userEvent.click(await screen.findByRole("button", { name: "Sort uncategorised now" }));
    expect(api).toHaveBeenCalledWith("/api/budget/categorize/run", { method: "POST" });
  });
});
