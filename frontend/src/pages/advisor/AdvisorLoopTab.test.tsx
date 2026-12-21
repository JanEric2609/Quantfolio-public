import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AdvisorLoopTab } from "./AdvisorLoopTab";

const api = vi.fn();
vi.mock("../../lib/api", async (importOriginal) => ({ ...(await importOriginal<object>()), api: (...a: unknown[]) => api(...a) }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

beforeEach(() => {
  api.mockReset();
  api.mockImplementation(async (path: string) => (path === "/api/advisor/cycle/latest" ? { portfolio_id: null } : { status: "completed" }));
});

describe("AdvisorLoopTab", () => {
  it("offers to run today's cycle when none has run yet", async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><AdvisorLoopTab /></MemoryRouter></QueryClientProvider>);
    await userEvent.click(await screen.findByRole("button", { name: "Run today's cycle now" }));
    expect(api).toHaveBeenCalledWith("/api/advisor/cycle/run", { method: "POST" });
  });
});
