import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { translate } from "../../lib/i18n";
import { costBasis, currentMix, investedAmount, shareByType } from "./familyData";
import { FamilyShell } from "./FamilyShell";
import { FamilyHoldings, FamilyOverview, FamilyLearn, FamilySettings } from "./FamilyPages";
import { FamilyWizard } from "./FamilyWizard";
import { FamilyAccountsPage } from "../settings/FamilyAccountsPage";
import { useUiStore } from "../../lib/store";

type Me = { username: string; role: string; preferences: { language: string; ui_mode: string; sections: string[]; knowledge_level?: string; onboarded: boolean } };
let me: Me;
let positions: unknown[];
let uncounted: unknown[] = [];
let dkbConnected = false;
const calls: { path: string; method?: string; body?: unknown }[] = [];

vi.mock("../../lib/pwa", () => ({ clearApiCache: async () => {} }));
// jsdom has no canvas.
vi.mock("../../components/charts/DonutChart", () => ({ DonutChart: () => null }));
vi.mock("../../components/charts/LineChart", () => ({ LineChart: () => null }));
vi.mock("../../lib/api", () => ({
  api: async (path: string, init?: { method?: string; body?: string }) => {
    calls.push({ path, method: init?.method, body: init?.body ? JSON.parse(init.body) : undefined });
    if (path === "/api/me") return me;
    if (path === "/api/me/dkb") return { connected: dkbConnected, last_synced: null };
    if (path === "/api/me/preferences") {
      me = { ...me, preferences: { ...me.preferences, ...JSON.parse(init!.body!) } };
      return me.preferences;
    }
    if (path === "/api/portfolio/wealth")
      return { total_value: 1500, positions, uncounted_positions: uncounted };
    if (path === "/api/portfolio/holdings") return [{ id: "h1", name: "World ETF", ticker: "IWDA.AS", asset_type: "etf", quantity: "10", avg_buy_price: "100" }];
    if (path === "/api/family/invites") return [];
    if (path === "/api/family/users") return init?.method === "POST" ? {} : [{ id: "u1", username: "mum", language: "de", onboarded: false }];
    return {};
  },
}));

function page(path: string) {
  const router = createMemoryRouter(
    [
      { path: "/", element: <p>owner home</p> },
      {
        path: "/family",
        element: <FamilyShell />,
        children: [
          { index: true, element: <FamilyOverview /> },
          { path: "welcome", element: <FamilyWizard /> },
          { path: "learn", element: <FamilyLearn /> },
          { path: "holdings", element: <FamilyHoldings /> },
          { path: "settings", element: <FamilySettings /> },
        ],
      },
      { path: "/settings/family", element: <FamilyAccountsPage /> },
      { path: "/login", element: <p>login</p> },
    ],
    { initialEntries: [path] },
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  calls.length = 0;
  uncounted = [];
  positions = [{ id: "h1", name: "World ETF", symbol: "IWDA.AS", quantity: 10, current_value: 1500, asset_type: "etf" }];
  me = { username: "mum", role: "family", preferences: { language: "de", ui_mode: "simple", sections: ["overview", "learn"], onboarded: true } };
});

describe("family helpers", () => {
  it("translates both languages", () => {
    expect(translate("de", "navOverview")).toBe("Übersicht");
    expect(translate("en", "navOverview")).toBe("Overview");
  });
  it("counts a typed entry the bank also reports at the bank's quantity", () => {
    const bank = { id: "bank", isin: "IE00B4L5Y983", name: "x", symbol: null, quantity: 4, current_value: 400, asset_type: "etf", broker: "DKB" };
    const typed = { ...bank, id: "hand", broker: undefined, quantity: 10 };
    const holdings = [{ id: "hand", isin: "IE00B4L5Y983", name: "x", ticker: null, asset_type: "etf", quantity: "10", avg_buy_price: "90" }];
    expect(costBasis([bank], holdings, [typed])).toBe(360);
  });
  it("computes invested amount and shares", () => {
    expect(investedAmount([{ id: "a", name: "x", ticker: null, asset_type: "etf", quantity: "2", avg_buy_price: "50" }])).toBe(100);
    const rows = shareByType([
      { id: "a", name: "a", symbol: null, quantity: 1, current_value: 75, asset_type: "etf" },
      { id: "b", name: "b", symbol: null, quantity: 1, current_value: 25, asset_type: null },
    ]);
    expect(rows[0]).toMatchObject({ type: "etf", share: 0.75 });
    expect(rows[1].type).toBe("other");
    const bondFund = { id: "c", name: "c", symbol: null, quantity: 1, current_value: 10, asset_type: "etf", asset_class: "bonds" };
    expect(shareByType([bondFund])[0]).toMatchObject({ type: "bonds", share: 1 });
  });
});

describe("figures with bank data", () => {
  const position = { id: "p1", isin: "IE00", name: "x", symbol: null, quantity: 2, current_value: 120, asset_type: "etf", asset_class: "equities" };
  const holding = { id: "h9", isin: "IE00", name: "x", ticker: null, asset_type: "etf", quantity: "2", avg_buy_price: "50" };
  it("gives a cost basis only when every purchase price is known", () => {
    expect(costBasis([position], [holding])).toBe(100);
    expect(costBasis([position], [{ ...holding, avg_buy_price: null }])).toBeNull();
    expect(costBasis([position], [])).toBeNull();
  });
  it("counts account money as cash in the mix", () => {
    expect(currentMix([position], 120)).toMatchObject({ equities: 50, cash: 50 });
  });
});

describe("family interface", () => {
  it("shows the overview in German and only the chosen sections", async () => {
    page("/family");
    expect(await screen.findByText("Gesamtwert")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Erklärt" }).length).toBeGreaterThan(0);
    expect(screen.queryByRole("link", { name: "Merkliste" })).not.toBeInTheDocument();
  });

  it("larger text switches the page text size and remembers it", async () => {
    page("/family");
    const btn = await screen.findByRole("button", { name: "Schriftgröße" });
    await userEvent.click(btn);
    expect(document.documentElement.dataset.textSize).toBe("large");
    expect(localStorage.getItem("quantfolio:textSize")).toBe("large");
    await userEvent.click(btn);
    expect(document.documentElement.dataset.textSize).toBe("normal");
  });

  it("sends the owner back to the full interface", async () => {
    me.role = "admin";
    page("/family");
    expect(await screen.findByText("owner home")).toBeInTheDocument();
  });

  it("sends a new family account to the wizard", async () => {
    me.preferences.onboarded = false;
    page("/family");
    expect(await screen.findByText("Welche Sprache möchten Sie?")).toBeInTheDocument();
  });

  it("wizard saves language, sections and onboarding", async () => {
    me.preferences.onboarded = false;
    const user = userEvent.setup();
    page("/family/welcome");
    await user.click(await screen.findByRole("button", { name: "English" }));
    await user.click(screen.getByRole("radio", { name: /Some knowledge/ }));
    await user.click(screen.getByRole("button", { name: "Next" }));
    await user.click(screen.getByLabelText(/DKB/));
    await user.click(screen.getByRole("button", { name: "Next" }));
    await user.click(screen.getByLabelText(/Watchlist/));
    await user.click(screen.getByRole("button", { name: "Next" }));
    await user.click(screen.getByRole("button", { name: "Done" }));
    await waitFor(() => expect(calls.some((c) => (c.body as { onboarded?: boolean })?.onboarded === true)).toBe(true));
    const final = calls.filter((c) => c.path === "/api/me/preferences").at(-1)!.body as { language: string; sections: string[]; knowledge_level: string; brokers: string[] };
    expect(final.language).toBe("en");
    expect(final.knowledge_level).toBe("informed");
    expect(final.sections).toContain("watchlist");
    expect(final.brokers).toEqual(["dkb"]);
  });

  it("settings lets a member add or remove a bank and a feature", async () => {
    const user = userEvent.setup();
    page("/family/settings");
    await user.click(await screen.findByLabelText(/DKB/));
    await waitFor(() => expect(calls.some((c) => JSON.stringify((c.body as { brokers?: string[] })?.brokers) === '["dkb"]')).toBe(true));
    await user.click(screen.getByLabelText(/Watchlist|Merkliste/));
    await waitFor(() => expect(calls.some((c) => (c.body as { sections?: string[] })?.sections?.includes("watchlist"))).toBe(true));
  });

  it("settings toggles the language", async () => {
    const user = userEvent.setup();
    page("/family/settings");
    await user.click(await screen.findByRole("button", { name: "English" }));
    await waitFor(() => expect(calls.some((c) => (c.body as { language?: string })?.language === "en")).toBe(true));
  });

  it("settings changes the knowledge level", async () => {
    const user = userEvent.setup();
    page("/family/settings");
    await user.click(await screen.findByRole("radio", { name: /Erfahren/ }));
    await waitFor(() => expect(calls.some((c) => (c.body as { knowledge_level?: string })?.knowledge_level === "expert")).toBe(true));
  });

  it("learn page explains in plain words", async () => {
    page("/family/learn");
    expect(await screen.findByText("Was ist ein ETF?")).toBeInTheDocument();
  });

  it("offers to remove only what was entered by hand, and points out a double entry", async () => {
    const etf = { name: "World ETF", symbol: "IWDA.AS", isin: "IE00B4L5Y983", quantity: 10, current_value: 1500, asset_type: "etf" };
    positions = [{ ...etf, id: "bank", source: "dkb", broker: "DKB" }];
    uncounted = [{ ...etf, id: "hand", source: "manual" }];
    const user = userEvent.setup();
    page("/family/holdings");
    expect(await screen.findByText(/zählen sie nur einmal/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Entfernen" }));
    // Nothing is deleted on the first tap.
    expect(calls.find((c) => c.method === "DELETE")).toBeUndefined();
    await user.click(screen.getByRole("button", { name: "Ja, entfernen" }));
    await waitFor(() => expect(calls.find((c) => c.method === "DELETE")?.path).toBe("/api/portfolio/holdings/hand"));
  });
});

describe("owner family accounts page", () => {
  it("lists and creates accounts", async () => {
    useUiStore.setState({ lang: "de" });
    const user = userEvent.setup();
    page("/settings/family");
    expect(await screen.findByText("mum")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Benutzername"), "dad");
    await user.type(screen.getByLabelText(/Passwort/), "long-password-1");
    await user.click(screen.getByRole("button", { name: "Konto erstellen" }));
    await waitFor(() =>
      expect(calls.some((c) => c.path === "/api/family/users" && c.method === "POST")).toBe(true),
    );
  });
});

describe("first visit", () => {
  it("opens every set-up step and every section at the top, not where the last one was scrolled to", async () => {
    const scrollTo = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    me.preferences.onboarded = false;
    page("/family/welcome");
    const next = await screen.findByRole("button", { name: "Weiter" });
    scrollTo.mockClear();
    await userEvent.click(next);
    expect(scrollTo).toHaveBeenCalledTimes(1);
    await userEvent.click(screen.getByRole("button", { name: "Weiter" }));
    await userEvent.click(screen.getByRole("button", { name: "Weiter" }));
    scrollTo.mockClear();
    await userEvent.click(screen.getByRole("button", { name: "Später" }));
    await waitFor(() => expect(scrollTo).toHaveBeenCalledWith(0, 0)); // the overview
    scrollTo.mockClear();
    await userEvent.click(screen.getAllByRole("link", { name: "Erklärt" })[0]);
    await waitFor(() => expect(scrollTo).toHaveBeenCalledWith(0, 0));
    scrollTo.mockRestore();
  });
  it("shows no section links while the set-up is unfinished, and its language follows the header button", async () => {
    me = { ...me, preferences: { ...me.preferences, onboarded: false } };
    page("/family/welcome");
    expect(await screen.findByText("Welche Sprache möchten Sie?")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Übersicht" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Sprache" }));
    expect(await screen.findByText("Which language do you prefer?")).toBeInTheDocument();
  });

  it("asks a connected DKB member to fetch data rather than to connect again", async () => {
    dkbConnected = true;
    positions = [];
    me = { ...me, preferences: { ...me.preferences, brokers: ["dkb"] } as Me["preferences"] };
    page("/family");
    expect(await screen.findByText("Die DKB ist verbunden. Holen Sie jetzt Ihre Daten.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Jetzt aktualisieren" })).toBeInTheDocument();
    dkbConnected = false;
  });
});
