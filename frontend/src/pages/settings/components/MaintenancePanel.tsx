import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../../lib/api";
import { Button } from "../../../components/ui/button";
import { Input } from "../../../components/ui/input";

interface HoldingsBackfill {
  total: number;
  succeeded: number;
  failed: number;
  message: string;
}

/** Manual data jobs: refresh macro series, fill price history for one symbol or for every holding. */
export function MaintenancePanel() {
  const [symbol, setSymbol] = useState("");
  const onError = (e: Error) => toast.error(e.message);
  const macro = useMutation({
    mutationFn: () => api("/api/data/macro/refresh", { method: "POST" }),
    onSuccess: () => toast.success("Macro series refreshed"),
    onError,
  });
  const one = useMutation({
    mutationFn: (s: string) => api("/api/data/backfill", { method: "POST", body: JSON.stringify({ symbol: s, days: 1825 }) }),
    onSuccess: (_d, s) => toast.success(`Price history filled for ${s}`),
    onError,
  });
  const all = useMutation({
    mutationFn: () => api<HoldingsBackfill>("/api/data/backfill/holdings", { method: "POST" }),
    onSuccess: (r) => toast.success(`${r.succeeded} of ${r.total} holdings filled${r.failed ? `, ${r.failed} failed` : ""}`),
    onError,
  });
  const sym = symbol.trim().toUpperCase();
  return (
    <div className="space-y-3 rounded-lg border border-border bg-surface p-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="outline" size="sm" disabled={macro.isPending} onClick={() => macro.mutate()}>
          {macro.isPending ? "Refreshing…" : "Refresh macro series"}
        </Button>
        <Button variant="outline" size="sm" disabled={all.isPending} onClick={() => all.mutate()}>
          {all.isPending ? "Filling…" : "Fill price history for all holdings"}
        </Button>
      </div>
      <form
        className="flex flex-wrap items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (sym) one.mutate(sym);
        }}
      >
        <Input aria-label="Backfill symbol" placeholder="One symbol, e.g. QQQ" value={symbol} onChange={(e) => setSymbol(e.target.value)} className="max-w-48" />
        <Button type="submit" variant="outline" size="sm" disabled={!sym || one.isPending}>
          {one.isPending ? "Filling…" : "Fill 5 years"}
        </Button>
      </form>
    </div>
  );
}
