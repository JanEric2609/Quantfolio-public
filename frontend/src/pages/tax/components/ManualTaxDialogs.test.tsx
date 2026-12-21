import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AddLotDialog, DeleteRow, RecordSaleDialog } from "./ManualTaxDialogs";

const api = vi.fn();
vi.mock("../../../lib/api", () => ({ api: (...a: unknown[]) => api(...a) }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

const wrap = (ui: React.ReactNode) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

beforeEach(() => {
  api.mockReset();
  api.mockResolvedValue({ id: "x" });
});

describe("ManualTaxDialogs", () => {
  it("adds a lot with the typed values", async () => {
    wrap(<AddLotDialog />);
    await userEvent.click(screen.getByRole("button", { name: /Add lot/ }));
    const save = screen.getByRole("button", { name: /Save lot/ });
    expect(save).toBeDisabled();
    await userEvent.type(screen.getByLabelText("ISIN"), "ie00b4l5y983");
    await userEvent.type(screen.getByLabelText("Quantity"), "10");
    await userEvent.type(screen.getByLabelText("Cost basis"), "850");
    await userEvent.click(save);
    expect(api).toHaveBeenCalledTimes(1);
    const [path, init] = api.mock.calls[0];
    expect(path).toBe("/api/tax/lots");
    expect(JSON.parse(init.body)).toMatchObject({ isin: "IE00B4L5Y983", quantity: 10, cost_basis_eur: 850, fees_eur: 0, source: "manual" });
  });

  it("records a sale through the FIFO endpoint", async () => {
    wrap(<RecordSaleDialog />);
    await userEvent.click(screen.getByRole("button", { name: /Record sale/ }));
    await userEvent.type(screen.getByLabelText("ISIN"), "IE00B4L5Y983");
    await userEvent.type(screen.getByLabelText("Quantity"), "2");
    await userEvent.type(screen.getByLabelText("Price per unit"), "105.5");
    const buttons = screen.getAllByRole("button", { name: /Record sale/ });
    await userEvent.click(buttons[buttons.length - 1]);
    const [path, init] = api.mock.calls[0];
    expect(path).toBe("/api/tax/sales/fifo");
    expect(JSON.parse(init.body)).toMatchObject({ isin: "IE00B4L5Y983", sell_quantity: 2, sell_price_per_unit_eur: 105.5 });
  });

  it("asks twice before it deletes a lot or an event", async () => {
    const done = vi.fn();
    const first = wrap(<DeleteRow kind="lot" id="l1" onDone={done} />);
    await userEvent.click(screen.getByRole("button", { name: /Delete lot/ }));
    expect(api).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: /Yes, delete/ }));
    expect(api).toHaveBeenCalledWith("/api/tax/lots/l1", { method: "DELETE" });
    await vi.waitFor(() => expect(done).toHaveBeenCalled());
    first.unmount();

    wrap(<DeleteRow kind="event" id="e1" onDone={done} />);
    await userEvent.click(screen.getByRole("button", { name: /Delete event/ }));
    await userEvent.click(screen.getByRole("button", { name: /Keep/ }));
    expect(screen.getByRole("button", { name: /Delete event/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Delete event/ }));
    await userEvent.click(screen.getByRole("button", { name: /Yes, delete/ }));
    expect(api).toHaveBeenLastCalledWith("/api/tax/events/e1", { method: "DELETE" });
  });
});
