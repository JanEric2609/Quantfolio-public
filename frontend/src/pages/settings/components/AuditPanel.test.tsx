import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { AuditPanel } from "./AuditPanel";

const api = vi.fn(async () => [
  { id: "1", event_type: "sync", source: "dkb", severity: "critical", message: "Sync failed", created_at: "2026-11-30T10:00:00Z" },
]);
vi.mock("../../../lib/api", () => ({ api: (...a: unknown[]) => (api as any)(...a) }));

describe("AuditPanel", () => {
  it("lists events and filters by severity", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <AuditPanel />
      </QueryClientProvider>,
    );
    expect(await screen.findByText(/Sync failed/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "critical" }));
    expect(api).toHaveBeenCalledWith("/api/audit?limit=50&severity=critical");
  });
});
