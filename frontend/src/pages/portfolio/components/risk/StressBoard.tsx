import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../../../lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "../../../../components/ui/card";
import { Skeleton } from "../../../../components/ui/skeleton";
import { formatCurrency, formatPercent } from "../../../../lib/format";
import { useTx, fill } from "../../../../lib/pageText";
import type { BookStress } from "./HistoricStressCard";

export interface BookWhatIf {
  available: boolean;
  reason?: string;
  rows?: { id: string; factor: string; shock: number; move: number; link: number; days: number; change_eur: number }[];
}

type Kind = "past" | "whatif" | "single" | "currency";

interface Row {
  id: string;
  kind: Kind;
  title: string;
  detail: string;
  move: number | null;
  change: number;
}

const KINDS: { id: Kind | "all"; label: string }[] = [
  { id: "all", label: "All" },
  { id: "past", label: "Past crises" },
  { id: "whatif", label: "What if" },
  { id: "single", label: "One big position" },
  { id: "currency", label: "Currency" },
];

const WHAT_IF_TITLES: Record<string, string> = {
  world: "World shares fall {pct}",
  us: "US shares fall {pct}",
  tech: "US technology falls {pct}",
  emerging: "Emerging markets fall {pct}",
  euro_bonds: "Euro government bonds fall {pct} (rates jump)",
  gold: "Gold falls {pct}",
};

const SHOWN = 8;
const eur = (v: number) => formatCurrency(v, "EUR");

/** Every stress lens in one list, worst first, so the largest loss is the first thing read. */
export function StressBoard() {
  const tx = useTx();
  const [kind, setKind] = useState<Kind | "all">("all");
  const [all, setAll] = useState(false);
  const stress = useQuery({ queryKey: ["portfolio", "stress"], queryFn: () => api<BookStress>("/api/portfolio/stress"), staleTime: 3600_000 });
  const whatIf = useQuery({ queryKey: ["portfolio", "stress-what-if"], queryFn: () => api<BookWhatIf>("/api/portfolio/stress/what-if"), staleTime: 3600_000 });
  const d = stress.data?.available ? stress.data : null;
  const value = d?.value_eur ?? 0;

  const rows: Row[] = [];
  for (const s of d?.scenarios ?? []) {
    let detail = "";
    if (s.source === "measured") {
      detail = fill(tx("Measured on {series}, {peak} to {trough}"), { series: s.series ?? "", peak: s.peak ?? "", trough: s.trough ?? "" });
      if (s.rounded_shock != null && Math.abs(s.rounded_shock - s.shock) >= 0.01) {
        detail += fill(tx("; the old rounded figure was {pct}"), { pct: formatPercent(s.rounded_shock) });
      }
    } else if (s.id !== "mild") {
      detail = tx("Rounded figure: our history does not reach back this far");
    }
    rows.push({ id: s.id, kind: s.id === "mild" ? "whatif" : "past", title: tx(s.label), detail, move: s.shock, change: -s.loss_eur });
  }
  if (whatIf.data?.available) {
    for (const w of whatIf.data.rows ?? []) {
      rows.push({
        id: `whatif-${w.id}`, kind: "whatif",
        title: fill(tx(WHAT_IF_TITLES[w.id] ?? w.id), { pct: formatPercent(Math.abs(w.shock), { digits: 0 }) }),
        detail: fill(
          Math.abs(w.link) < 0.3
            ? tx("Weak link to your book ({link} on a scale of 0 to 1), so read this loosely")
            : tx("How your book moved with it in rough markets (link {link} on a scale of 0 to 1)"),
          { link: Math.abs(w.link).toLocaleString("de-DE", { minimumFractionDigits: 2 }) },
        ),
        move: w.move, change: w.change_eur,
      });
    }
  }
  for (const c of d?.concentration?.available ? d.concentration.shocks ?? [] : []) {
    const title = c.kind && c.name
      ? fill(tx(c.kind === "holding" ? "Largest holding ({name}) falls {pct}" : c.kind === "country" ? "Largest country ({name}) falls {pct}" : "Largest sector ({name}) falls {pct}"),
        { name: c.name, pct: formatPercent(Math.abs(c.shock), { digits: 0 }) })
      : c.label;
    rows.push({
      id: c.id, kind: "single", title, detail: fill(tx("{pct} of the book"), { pct: formatPercent(c.weight, { digits: 0 }) }),
      move: value > 0 ? -c.loss_eur / value : null, change: -c.loss_eur,
    });
  }
  for (const f of d?.fx ?? []) {
    rows.push({ id: f.id, kind: "currency", title: tx(f.label), detail: "", move: value > 0 ? f.change_eur / value : null, change: f.change_eur });
  }
  rows.sort((a, b) => a.change - b.change);

  const filtered = rows.filter((r) => kind === "all" || r.kind === kind);
  const shown = all ? filtered : filtered.slice(0, SHOWN);
  const worst = Math.max(1, ...rows.map((r) => Math.abs(r.change)));
  const present = new Set(rows.map((r) => r.kind));

  return (
    <Card data-testid="stress-board">
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 space-y-0 pb-3">
        <CardTitle className="text-sm font-medium text-text-secondary">{tx("Stress board")}</CardTitle>
        {d ? (
          <div className="flex flex-wrap gap-1" role="group" aria-label={tx("Kind of stress")}>
            {KINDS.filter((k) => k.id === "all" || present.has(k.id)).map((k) => (
              <button key={k.id} type="button" aria-pressed={kind === k.id} onClick={() => setKind(k.id)}
                className={`min-h-6 rounded-md px-2 py-0.5 text-xs ${kind === k.id ? "bg-surface-2 font-medium text-text-primary" : "text-text-muted"}`}>
                {tx(k.label)}
              </button>
            ))}
          </div>
        ) : null}
      </CardHeader>
      <CardContent className="space-y-2">
        {stress.isLoading ? (
          <Skeleton className="h-32 w-full rounded-md" />
        ) : stress.isError ? (
          <p role="alert" className="text-xs text-text-muted">{tx("The scenarios could not be loaded. Reload to try again.")}</p>
        ) : !d ? (
          <p className="text-xs text-text-muted">{stress.data?.reason ? tx(stress.data.reason) : tx("Needs synced securities.")}</p>
        ) : (
          <>
            <ul className="divide-y divide-border">
              {shown.map((r) => (
                <li key={r.id} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 py-2 sm:grid-cols-[minmax(0,1fr)_10rem_4.5rem_7rem]">
                  <span className="min-w-0 text-sm text-text-primary">
                    {r.title}
                    {r.detail ? <span className="block text-[11px] text-text-muted">{r.detail}</span> : null}
                  </span>
                  <span aria-hidden="true" className="hidden h-2 rounded-full bg-surface-2 sm:block">
                    <span className={`block h-2 rounded-full ${r.change < 0 ? "bg-danger" : "bg-success"}`} style={{ width: `${(Math.abs(r.change) / worst) * 100}%` }} />
                  </span>
                  <span className="hidden text-right font-mono text-xs tabular-nums text-text-muted sm:block">{r.move == null ? "" : formatPercent(r.move, { digits: 0 })}</span>
                  <span className={`text-right font-mono text-sm tabular-nums ${r.change < 0 ? "text-danger" : "text-success"}`}>
                    {r.change > 0 ? "+" : ""}{eur(r.change)}
                  </span>
                </li>
              ))}
            </ul>
            {filtered.length > SHOWN ? (
              <button type="button" className="min-h-6 text-xs text-accent hover:underline" onClick={() => setAll(!all)}>
                {all ? tx("Show the worst only") : fill(tx("Show all {n}"), { n: filtered.length })}
              </button>
            ) : null}
            <p className="text-[11px] italic text-text-muted">{tx("Estimates of what would happen, not how likely it is.")}</p>
          </>
        )}
      </CardContent>
    </Card>
  );
}
