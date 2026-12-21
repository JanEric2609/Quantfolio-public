import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AdmittedFactors } from "./AdmittedFactors";

const api = vi.fn();
vi.mock("../../../lib/api", () => ({ api: (...a: unknown[]) => api(...a) }));

beforeEach(() => {
  api.mockReset();
  api.mockImplementation(async (path: string) => {
    if (path.startsWith("/api/alphacrafter/factors/library")) return [{ id: "f1", name: "mom_12_1", ic: 0.04, icir: 0.5, created_at: "2026-11-01T00:00:00Z" }];
    if (path === "/api/alphacrafter/diagnostics") return { status: "passed", summary: "All checks passed", steps: [{ key: "bars", label: "Price bars", status: "passed", message: "fresh" }] };
    return { id: "f1" };
  });
});

const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AdmittedFactors /></QueryClientProvider>);

describe("AdmittedFactors", () => {
  it("retires a factor only after a second click", async () => {
    mount();
    await userEvent.click(await screen.findByRole("button", { name: "Retire" }));
    expect(api).not.toHaveBeenCalledWith("/api/alphacrafter/factors/f1/retire", expect.anything());
    await userEvent.click(screen.getByRole("button", { name: "Keep" }));
    await userEvent.click(screen.getByRole("button", { name: "Retire" }));
    await userEvent.click(screen.getByRole("button", { name: "Retire it" }));
    expect(api).toHaveBeenCalledWith("/api/alphacrafter/factors/f1/retire", { method: "POST" });
  });

  it("runs the pipeline check and lists its steps", async () => {
    mount();
    await userEvent.click(await screen.findByRole("button", { name: "Check the factor pipeline" }));
    expect(await screen.findByText("All checks passed")).toBeInTheDocument();
    expect(screen.getByText(/Price bars: passed\. fresh/)).toBeInTheDocument();
  });
});
