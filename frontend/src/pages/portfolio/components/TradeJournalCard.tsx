import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../lib/api";
import { formatDate } from "../../../lib/format";
import { Button } from "../../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../../components/ui/card";
import { Input } from "../../../components/ui/input";
import { Skeleton } from "../../../components/ui/skeleton";
import { useTx, fill } from "../../../lib/pageText";

export interface JournalEntry {
  activity_id: string;
  date: string;
  side: "buy" | "sell";
  name: string;
  why: string | null;
  horizon_months: number | null;
  return_pct: number | null;
  benchmark_pct: number | null;
  excess_pct: number | null;
  running: boolean | null;
}
export interface TradeJournal {
  benchmark: string;
  pending: number;
  horizons: number[];
  entries: JournalEntry[];
}

export function useTradeJournal() {
  return useQuery({ queryKey: ["portfolio", "journal"], queryFn: () => api<TradeJournal>("/api/portfolio/journal"), staleTime: 300_000 });
}

const pct = (v: number) => `${v >= 0 ? "+" : "-"}${Math.abs(v).toFixed(1).replace(".", ",")} %`;

function NoteForm({ entry, horizons }: { entry: JournalEntry; horizons: number[] }) {
  const tx = useTx();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [why, setWhy] = useState(entry.why ?? "");
  const [horizon, setHorizon] = useState(entry.horizon_months ?? 12);
  const save = useMutation({
    mutationFn: () => api(`/api/portfolio/journal/${entry.activity_id}`, { method: "PUT", body: JSON.stringify({ why, horizon_months: horizon }) }),
    onSuccess: () => { setOpen(false); void qc.invalidateQueries({ queryKey: ["portfolio", "journal"] }); },
  });
  if (!open) {
    return (
      <Button variant="outline" size="sm" onClick={() => setOpen(true)}>{entry.why ? tx("Edit why") : tx("Why?")}</Button>
    );
  }
  return (
    <form
      className="flex flex-wrap items-center gap-2"
      onSubmit={(e) => { e.preventDefault(); if (why.trim()) save.mutate(); }}
    >
      <Input value={why} onChange={(e) => setWhy(e.target.value)} maxLength={300} placeholder={tx("One line: why this trade?")} aria-label={tx("Why this trade")} className="min-w-[14rem] flex-1" />
      <select
        value={horizon}
        onChange={(e) => setHorizon(Number(e.target.value))}
        aria-label={tx("How long you mean to hold")}
        className="h-9 rounded-md border border-border bg-surface px-2 text-sm"
      >
        {horizons.map((h) => <option key={h} value={h}>{h < 12 ? fill(tx("{h} months"), { h }) : fill(tx("{n} year{n2}"), { n: h / 12, n2: h === 12 ? "" : "s" })}</option>)}
      </select>
      <Button type="submit" size="sm" disabled={save.isPending || !why.trim()}>{tx("Save")}</Button>
      {save.isError && <span role="alert" className="text-xs text-danger">{tx("Could not save.")}</span>}
    </form>
  );
}

/** One line of why per real trade, and how each has done against MSCI World since. */
export function TradeJournalCard() {
  const tx = useTx();
  const q = useTradeJournal();
  const d = q.data;
  return (
    <Card data-testid="trade-journal">
      <CardHeader className="pb-3">
        <CardTitle className="text-sm font-medium text-text-secondary">{tx("Trade journal")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {q.isLoading ? (
          <Skeleton className="h-16 w-full rounded-md" />
        ) : q.isError || !d ? (
          <p role="alert" className="text-xs text-text-muted">{tx("The journal could not be loaded. Reload to try again.")}</p>
        ) : d.entries.length === 0 ? (
          <p className="text-xs text-text-muted">{tx("No synced buys or sells yet. Once a broker sync brings one in, write one line of why here.")}</p>
        ) : (
          <>
            <ul className="divide-y divide-border">
              {d.entries.map((e) => (
                <li key={e.activity_id} className="space-y-1.5 py-2 text-sm">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className="min-w-0 truncate text-text-primary">
                      <span className={e.side === "buy" ? "text-success" : "text-danger"}>{e.side === "buy" ? tx("Bought") : tx("Sold")}</span>{" "}
                      {e.name} <span className="text-text-muted">{formatDate(e.date)}</span>
                    </span>
                    {e.excess_pct !== null && e.return_pct !== null && e.benchmark_pct !== null && (
                      <span className="font-mono text-xs tabular-nums text-text-secondary">
                        {pct(e.return_pct)} vs {d.benchmark} {pct(e.benchmark_pct)}
                        <span className={`ml-2 ${e.excess_pct >= 0 ? "text-success" : "text-danger"}`}>
                          {e.side === "sell" ? "call" : "edge"} {pct(e.excess_pct)}
                        </span>
                        {e.running ? <span className="ml-2 text-text-muted">{tx("still running")}</span> : null}
                      </span>
                    )}
                  </div>
                  {e.why && <p className="text-text-secondary">{e.why}{e.horizon_months ? ` (${e.horizon_months < 12 ? fill(tx("{n} months"), { n: e.horizon_months }) : fill(tx("{n} y"), { n: e.horizon_months / 12 })})` : ""}</p>}
                  <NoteForm entry={e} horizons={d.horizons} />
                </li>
              ))}
            </ul>
            <p className="text-xs text-text-muted">
              {tx("Scored from the trade date against MSCI World in EUR. For a sale, a positive number means the line you sold lagged. A few trades say little; read it as a way to see your own habits, not as a verdict.")}
            </p>
          </>
        )}
      </CardContent>
    </Card>
  );
}
