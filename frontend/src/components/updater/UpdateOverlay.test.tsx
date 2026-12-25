import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { UpdateOverlay } from "./UpdateOverlay";

vi.mock("../../lib/api", () => ({
  api: async () => ({ configured: true, state: "ok", busy: false, status: { id: "a", state: "ok" } }),
}));

describe("UpdateOverlay", () => {
  it("ignores Escape while a finished update is about to reload", async () => {
    sessionStorage.setItem("quantfolio.update-run", JSON.stringify({ key: "a", withLlm: false, startedAt: 0, seenAt: 0, step: null }));
    const view = render(
      <QueryClientProvider client={new QueryClient()}>
        <UpdateOverlay />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Update finished")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.getByText("Update finished")).toBeInTheDocument();
    expect(sessionStorage.getItem("quantfolio.update-run")).not.toBeNull();
    view.unmount();
    sessionStorage.clear();
  });
});
