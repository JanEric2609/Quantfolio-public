import { useTx } from "../../../lib/pageText";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../../lib/api";
import { Button } from "../../../components/ui/button";

type Mode = "check" | "update" | "update_llm";
interface UpdaterStatus {
  state: string;
  message?: string;
  mode?: string;
  finished_at?: string | null;
  log_tail?: string;
}
interface UpdaterState {
  configured: boolean;
  state: string;
  busy: boolean;
  status: UpdaterStatus | null;
}

const WORDS: Record<string, string> = {
  not_installed: "Host updater not installed",
  idle: "Idle",
  queued: "Queued, the host picks it up within 30 seconds",
  running: "Running",
  ok: "Last run succeeded",
  failed: "Last run failed",
};

/** Admin-only: queue a host-side check or update. The browser only ever sends a mode. */
export function UpdaterPanel() {
  const tx = useTx();
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState<Mode | null>(null);
  const q = useQuery({
    queryKey: ["updater"],
    queryFn: () => api<UpdaterState>("/api/admin/updater"),
    refetchInterval: (query) => (query.state.data?.busy ? 4000 : 60000),
    retry: false,
  });
  const run = useMutation({
    mutationFn: (mode: Mode) => api<UpdaterState>("/api/admin/updater/run", { method: "POST", body: JSON.stringify({ mode }) }),
    onSuccess: (data) => {
      queryClient.setQueryData(["updater"], data);
      toast.success(tx("Request sent to the host"));
    },
    onError: (e: Error) => toast.error(e.message),
  });
  if (q.isError || !q.data) return null;
  const s = q.data;
  const start = (mode: Mode) => {
    if (mode === "check") return run.mutate(mode);
    if (confirming === mode) {
      setConfirming(null);
      return run.mutate(mode);
    }
    setConfirming(mode);
  };
  const disabled = !s.configured || s.busy || run.isPending;
  return (
    <div className="space-y-3 rounded-lg border border-border bg-surface p-4">
      <p className="text-sm">
        <span className="font-medium">{WORDS[s.state] ? tx(WORDS[s.state]) : s.state}</span>
        {s.status?.message ? <span className="text-text-secondary"> · {s.status.message}</span> : null}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="outline" size="sm" disabled={disabled} onClick={() => start("check")}>
          {tx("Check only")}
        </Button>
        <Button size="sm" disabled={disabled} onClick={() => start("update")}>
          {confirming === "update" ? tx("Press again to update now") : tx("Update app")}
        </Button>
        <Button variant="outline" size="sm" disabled={disabled} onClick={() => start("update_llm")}>
          {confirming === "update_llm" ? tx("Press again to update with LLM") : tx("Update with LLM")}
        </Button>
      </div>
      {!s.configured ? (
        <p className="text-sm text-text-secondary">{tx("Install the host timer once: docs/runbooks/in-app-updater.md.")}</p>
      ) : (
        <p className="text-sm text-text-secondary">{tx("A preflight runs first; if it fails nothing changes. The database is backed up before an update.")}</p>
      )}
      {s.status?.log_tail ? (
        <details>
          <summary className="cursor-pointer text-sm text-text-secondary">{tx("Log")}</summary>
          <pre className="mt-2 max-h-64 overflow-auto rounded bg-surface-2 p-2 text-xs">{s.status.log_tail}</pre>
        </details>
      ) : null}
    </div>
  );
}
