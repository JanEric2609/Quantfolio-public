import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { TradesTab } from "./TradesTab";

const api = vi.fn();
vi.mock("../../lib/api", () => ({ api: (...a: unknown[]) => api(...a) }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

const holdings = [{ id: "h1", name: "World ETF", asset_type: "etf", quantity: "3", avg_buy_price: "90", currency: "EUR", dkb_available: false }];
const trades = [{ id: "t1", holding_id: "h1", type: "buy", date: "2026-12-01", quantity: "2", price: "90", fees: "1", notes: "first" }];

function mount() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><TradesTab /></QueryClientProvider>);
}

beforeEach(() => {
  api.mockReset();
  api.mockImplementation(async (path: string, init?: { method?: string }) => {
    if (path === "/api/portfolio/holdings") return holdings;
    if (path === "/api/portfolio/transactions" && !init?.method) return trades;
    return { id: "new" };
  });
});

describe("TradesTab", () => {
  it("shows the holding's name next to the logged trade and removes it on request", async () => {
    mount();
    expect(await screen.findByText("World ETF")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(api).toHaveBeenCalledWith("/api/portfolio/transactions/t1", { method: "DELETE" });
  });

  it("logs a trade against a holding", async () => {
    mount();
    await screen.findByText("World ETF");
    await userEvent.click(screen.getByRole("button", { name: "Log a trade" }));
    const save = screen.getByRole("button", { name: "Save trade" });
    expect(save).toBeDisabled();
    await userEvent.selectOptions(screen.getByLabelText("Holding"), "h1");
    await userEvent.selectOptions(screen.getByLabelText("Type"), "sell");
    await userEvent.type(screen.getByLabelText("Quantity"), "1");
    await userEvent.type(screen.getByLabelText("Price"), "95");
    await userEvent.click(save);
    const post = api.mock.calls.find(([p, i]) => p === "/api/portfolio/transactions" && i?.method === "POST");
    expect(post).toBeTruthy();
    expect(JSON.parse(post![1].body)).toMatchObject({ holding_id: "h1", type: "sell", quantity: "1", price: "95", fees: "0" });
  });
});
