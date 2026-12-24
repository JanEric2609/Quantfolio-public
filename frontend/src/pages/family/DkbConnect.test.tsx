import { beforeEach, describe, expect, it, vi } from "vitest";
import { toast } from "sonner";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DkbConnect } from "./DkbConnect";

let link: { connected: boolean; last_synced: string | null };
let syncState: string;
let depotUnread: boolean;
let dropped: number;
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
    if (path === "/api/me/dkb/sync") return { session_id: "s1", state: syncState, depot_unread: false };
    if (path.startsWith("/api/me/dkb/sync/status") && dropped-- > 0) throw new TypeError("Failed to fetch");
    if (path.startsWith("/api/me/dkb/sync/status")) return { session_id: "s1", state: "confirmed", depot_unread: depotUnread };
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
  depotUnread = false;
  dropped = 0;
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
    // The login is only deleted after the second tap.
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    await user.click(screen.getByRole("button", { name: "Ja, entfernen" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE")).toBe(true));
    expect(await screen.findByText("Die Verbindung und Ihre Zugangsdaten wurden gelöscht.")).toBeTruthy();
  });

  it("follows an update to its end after the card is closed", async () => {
    link = { connected: true, last_synced: null };
    syncState = "waiting_for_push";
    window.history.pushState({}, "", "/family/welcome");
    const done = vi.spyOn(toast, "success").mockImplementation(() => "1");
    const user = userEvent.setup();
    const { unmount } = view();
    await user.click(await screen.findByRole("button", { name: "Jetzt aktualisieren" }));
    unmount();
    await waitFor(() => expect(done).toHaveBeenCalledWith("Fertig. Ihre Daten sind aktuell."), { timeout: 5000 });
  }, 10000);

  it("keeps following when the phone drops a request during the approval", async () => {
    link = { connected: true, last_synced: null };
    syncState = "waiting_for_push";
    dropped = 1;
    const user = userEvent.setup();
    view();
    await user.click(await screen.findByRole("button", { name: "Jetzt aktualisieren" }));
    expect(await screen.findByText("Fertig. Ihre Daten sind aktuell.", undefined, { timeout: 8000 })).toBeTruthy();
    expect(screen.queryByText(/Das hat nicht geklappt/)).toBeNull();
  }, 12000);

  it("explains a failed update in plain words", async () => {
    link = { connected: true, last_synced: null };
    syncState = "failed";
    const user = userEvent.setup();
    view();
    await user.click(await screen.findByRole("button", { name: "Jetzt aktualisieren" }));
    expect(await screen.findByText(/Das hat nicht geklappt/)).toBeTruthy();
  });

  it("does not say done when the bank left out the depot", async () => {
    link = { connected: true, last_synced: null };
    syncState = "waiting_for_push";
    depotUnread = true;
    const user = userEvent.setup();
    view();
    await user.click(await screen.findByRole("button", { name: "Jetzt aktualisieren" }));
    expect(await screen.findByText(/Depot/, undefined, { timeout: 5000 })).toBeTruthy();
    expect(screen.queryByText("Fertig. Ihre Daten sind aktuell.")).toBeNull();
  }, 10000);
});
