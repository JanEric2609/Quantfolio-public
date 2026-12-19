import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { HoldingForm } from "./HoldingForm";

const calls: { path: string; body?: Record<string, unknown> }[] = [];
vi.mock("../../lib/api", () => ({
  api: async (path: string, init?: { body?: string }) => {
    calls.push({ path, body: init?.body ? JSON.parse(init.body) : undefined });
    if (path.startsWith("/api/portfolio/instrument-search"))
      return [{ isin: "IE00B4L5Y983", ticker: "IWDA.AS", name: "iShares Core MSCI World", asset_type: "etf", currency: "EUR" }];
    if (path === "/api/me") return { role: "family", preferences: { language: "en", knowledge_level: "beginner", sections: [], ui_mode: "simple", onboarded: true } };
    return {};
  },
}));

describe("HoldingForm search", () => {
  it("suggests matches and fills the form from a pick, then sends the ISIN", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><HoldingForm /></QueryClientProvider>);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/^Name/), "msci");
    const option = await screen.findByRole("button", { name: /iShares Core MSCI World/ });
    await user.click(option);
    expect(screen.getByLabelText(/^Name/)).toHaveValue("iShares Core MSCI World");
    expect(screen.getByLabelText(/Symbol|Ticker/i)).toHaveValue("IWDA.AS");
    await user.type(screen.getByLabelText(/Quantity|How many/i), "3");
    await user.type(screen.getByLabelText(/Price/i), "80");
    await user.click(screen.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/api/portfolio/holdings")).toBe(true));
    expect(calls.find((c) => c.path === "/api/portfolio/holdings")?.body).toMatchObject({ isin: "IE00B4L5Y983", ticker: "IWDA.AS", currency: "EUR" });
  });

  it("looks up again when the name is edited after a pick, so the ISIN is never silently dropped", async () => {
    calls.length = 0;
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><HoldingForm /></QueryClientProvider>);
    const user = userEvent.setup();
    const field = screen.getByLabelText(/^Name/);
    await user.type(field, "msci");
    await user.click(await screen.findByRole("button", { name: /iShares Core MSCI World/ }));
    await user.type(field, "x");
    await user.keyboard("{Backspace}");
    // The name is back to the picked text, but the pick was cleared: suggestions return.
    expect(await screen.findByRole("button", { name: /iShares Core MSCI World/ })).toBeInTheDocument();
  });
});
