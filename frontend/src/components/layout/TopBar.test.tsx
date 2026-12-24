import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useUiStore } from "../../lib/store";
import { TooltipProvider } from "../ui/tooltip";
import { TopBar } from "./TopBar";

const calls: { path: string; body?: string }[] = [];
vi.mock("../../lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../lib/api")>()),
  api: async (path: string, init?: { body?: string }) => {
    calls.push({ path, body: init?.body });
    return {};
  },
}));

afterEach(() => {
  calls.length = 0;
  useUiStore.setState({ lang: "en" });
});

describe("TopBar language switch", () => {
  it("switches to German and remembers it on the account", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <TooltipProvider>
          <RouterProvider router={createMemoryRouter([{ path: "/", element: <TopBar />, handle: { title: "Home" } }])} />
        </TooltipProvider>
      </QueryClientProvider>,
    );
    await userEvent.click(screen.getByRole("button", { name: "DE: Sprache auf Deutsch umstellen" }));
    expect(useUiStore.getState().lang).toBe("de");
    await waitFor(() => expect(calls.some((c) => c.path === "/api/me/preferences" && c.body?.includes('"de"'))).toBe(true));
    expect(screen.getByRole("button", { name: "EN: Switch language to English" })).toBeInTheDocument();
  });
});
