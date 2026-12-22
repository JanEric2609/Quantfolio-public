import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SessionList } from "./SessionList";

const calls: string[] = [];
vi.mock("../../../lib/api", () => ({
  api: (path: string) => {
    calls.push(path);
    return Promise.resolve(path === "/api/auth/sessions"
      ? [{ id: "a", device: "Firefox on Linux", created_at: "2026-12-22T10:00:00Z", last_seen_at: "2026-12-22T11:00:00Z", current: true }]
      : {});
  },
}));
vi.mock("../../../lib/pwa", () => ({ clearApiCache: () => Promise.resolve() }));

afterEach(() => vi.unstubAllGlobals());

describe("SessionList", () => {
  it("lists sign-ins and ends all of them", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    render(<QueryClientProvider client={new QueryClient()}><SessionList /></QueryClientProvider>);
    expect(await screen.findByText(/Firefox on Linux/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Sign out everywhere|Überall abmelden/ }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/login"));
    expect(calls).toContain("/api/auth/sessions/end-all");
  });
});
