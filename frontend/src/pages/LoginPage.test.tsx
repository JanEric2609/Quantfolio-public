import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { toast } from "sonner";
import { LoginPage } from "./LoginPage";

// Plain functions, not vi.fn(): the "not signed in" rejection must not be
// reported as a failure by a spy's result bookkeeping.
const calls: { path: string; body?: unknown }[] = [];
let initialized = false;

vi.mock("../lib/api", () => ({
  api: async (path: string, init?: { body?: string }) => {
    calls.push({ path, body: init?.body ? JSON.parse(init.body) : undefined });
    if (path === "/api/auth/status") return { initialized };
    if (path === "/api/auth/me") throw new Error("Not authenticated");
    if (path === "/api/auth/passkey/authenticate/options") return { challenge: "YWJj" };
    return {};
  },
}));

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const registerCalls = () => calls.filter((c) => c.path === "/api/auth/register");

describe("LoginPage first-run registration", () => {
  beforeEach(() => {
    calls.length = 0;
    initialized = false;
  });

  it("asks for the setup token and sends it with the registration", async () => {
    const user = userEvent.setup();
    renderPage();

    await user.type(await screen.findByLabelText("Username"), "owner");
    await user.type(screen.getByLabelText("Password"), "Sup3rSecret!");
    await user.type(screen.getByLabelText("Confirm password"), "Sup3rSecret!");
    await user.type(screen.getByLabelText("Setup token"), "  tok-123  ");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    await waitFor(() => expect(registerCalls()).toHaveLength(1));
    expect(registerCalls()[0].body).toEqual({ username: "owner", password: "Sup3rSecret!", setup_token: "tok-123" });
  });

  it("does not submit without the token", async () => {
    const user = userEvent.setup();
    renderPage();

    await user.type(await screen.findByLabelText("Username"), "owner");
    await user.type(screen.getByLabelText("Password"), "Sup3rSecret!");
    await user.type(screen.getByLabelText("Confirm password"), "Sup3rSecret!");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByText(/Enter the setup token/)).toBeInTheDocument();
    expect(registerCalls()).toHaveLength(0);
  });

  it("explains where to find the token", async () => {
    renderPage();

    expect(await screen.findByText(/FIRST-RUN SETUP/)).toBeInTheDocument();
  });

  it("shows no token field once the instance is initialised", async () => {
    initialized = true;
    renderPage();

    await screen.findByRole("button", { name: /Continue with passkey/ });
    expect(screen.queryByLabelText("Setup token")).not.toBeInTheDocument();
  });
});

describe("LoginPage passkey autofill", () => {
  beforeEach(() => {
    calls.length = 0;
    initialized = true;
  });

  it("starts the silent passkey request when the browser supports conditional UI", async () => {
    const get = vi.fn(() => new Promise(() => {}));
    vi.stubGlobal("PublicKeyCredential", Object.assign(function PublicKeyCredential() {}, { isConditionalMediationAvailable: async () => true }));
    Object.defineProperty(navigator, "credentials", { value: { get }, configurable: true });
    renderPage();
    await waitFor(() => expect(calls.some((c) => c.path === "/api/auth/passkey/authenticate/options")).toBe(true));
    await waitFor(() => expect(get).toHaveBeenCalled());
    expect((get.mock.calls[0] as unknown[])[0]).toMatchObject({ mediation: "conditional" });
    expect(await screen.findByLabelText("Username")).toHaveAttribute("autocomplete", "username webauthn");
    vi.unstubAllGlobals();
  });
});

describe("LoginPage passkey button", () => {
  it("stays usable while the silent autofill request is pending", async () => {
    calls.length = 0;
    initialized = true;
    Object.defineProperty(navigator, "credentials", { value: { get: vi.fn(() => new Promise(() => {})) }, configurable: true });
    vi.stubGlobal("PublicKeyCredential", Object.assign(function PublicKeyCredential() {}, { isConditionalMediationAvailable: async () => true }));
    renderPage();
    await waitFor(() => expect(navigator.credentials.get).toHaveBeenCalled());
    expect(screen.getByRole("button", { name: /Continue with passkey/ })).toBeEnabled();
    vi.unstubAllGlobals();
  });
});

describe("LoginPage passkey errors", () => {
  it("keeps quiet about a browser refusal nobody asked for, and words a clicked one plainly", async () => {
    initialized = true;
    const get = vi.fn(() => Promise.reject(new DOMException("Resident credentials are not supported", "NotSupportedError")));
    Object.defineProperty(navigator, "credentials", { value: { get }, configurable: true });
    vi.stubGlobal("PublicKeyCredential", Object.assign(function PublicKeyCredential() {}, { isConditionalMediationAvailable: async () => true }));
    const error = vi.spyOn(toast, "error");
    renderPage();
    await waitFor(() => expect(get).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 0));
    expect(error).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: /Continue with passkey/ }));
    await waitFor(() => expect(error).toHaveBeenCalledWith("Fingerprint or face sign-in did not work here. Please sign in with your password."));
    vi.unstubAllGlobals();
    error.mockRestore();
  });
});
