import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AdmittedFactors } from "./AdmittedFactors";

const apiMock = vi.fn();
vi.mock("../../../lib/api", () => ({ api: (...a: unknown[]) => apiMock(...a) }));

const renderIt = () =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AdmittedFactors /></QueryClientProvider>);

describe("AdmittedFactors", () => {
  it("lists kept factors with their IC", async () => {
    apiMock.mockResolvedValue([{ id: "1", name: "mom_12_1", ic: 0.042, icir: 0.8, created_at: "2026-10-01T00:00:00Z" }]);
    renderIt();
    expect(await screen.findByText("mom_12_1")).toBeInTheDocument();
    expect(screen.getByText("0,042")).toBeInTheDocument();
  });

  it("says none yet when the library is empty", async () => {
    apiMock.mockResolvedValue([]);
    renderIt();
    expect(await screen.findByText(/None yet/)).toBeInTheDocument();
  });
});
