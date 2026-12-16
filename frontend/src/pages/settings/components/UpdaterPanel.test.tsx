import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { UpdaterPanel } from "./UpdaterPanel";

const api = vi.fn(async (path: string) =>
  path.endsWith("/run")
    ? { configured: true, state: "queued", busy: true, status: null }
    : { configured: true, state: "ok", busy: false, status: { state: "ok", message: "Preflight passed.", log_tail: "done" } },
);
vi.mock("../../../lib/api", () => ({ api: (...a: unknown[]) => (api as any)(...a) }));

function view() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <UpdaterPanel />
    </QueryClientProvider>,
  );
}

describe("UpdaterPanel", () => {
  it("shows status, runs a check at once and asks twice before an update", async () => {
    view();
    expect(await screen.findByText(/Preflight passed/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Update app" }));
    expect(api).not.toHaveBeenCalledWith("/api/admin/updater/run", expect.anything());
    await userEvent.click(screen.getByRole("button", { name: /Press again to update now/ }));
    expect(api).toHaveBeenCalledWith("/api/admin/updater/run", { method: "POST", body: JSON.stringify({ mode: "update" }) });
  });
});
