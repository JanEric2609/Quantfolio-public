import { useEffect, useRef, useState } from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { Check, Loader2, TriangleAlert } from "lucide-react";
import { Button } from "../ui/button";
import { cn } from "../../lib/utils";
import { fill, useTx } from "../../lib/pageText";
import {
  follow, loadTracked, PHASES, reloadIntoNewVersion, saveTracked, STEPS, useUpdater, type Outcome, type Tracked,
} from "../../lib/updateRun";

/** Longer than this on one step is unusual (the web build takes a few minutes). */
const SLOW_STEP_MS = 10 * 60_000;
const OFFLINE_MS = 6000;

function clock(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** Admin only: a running update covers the app and shows the step the host is really in. */
export function UpdateOverlay() {
  const tx = useTx();
  const q = useUpdater();
  const [tracked, setTracked] = useState<Tracked | null>(loadTracked);
  const [outcome, setOutcome] = useState<Outcome>("running");
  const [hidden, setHidden] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const stepSince = useRef({ step: "" as string | null, at: Date.now() });
  const reloading = useRef(false);

  useEffect(() => {
    if (!q.data) return;
    const next = follow(q.data, loadTracked(), Date.now());
    saveTracked(next.tracked);
    setTracked((old) => {
      if (next.tracked && old?.key !== next.tracked.key) setHidden(false);
      return next.tracked;
    });
    setOutcome(next.outcome);
  }, [q.data, q.dataUpdatedAt]);

  const active = tracked !== null;
  useEffect(() => {
    if (!active) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [active]);

  useEffect(() => {
    if (!active || outcome !== "ok" || reloading.current) return;
    reloading.current = true;
    const id = setTimeout(() => {
      saveTracked(null);
      void reloadIntoNewVersion();
    }, 2500);
    return () => clearTimeout(id);
  }, [active, outcome]);

  if (!tracked) return null;

  if (stepSince.current.step !== tracked.step) stepSince.current = { step: tracked.step, at: now };

  const step = tracked.step ? STEPS[tracked.step] : null;
  const percent = outcome === "ok" ? 100 : (step?.at ?? null);
  const offline = outcome === "running" && q.isError && now - q.dataUpdatedAt > OFFLINE_MS;
  const slow = outcome === "running" && now - stepSince.current.at > SLOW_STEP_MS;
  const phases = PHASES.filter((p) => p.key !== "llm" || tracked.withLlm);
  const current = phases.findIndex((p) => p.key === step?.phase);

  const title =
    outcome === "ok" ? tx("Update finished") : outcome === "failed" ? tx("Update failed") : tx("Updating Quantfolio");
  const line =
    outcome === "ok"
      ? tx("Loading the new version…")
      : outcome === "failed"
        ? tx("The log says where it stopped.")
        : offline
          ? tx("The server is restarting. Reconnecting…")
          : step
            ? tx(step.text)
            : tx("Installing the update");

  const close = () => {
    saveTracked(null);
    setTracked(null);
  };

  const bar = (
    <div
      role="progressbar"
      aria-label={title}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={percent ?? undefined}
      className="relative h-2 w-full overflow-hidden rounded-full bg-surface-3"
    >
      <div
        className={cn(
          "h-full rounded-full transition-[width] duration-700 ease-out motion-reduce:transition-none",
          outcome === "failed" ? "bg-danger" : outcome === "ok" ? "bg-success" : "bg-accent",
          percent === null && "w-1/3 animate-update-slide motion-reduce:animate-none",
          outcome === "running" && percent !== null && "animate-pulse motion-reduce:animate-none",
        )}
        style={percent === null ? undefined : { width: `${Math.max(percent, 2)}%` }}
      />
    </div>
  );

  if (hidden && outcome === "running") {
    return (
      <button
        type="button"
        onClick={() => setHidden(false)}
        className="fixed bottom-[calc(5rem+env(safe-area-inset-bottom))] right-3 z-[70] w-64 space-y-2 rounded-lg border border-border-strong bg-surface-2 p-3 text-left shadow-lg lg:bottom-4 lg:right-4"
      >
        <span className="flex justify-between gap-3 text-sm">
          <span className="truncate">{line}</span>
          {percent === null ? null : <span className="tabular-nums text-text-secondary">{percent}%</span>}
        </span>
        {bar}
      </button>
    );
  }

  return (
    <DialogPrimitive.Root
      open
      // Escape hides a running update and closes a failed one. A finished one is about to reload: keep it.
      onOpenChange={(open) => !open && (outcome === "running" ? setHidden(true) : outcome === "failed" && close())}
    >
      <DialogPrimitive.Portal>
        <DialogPrimitive.Content
          onInteractOutside={(e) => e.preventDefault()}
          // Focus the screen itself, so no button wears a focus ring before anyone tabs.
          onOpenAutoFocus={(e) => {
            e.preventDefault();
            (e.currentTarget as HTMLElement).focus();
          }}
          className="fixed inset-0 z-[70] flex overflow-y-auto bg-bg px-6 outline-none py-[calc(2rem+env(safe-area-inset-top))] text-text-primary"
        >
          <div className="m-auto w-full max-w-xl space-y-8">
            <div className="space-y-2">
              <DialogPrimitive.Title className="font-display text-2xl font-semibold">{title}</DialogPrimitive.Title>
              <DialogPrimitive.Description aria-live="polite" className="text-text-secondary">
                {line}
              </DialogPrimitive.Description>
            </div>

            <div className="space-y-3">
              {percent !== null && outcome !== "failed" ? (
                <p className="font-display text-7xl font-semibold tabular-nums leading-none">
                  {percent}
                  <span className="text-3xl text-text-muted">%</span>
                </p>
              ) : null}
              {outcome === "failed" ? <TriangleAlert aria-hidden className="h-12 w-12 text-danger" /> : null}
              {bar}
              {outcome === "running" ? (
                <p className="flex justify-between text-sm tabular-nums text-text-muted">
                  <span>{fill(tx("Running for {time}"), { time: clock(now - tracked.startedAt) })}</span>
                  {slow ? <span className="text-warn">{tx("Taking longer than usual")}</span> : null}
                </p>
              ) : null}
            </div>

            {current >= 0 && outcome !== "failed" ? (
              <ol className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3">
                {phases.map((phase, i) => {
                  const done = outcome === "ok" || i < current;
                  const here = !done && i === current;
                  return (
                    <li
                      key={phase.key}
                      aria-current={here ? "step" : undefined}
                      className={cn("flex items-center gap-2 text-sm", here ? "font-medium" : done ? "text-text-secondary" : "text-text-muted")}
                    >
                      {done ? (
                        <Check aria-hidden className="h-4 w-4 text-success" />
                      ) : here ? (
                        <Loader2 aria-hidden className="h-4 w-4 animate-spin text-accent motion-reduce:animate-none" />
                      ) : (
                        <span aria-hidden className="mx-1 h-2 w-2 rounded-full bg-border-strong" />
                      )}
                      {tx(phase.label)}
                    </li>
                  );
                })}
              </ol>
            ) : null}

            {outcome === "failed" && q.data?.status?.log_tail ? (
              <pre className="max-h-64 overflow-auto rounded-md bg-surface-2 p-3 text-xs">{q.data.status.log_tail}</pre>
            ) : null}

            {outcome === "running" ? (
              <Button variant="ghost" onClick={() => setHidden(true)}>
                {tx("Continue in background")}
              </Button>
            ) : outcome === "failed" ? (
              <Button onClick={close}>{tx("Close")}</Button>
            ) : null}
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
