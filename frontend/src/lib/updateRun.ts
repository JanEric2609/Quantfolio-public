/**
 * The in-app updater as the screen sees it (ADR 0030): one query, shared by the Updates panel and the
 * full-screen progress overlay, and the pure rules that turn server state into "what to show".
 */
import { useQuery } from "@tanstack/react-query";
import { api } from "./api";

export type Mode = "check" | "update" | "update_llm";

export interface UpdaterState {
  configured: boolean;
  state: string;
  busy: boolean;
  status: {
    id?: string;
    state: string;
    message?: string;
    mode?: string;
    log_tail?: string;
  } | null;
  pending?: { id?: string; mode?: string } | null;
  progress?: { state: "running" | "ok" | "failed"; step?: string; with_llm?: boolean; started_at?: string } | null;
}

/** Fine steps in the order the host runs them; `at` is where each one starts on the bar. */
export const STEPS = {
  queued: { at: 0, phase: "check", text: "Waiting for the server to start" },
  preflight: { at: 2, phase: "check", text: "Checking that everything is ready" },
  backup: { at: 5, phase: "backup", text: "Backing up the database" },
  code: { at: 10, phase: "download", text: "Downloading the new version" },
  deps: { at: 13, phase: "server", text: "Installing server packages" },
  migrate: { at: 30, phase: "server", text: "Updating the database" },
  restart: { at: 34, phase: "server", text: "Restarting the server" },
  health: { at: 40, phase: "server", text: "Checking the server" },
  web_deps: { at: 50, phase: "web", text: "Installing web app packages" },
  web_build: { at: 65, phase: "web", text: "Building the web app" },
  web_publish: { at: 90, phase: "web", text: "Publishing the web app" },
  llm: { at: 93, phase: "llm", text: "Updating the language model" },
  verify: { at: 98, phase: "verify", text: "Final check" },
} as const;

export type StepKey = keyof typeof STEPS;

export const PHASES = [
  { key: "check", label: "Check" },
  { key: "backup", label: "Backup" },
  { key: "download", label: "Download" },
  { key: "server", label: "Server" },
  { key: "web", label: "Web app" },
  { key: "llm", label: "Language model" },
  { key: "verify", label: "Verify" },
] as const;

/** The run this browser is following; kept across the reloads an update causes. */
export interface Tracked {
  key: string;
  withLlm: boolean;
  startedAt: number;
  seenAt: number;
  step: StepKey | null;
}

/** The host takes the request off the queue a moment before it reports "running". */
export const LOST_AFTER_MS = 120_000;

export type Outcome = "running" | "ok" | "failed";

function stepOf(s: UpdaterState): StepKey | null {
  const step = s.progress?.step;
  if (step && step in STEPS) return step as StepKey;
  if (s.state === "queued") return "queued";
  if (s.status?.state === "running" && s.status.message === "Preflight check") return "preflight";
  // The host has an older `quantfolio-update` that reports no steps.
  return null;
}

export function follow(s: UpdaterState, tracked: Tracked | null, now: number): { tracked: Tracked | null; outcome: Outcome } {
  if (s.busy) {
    const queued = s.state === "queued";
    const mode = queued ? s.pending?.mode : s.status?.state === "running" ? s.status.mode : undefined;
    if (mode === "check") return { tracked: null, outcome: "running" };
    const key =
      (queued ? s.pending?.id : s.status?.state === "running" ? s.status.id : s.progress?.started_at) ?? tracked?.key ?? "run";
    const same = tracked && (tracked.key === key || tracked.key === "run");
    const step = stepOf(s) ?? (same ? tracked.step : null);
    return {
      tracked: {
        key,
        withLlm: mode === "update_llm" || s.progress?.with_llm === true,
        startedAt: same ? tracked.startedAt : now,
        seenAt: now,
        step,
      },
      outcome: "running",
    };
  }
  if (!tracked) return { tracked: null, outcome: "running" };
  if (s.status?.id === tracked.key && (s.status.state === "ok" || s.status.state === "failed")) {
    return { tracked, outcome: s.status.state };
  }
  if (s.progress && s.progress.started_at === tracked.key && s.progress.state !== "running") {
    return { tracked, outcome: s.progress.state };
  }
  return { tracked, outcome: now - tracked.seenAt > LOST_AFTER_MS ? "failed" : "running" };
}

const STORE = "quantfolio.update-run";

export function loadTracked(): Tracked | null {
  try {
    return JSON.parse(sessionStorage.getItem(STORE) ?? "null") as Tracked | null;
  } catch {
    return null;
  }
}

export function saveTracked(tracked: Tracked | null): void {
  try {
    if (tracked) sessionStorage.setItem(STORE, JSON.stringify(tracked));
    else sessionStorage.removeItem(STORE);
  } catch {
    // Private mode: the overlay still works, it only forgets across a reload.
  }
}

export const UPDATER_KEY = ["updater"];

/** Polls fast while a run is on. Errors keep the last answer: the API restarts in the middle of an update. */
export function useUpdater() {
  return useQuery({
    queryKey: UPDATER_KEY,
    queryFn: () => api<UpdaterState>("/api/admin/updater"),
    refetchInterval: (query) => (query.state.data?.busy || loadTracked() ? 2000 : 60_000),
    retry: false,
  });
}

/** Switch to the freshly built app in one go: let the new service worker take over, then reload. */
export async function reloadIntoNewVersion(reload: () => void = () => window.location.reload()): Promise<void> {
  try {
    const registration = await navigator.serviceWorker?.getRegistration();
    if (registration) {
      await registration.update();
      const worker = registration.installing ?? registration.waiting;
      if (worker) {
        await new Promise<void>((done) => {
          const give_up = setTimeout(done, 20_000);
          const activate = () => {
            if (worker.state === "installed") worker.postMessage({ type: "SKIP_WAITING" });
            if (worker.state === "activated") {
              clearTimeout(give_up);
              done();
            }
          };
          worker.addEventListener("statechange", activate);
          activate();
        });
      }
    }
  } catch {
    // No service worker, or the check failed: a plain reload still works.
  }
  reload();
}
