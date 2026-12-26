import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FamilyTax } from "./FamilyTax";
import { useUiStore } from "../../lib/store";

vi.mock("../../lib/api", () => ({
  api: vi.fn(async (url: string) => url.startsWith("/api/me/tax-estimate") ? {
    tax_year: 2026, dividends_taxable_eur: 0, vorabpauschale_taxable_eur: 800, taxable_eur: 800, allowance_eur: 1000,
    allowance_left_eur: 200, tax_eur: 0, funds: [], not_estimated: [],
  } : {}),
}));
vi.mock("../../lib/i18n", () => ({ useT: () => ({ t: (key: string) => key, lang: "de" }) }));

const page = () => render(<QueryClientProvider client={new QueryClient()}><FamilyTax /></QueryClientProvider>);

describe("family exemption order", () => {
  beforeEach(() => localStorage.clear());

  it("warns while no order is entered, then flags one that is too low or too high", async () => {
    page();
    expect(await screen.findByText("txOrderMissing")).toBeInTheDocument();
    const input = screen.getByLabelText("txOrder");
    fireEvent.change(input, { target: { value: "500" } });
    expect(screen.getByText("txOrderTooLow")).toBeInTheDocument();
    fireEvent.change(input, { target: { value: "1500" } });
    expect(screen.getByText("txOrderTooHigh")).toBeInTheDocument();
    expect(screen.queryByText("txOrderTooLow")).not.toBeInTheDocument();
  });

  it("reads a German thousands dot", async () => {
    useUiStore.setState({ lang: "de" });
    page();
    await screen.findByText("txOrderMissing");
    fireEvent.change(screen.getByLabelText("txOrder"), { target: { value: "1.500" } });
    expect(screen.getByText("txOrderTooHigh")).toBeInTheDocument();
  });
});
