import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PasskeyOffer } from "./PasskeyOffer";
import { FamilyPasskeys } from "./FamilyPasskeys";

let keys: { id: string; name: string; created_at: string }[] = [];
const calls: { path: string; method?: string }[] = [];

vi.mock("../../lib/api", () => ({
  api: async (path: string, init?: { method?: string }) => {
    calls.push({ path, method: init?.method });
    if (path === "/api/auth/passkey/credentials" && !init?.method) return keys;
    if (path === "/api/me") return { username: "mum", role: "family", preferences: { language: "de", ui_mode: "simple", sections: ["overview"], onboarded: true } };
    return {};
  },
}));

function view(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

beforeEach(() => {
  keys = [];
  calls.length = 0;
  window.localStorage.clear();
  vi.stubGlobal("PublicKeyCredential", function PublicKeyCredential() {});
});
afterEach(() => vi.unstubAllGlobals());

describe("PasskeyOffer", () => {
  it("offers once in German, and stops after two dismissals", async () => {
    const first = view(<PasskeyOffer />);
    expect(await screen.findByText("Anmelden mit Fingerabdruck oder Gesicht")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Nicht jetzt" }));
    expect(screen.queryByText("Anmelden mit Fingerabdruck oder Gesicht")).toBeNull();
    first.unmount();
    const second = view(<PasskeyOffer />);
    await userEvent.click(await screen.findByRole("button", { name: "Nicht jetzt" }));
    second.unmount();
    view(<PasskeyOffer />);
    await waitFor(() => expect(calls.some((c) => c.path === "/api/auth/passkey/credentials")).toBe(true));
    expect(screen.queryByText("Anmelden mit Fingerabdruck oder Gesicht")).toBeNull();
  });

  it("stays away when a passkey exists or the browser has none", async () => {
    keys = [{ id: "k1", name: "Phone", created_at: "2026-12-01T10:00:00Z" }];
    view(<PasskeyOffer />);
    await waitFor(() => expect(calls.length).toBeGreaterThan(0));
    expect(screen.queryByRole("button", { name: "Jetzt einrichten" })).toBeNull();
  });
});

describe("FamilyPasskeys", () => {
  it("lists devices, nudges to add a second one and removes one", async () => {
    keys = [{ id: "k1", name: "Phone", created_at: "2026-12-01T10:00:00Z" }];
    view(<FamilyPasskeys />);
    expect(await screen.findByText(/Phone/)).toBeInTheDocument();
    expect(screen.getByText(/zweites Gerät/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Entfernen" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE")).toBe(true));
  });

  it("renders nothing without passkey support", () => {
    vi.stubGlobal("PublicKeyCredential", undefined);
    const { container } = view(<FamilyPasskeys />);
    expect(container.textContent).toBe("");
  });
});
