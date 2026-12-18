import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Toaster } from "../ui/toaster";
import { pwaState } from "../../test/mocks/pwaRegister";
import { UPDATE_CHECK_MS, UpdatePrompt } from "./UpdatePrompt";

beforeEach(() => {
  pwaState.needRefresh = false;
  pwaState.updated = [];
  vi.useRealTimers();
});

describe("UpdatePrompt", () => {
  it("stays quiet while there is no new version", () => {
    render(<><Toaster /><UpdatePrompt /></>);
    expect(screen.queryByText("A new version is ready")).not.toBeInTheDocument();
  });

  it("offers a Reload that activates the waiting version", async () => {
    pwaState.needRefresh = true;
    render(<><Toaster /><UpdatePrompt /></>);
    expect(await screen.findByText("A new version is ready")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Reload" }));
    expect(pwaState.updated).toEqual([true]);
  });

  it("asks the server for a new version every hour once registered", () => {
    vi.useFakeTimers();
    const update = vi.fn().mockResolvedValue(undefined);
    render(<UpdatePrompt />);
    pwaState.registered?.("/sw.js", { update });
    vi.advanceTimersByTime(UPDATE_CHECK_MS * 2);
    expect(update).toHaveBeenCalledTimes(2);
    pwaState.registered?.("/sw.js", undefined);
  });

  it("keeps one hourly loop and survives a failed or offline check", async () => {
    vi.useFakeTimers();
    const first = vi.fn().mockResolvedValue(undefined);
    const second = vi.fn().mockRejectedValue(new Error("offline"));
    render(<UpdatePrompt />);
    pwaState.registered?.("/sw.js", { update: first });
    pwaState.registered?.("/sw.js", { update: second });
    await vi.advanceTimersByTimeAsync(UPDATE_CHECK_MS);
    expect(first).not.toHaveBeenCalled();
    expect(second).toHaveBeenCalledTimes(1);
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    await vi.advanceTimersByTimeAsync(UPDATE_CHECK_MS);
    expect(second).toHaveBeenCalledTimes(1);
    vi.restoreAllMocks();
  });
});
