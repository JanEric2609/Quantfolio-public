import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InvitePage } from "./InvitePage";

function renderPage(url = "/invite#abc123abc123") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}>
        <Routes>
          <Route path="/invite" element={<InvitePage />} />
          <Route path="/invite/:token" element={<InvitePage />} />
          <Route path="/family/welcome" element={<p>welcome page</p>} />
          <Route path="/login" element={<p>login page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.restoreAllMocks());

describe("InvitePage", () => {
  it("shows the invite language, creates the account and goes to the wizard", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/accept") && init?.method === "POST") return new Response(JSON.stringify({ session: {} }), { status: 200 });
      return new Response(JSON.stringify({ valid: true, language: "de" }), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);
    renderPage();
    expect(await screen.findByLabelText("Benutzername")).toBeTruthy();
    await userEvent.type(screen.getByLabelText("Benutzername"), "mama");
    await userEvent.type(screen.getByLabelText(/Passwort/), "passwort-123");
    await userEvent.click(screen.getByRole("button", { name: "Konto erstellen" }));
    await waitFor(() => expect(screen.getByText("welcome page")).toBeTruthy());
    const post = fetchMock.mock.calls.find(([url]) => String(url).endsWith("/accept"));
    expect(JSON.parse(String(post?.[1]?.body))).toMatchObject({ token: "abc123abc123", username: "mama" });
  });

  it("still opens an older link with the token in the path", async () => {
    const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) => new Response(JSON.stringify({ valid: true, language: "de" }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    renderPage("/invite/oldtoken123456");
    expect(await screen.findByLabelText("Benutzername")).toBeTruthy();
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({ token: "oldtoken123456" });
  });

  it("explains a dead link and lets the person switch language", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "no" }), { status: 404 })));
    renderPage();
    expect(await screen.findByText(/ungültig, schon benutzt oder abgelaufen/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "EN" }));
    expect(screen.getByText(/invalid, already used or expired/)).toBeTruthy();
  });
});
