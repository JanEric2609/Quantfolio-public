import { render, screen, waitFor } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { reportError } from "../../lib/errorReporting";
import { RouteErrorBoundary } from "./ErrorBoundary";

vi.mock("../../lib/errorReporting", () => ({ reportError: vi.fn() }));

// What Safari says when a deploy has removed the chunk an open page asks for.
const SAFARI = "'text/html' is not a valid JavaScript MIME type for module script '/assets/FamilyShell-old.js'.";

const reload = vi.fn();

function open(message: string) {
  const router = createMemoryRouter(
    [{ path: "/family", lazy: () => Promise.reject(new TypeError(message)), errorElement: <RouteErrorBoundary /> }],
    { initialEntries: ["/family"] },
  );
  return render(<RouterProvider router={router} />);
}

describe("RouteErrorBoundary", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    reload.mockClear();
    vi.mocked(reportError).mockClear();
    vi.stubGlobal("location", { ...window.location, reload });
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it.each([
    SAFARI,
    "Importing a module script failed.",
    "Failed to fetch dynamically imported module: /assets/FamilyShell-old.js",
    "error loading dynamically imported module: /assets/FamilyShell-old.js",
  ])("reloads instead of failing when the app was updated: %s", async (message) => {
    open(message);
    await waitFor(() => expect(reload).toHaveBeenCalled());
    expect(screen.queryByText(message)).not.toBeInTheDocument();
    expect(reportError).not.toHaveBeenCalled();
  });

  it("shows and reports the error when the reload did not help", async () => {
    const first = open(SAFARI);
    await waitFor(() => expect(reload).toHaveBeenCalledTimes(1));
    first.unmount();
    open(SAFARI);
    expect(await screen.findByText(SAFARI)).toBeInTheDocument();
    expect(reload).toHaveBeenCalledTimes(1);
    expect(reportError).toHaveBeenCalled();
  });

  it("does not reload for any other crash", async () => {
    open("undefined is not an object");
    expect(await screen.findByText("undefined is not an object")).toBeInTheDocument();
    expect(reload).not.toHaveBeenCalled();
    expect(reportError).toHaveBeenCalled();
  });
});
