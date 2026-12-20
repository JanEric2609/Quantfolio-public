import { useTx } from "../../../lib/pageText";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../../lib/api";
import { useBackfillJob } from "../../quantlab/hooks/useBackfillJob";
import { Button } from "../../../components/ui/button";
import { Input } from "../../../components/ui/input";

/** Manual data jobs: refresh macro series, fill price history for one symbol or for every holding. */
export function MaintenancePanel() {
  const tx = useTx();
  const [symbol, setSymbol] = useState("");
  const queryClient = useQueryClient();
  const refreshCoverage = () => {
    queryClient.invalidateQueries({ queryKey: ["data-coverage"] });
    queryClient.invalidateQueries({ queryKey: ["data-symbols"] });
  };
  const onError = (e: Error) => toast.error(e.message);
  const macro = useMutation({
    mutationFn: () => api("/api/data/macro/refresh", { method: "POST" }),
    onSuccess: () => toast.success(tx("Macro series refreshed")),
    onError,
  });
  const one = useMutation({
    mutationFn: (s: string) => api("/api/data/backfill", { method: "POST", body: JSON.stringify({ symbol: s, days: 1825 }) }),
    onSuccess: (_d, s) => {
      refreshCoverage();
      toast.success(`${tx("Price history filled for")} ${s}`);
    },
    onError,
  });
  const all = useBackfillJob((job) => {
    refreshCoverage();
    const failed = job.failed ?? 0;
    const text = `${job.succeeded ?? 0} ${tx("of")} ${job.total ?? "?"} ${tx("holdings filled")}${failed ? `, ${failed} ${tx("failed")}` : ""}`;
    if (failed) toast.warning(text);
    else toast.success(text);
  });
  const sym = symbol.trim().toUpperCase();
  return (
    <div className="space-y-3 rounded-lg border border-border bg-surface p-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="outline" size="sm" disabled={macro.isPending} onClick={() => macro.mutate()}>
          {macro.isPending ? tx("Refreshing…") : tx("Refresh macro series")}
        </Button>
        <Button variant="outline" size="sm" disabled={all.isRunning} onClick={() => all.start()}>
          {all.isRunning ? `${tx("Filling")} (${all.job?.status ?? tx("queued")})…` : tx("Fill price history for all holdings")}
        </Button>
      </div>
      {all.error ? <p role="alert" className="text-sm text-danger">{all.error}</p> : null}
      <form
        className="flex flex-wrap items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (sym) one.mutate(sym);
        }}
      >
        <Input aria-label={tx("Backfill symbol")} placeholder={tx("One symbol, e.g. QQQ")} value={symbol} onChange={(e) => setSymbol(e.target.value)} className="max-w-48" />
        <Button type="submit" variant="outline" size="sm" disabled={!sym || one.isPending}>
          {one.isPending ? tx("Filling…") : tx("Fill 5 years")}
        </Button>
      </form>
    </div>
  );
}
