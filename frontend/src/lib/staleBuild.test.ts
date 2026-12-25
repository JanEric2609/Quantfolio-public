import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// What Safari says when a deploy has removed the chunk an open page asks for.
const SAFARI = "'text/html' is not a valid JavaScript MIME type for module script '/assets/FamilyShell-old.js'.";

const reload = vi.fn();
const failing = (message: string) => () => Promise.reject(new TypeError(message));
/** A new page: the module's memory is gone, sessionStorage is not. */
const load = async () => {
  vi.resetModules();
  return (await import("./staleBuild")).withStaleBuildReload;
};
const settled = (p: Promise<unknown>) =>
  Promise.race([p.then(() => "resolved", () => "rejected"), new Promise((r) => setTimeout(() => r("pending"), 20))]);

describe("withStaleBuildReload", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    reload.mockClear();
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
    "Unable to preload CSS for /assets/index-old.css",
  ])("reloads instead of failing when the app was updated: %s", async (message) => {
    const wrap = await load();
    expect(await settled(wrap(failing(message)))).toBe("pending");
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("reloads once when a layout and its page both fail", async () => {
    const wrap = await load();
    const both = [wrap(failing(SAFARI)), wrap(failing(SAFARI))];
    expect(await Promise.all(both.map(settled))).toEqual(["pending", "pending"]);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("fails as before when the reload did not help", async () => {
    await settled((await load())(failing(SAFARI)));
    await expect((await load())(failing(SAFARI))).rejects.toThrow("MIME type");
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("does not reload for any other error", async () => {
    await expect((await load())(failing("undefined is not an object"))).rejects.toThrow("undefined");
    expect(reload).not.toHaveBeenCalled();
  });
});
