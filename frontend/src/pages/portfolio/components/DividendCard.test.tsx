import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DividendCard } from "./DividendCard";

const apiMock = vi.fn();
vi.mock("../../../lib/api", () => ({ api: (...a: unknown[]) => apiMock(...a) }));

function renderCard() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><DividendCard /></QueryClientProvider>);
}

describe("DividendCard", () => {
  it("lists what is coming with its status and what was received", async () => {
    apiMock.mockResolvedValue({
      received_12m_eur: 123.4, horizon_days: 120, upcoming_total_eur: 20,
      upcoming: [{ ticker: "SAP.DE", name: "SAP", ex_date: "2026-12-20", status: "expected", per_share: 2, quantity: 10, amount_eur: 20 }],
      next: null,
    });
    renderCard();
    expect(await screen.findByText(/SAP\.DE/)).toBeInTheDocument();
    expect(screen.getByText("expected")).toBeInTheDocument();
    expect(screen.getByText(/Received in the last 12 months/)).toHaveTextContent("123");
  });

  it("says why nothing is listed", async () => {
    apiMock.mockResolvedValue({ received_12m_eur: 0, horizon_days: 120, upcoming_total_eur: 0, upcoming: [], next: null });
    renderCard();
    expect(await screen.findByText(/Accumulating funds pay no dividend out/)).toBeInTheDocument();
  });

  it("draws the twelve-month bars and names holdings it could not read", async () => {
    apiMock.mockResolvedValue({
      received_12m_eur: 0, horizon_days: 120, upcoming_total_eur: 0, upcoming: [], next: null,
      monthly: [{ month: "2027-03", announced_eur: 0, expected_eur: 10 }], unreadable: ["SAP.DE"],
    });
    renderCard();
    expect(await screen.findByTestId("dividend-months")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Could not read dividends for SAP.DE");
  });
});
