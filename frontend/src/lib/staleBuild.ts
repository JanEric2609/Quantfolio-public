// A page left open across a deploy still names the old build's files, which the
// server no longer has. Its next lazy page load then fails, in words that differ
// per browser (Safari complains about the MIME type of the HTML it gets instead).
// Reloading fetches the current build.

const STALE_BUILD =
  /is not a valid JavaScript MIME type|dynamically imported module|Importing a module script failed|Unable to preload CSS/i;

const KEY = "quantfolio:stale-build-reload";
/** A second failure this soon after a reload is not an old build: show the error instead of looping. */
const WAIT_MS = 60_000;

// A page and its layout load side by side and can both fail: the first one decides for all.
let reloading = false;

function claimReload(error: unknown): boolean {
  if (!(error instanceof Error) || !STALE_BUILD.test(error.message)) return false;
  if (reloading) return true;
  try {
    const last = Number(window.sessionStorage.getItem(KEY) ?? "0");
    // Offline, a reload would only swap this page for the browser's own error page.
    if (navigator.onLine === false || Date.now() - last <= WAIT_MS) return false;
    window.sessionStorage.setItem(KEY, String(Date.now()));
  } catch {
    return false; // Without storage a loop could not be noticed.
  }
  reloading = true;
  window.location.reload();
  return true;
}

/** Runs a lazy import; reloads the page instead of failing when the app was updated meanwhile. */
export async function withStaleBuildReload<T>(loader: () => Promise<T>): Promise<T> {
  try {
    return await loader();
  } catch (error) {
    // Never settles while the reload is on its way, so no error page flashes and nothing is reported.
    if (claimReload(error)) return new Promise<T>(() => {});
    throw error;
  }
}
