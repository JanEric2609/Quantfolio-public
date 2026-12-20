import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DkbConnect } from "./DkbConnect";

let link: { connected: boolean; last_synced: string | null };
let syncState: string;
const calls: { path: string; method?: string; body?: string }[] = [];

vi.mock("../../lib/api", () => ({
  api: async (path: string, init?: { method?: string; body?: string }) => {
    calls.push({ path, method: init?.method, body: init?.body });
    if (path === "/api/me") return { username: "mum", role: "family", preferences: { language: "de", sections: [], onboarded: true, ui_mode: "simple" } };
    if (path === "/api/me/dkb" && !init?.method) return link;
    if (path === "/api/me/dkb" && init?.method === "PUT") {
      link = { connected: true, last_synced: null };
      return link;
    }
    if (path === "/api/me/dkb" && init?.method === "DELETE") return { ok: true };
    if (path === "/api/me/dkb/sync") return { session_id: "s1", state: syncState };
    return {};
  },
}));

function view() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <DkbConnect />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  calls.length = 0;
  link = { connected: false, last_synced: null };
  syncState = "confirmed";
});

describe("DkbConnect", () => {
  it("saves the login, then updates and removes", async () => {
    const user = userEvent.setup();
    view();
    await user.type(await screen.findByLabelText("DKB-Anmeldename"), "mum-login");
    await user.type(screen.getByLabelText("DKB-PIN"), "123456");
    await user.click(screen.getByRole("button", { name: "Zugangsdaten speichern" }));
    const put = calls.find((c) => c.method === "PUT");
    expect(JSON.parse(put!.body!)).toEqual({ username: "mum-login", pin: "123456" });
    await user.click(await screen.findByRole("button", { name: "Jetzt aktualisieren" }));
    expect(await screen.findByText("Fertig. Ihre Daten sind aktuell.")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Verbindung entfernen" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE")).toBe(true));
    expect(await screen.findByText("Die Verbindung und Ihre Zugangsdaten wurden gelöscht.")).toBeTruthy();
  });

  it("explains a failed update in plain words", async () => {
    link = { connected: true, last_synced: null };
    syncState = "failed";
    const user = userEvent.setup();
    view();
    await user.click(await screen.findByRole("button", { name: "Jetzt aktualisieren" }));
    expect(await screen.findByText(/Das hat nicht geklappt/)).toBeTruthy();
  });
});
