import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { ResidencyCard } from "./ResidencyCard";

const api = vi.fn(async (path: string, opts?: { method?: string }) =>
  opts?.method === "POST" ? {} : { periods: [{ id: "1", country: "NL", valid_from: "2024-01-01", valid_to: null }] },
);
vi.mock("../../../lib/api", () => ({ api: (...a: [string, { method?: string }?]) => api(...a) }));

describe("ResidencyCard", () => {
  it("lists periods and adds one", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <ResidencyCard />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Netherlands")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Add period" }));
    expect(api).toHaveBeenCalledWith("/api/tax/residency", expect.objectContaining({ method: "POST" }));
  });
});
