// A page left open across a deploy still names the old build's files, which the
// server no longer has. Its next lazy page load then fails, in words that differ
// per browser. Reloading fetches the current build.

const STALE_BUILD =
  /is not a valid JavaScript MIME type|Failed to fetch dynamically imported module|error loading dynamically imported module|Importing a module script failed|Unable to preload CSS/i;

const KEY = "quantfolio:stale-build-reload";
/** A second failure this soon after a reload is not an old build: show the error instead of looping. */
const WAIT_MS = 60_000;

const decided = new WeakMap<Error, boolean>();

/** True when this error should be answered by reloading the page. The same error gets the same answer. */
export function claimStaleBuildReload(error: unknown): boolean {
  if (!(error instanceof Error) || !STALE_BUILD.test(error.message)) return false;
  let answer = decided.get(error);
  if (answer === undefined) {
    answer = false;
    try {
      const last = Number(window.sessionStorage.getItem(KEY) ?? "0");
      // Offline, a reload would only swap this page for the browser's own error page.
      if (navigator.onLine !== false && Date.now() - last > WAIT_MS) {
        window.sessionStorage.setItem(KEY, String(Date.now()));
        answer = true;
      }
    } catch {
      // Without storage a loop could not be noticed, so do not reload.
    }
    decided.set(error, answer);
  }
  return answer;
}
