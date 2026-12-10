import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { InBookChip } from "./InBookChip";

const apiMock = vi.fn();
vi.mock("../../lib/api", () => ({ api: (...a: unknown[]) => apiMock(...a) }));

function renderChip() {
  return render(<MemoryRouter><QueryClientProvider client={new QueryClient()}><InBookChip ticker="SAP.DE" /></QueryClientProvider></MemoryRouter>);
}

describe("InBookChip", () => {
  it("shows the share of the book and links to the X-ray", async () => {
    apiMock.mockResolvedValue({ held: true, name: "SAP", value_eur: 1234, share: 0.042, quantity: 10 });
    renderChip();
    const chip = await screen.findByTestId("in-book-chip");
    expect(chip).toHaveTextContent("In your book");
    expect(chip).toHaveAttribute("href", "/portfolio/risk");
    expect(apiMock).toHaveBeenCalledWith("/api/portfolio/position-share?ticker=SAP.DE");
  });

  it("shows nothing for an instrument the book does not hold", async () => {
    apiMock.mockResolvedValue({ held: false, name: null, value_eur: 0, share: 0, quantity: 0 });
    renderChip();
    await vi.waitFor(() => expect(apiMock).toHaveBeenCalled());
    expect(screen.queryByTestId("in-book-chip")).not.toBeInTheDocument();
  });
});
