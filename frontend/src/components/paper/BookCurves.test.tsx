import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { BookCurves } from "./BookCurves";

const apiMock = vi.fn();
vi.mock("../../lib/api", () => ({ api: (...a: unknown[]) => apiMock(...a) }));

function renderIt() {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><BookCurves /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("BookCurves", () => {
  it("shows each book's gap to MSCI World with a plain word and a warning under 30 days", async () => {
    apiMock.mockResolvedValue({
      min_days: 30,
      books: [
        { id: "a", name: "Mandate B", mandate: "B", managed_by: "llm", start: "2026-11-01", days: 40, book_index: 104, benchmark_index: 102, excess_pts: 2, word: "Ahead of MSCI World",
          series: [{ date: "2026-11-01", book: 100, benchmark: 100 }, { date: "2026-12-10", book: 104, benchmark: 102 }] },
        { id: "b", name: "Sleeve", mandate: "A", managed_by: "advisor", start: "2026-12-05", days: 5, book_index: 99, benchmark_index: 100, excess_pts: -1, word: "Too early", series: [] },
      ],
    });
    renderIt();
    expect(await screen.findByText("Mandate B")).toBeInTheDocument();
    expect(screen.getByText("Ahead of MSCI World")).toBeInTheDocument();
    expect(screen.getByText(/\+2\.0 pts vs MSCI World/)).toBeInTheDocument();
    expect(screen.getByText(/too short to say anything/)).toBeInTheDocument();
    expect(screen.getAllByRole("img").length).toBe(1);
  });

  it("renders nothing when the answer has no books", async () => {
    apiMock.mockResolvedValue({ id: "x" });
    const { container } = renderIt();
    await new Promise((r) => setTimeout(r, 20));
    expect(container.querySelector("[data-testid='book-curves']")).toBeNull();
  });
});
