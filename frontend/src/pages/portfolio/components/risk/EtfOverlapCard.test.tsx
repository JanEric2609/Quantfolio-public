import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { EtfOverlapCard } from "./EtfOverlapCard";

const apiMock = vi.fn();
vi.mock("../../../../lib/api", () => ({ api: (...a: unknown[]) => apiMock(...a) }));

function renderCard() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><EtfOverlapCard /></QueryClientProvider>);
}

describe("EtfOverlapCard", () => {
  it("lists the most overlapping pair first, as a share of the fund", async () => {
    apiMock.mockResolvedValue({
      details: [
        { etf_a: "AAA", etf_b: "BBB", overlap: 0.12, common_holdings: [1, 2] },
        { etf_a: "AAA", etf_b: "CCC", overlap: 0.64, common_holdings: [1, 2, 3] },
      ],
    });
    renderCard();
    const rows = await screen.findAllByRole("listitem");
    expect(rows[0].textContent).toContain("CCC");
    expect(rows[0].textContent).toContain("64");
    expect(rows[0].textContent).toContain("3 shared");
  });

  it("says why when there is nothing to compare", async () => {
    apiMock.mockResolvedValue({ details: [], message: "Need at least two ETF holdings to compute overlap." });
    renderCard();
    expect(await screen.findByText(/at least two ETF holdings/)).toBeInTheDocument();
  });

  it("says the load failed instead of claiming there are too few ETFs", async () => {
    apiMock.mockRejectedValue(new Error("404"));
    renderCard();
    expect(await screen.findByRole("alert")).toHaveTextContent("could not be loaded");
  });
});
