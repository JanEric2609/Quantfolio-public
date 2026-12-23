import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../../../lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "../../../../components/ui/card";
import { Skeleton } from "../../../../components/ui/skeleton";
import { formatCurrency, formatPercent } from "../../../../lib/format";
import { useTx, fill } from "../../../../lib/pageText";

interface Summary { p5: number; p50: number; p95: number; p_below_paid_in: number; goal_probability: number | null }

export interface BookOutlook {
  available: boolean;
  reason?: string;
  goal_eur?: number | null;
  crash?: number;
  crash_measured?: boolean;
  monthly_contribution_eur?: number;
  real_return?: number;
  volatility?: number;
  horizons?: {
    years: number; paid_in: number; base: Summary;
    falls: { fall: number; probability: number }[];
    stresses: (Summary & { id: string })[];
  }[];
}

const STRESS_LABELS: Record<string, string> = {
  crash_now: "A fall like 2008 right away",
  crash_late: "The same fall in the last year",
  flat_years: "Three flat years first",
  lower_returns: "Returns 2 points lower every year",
};

const eur = (v: number) => formatCurrency(v, "EUR", { digits: 0 });
const pct = (v: number) => formatPercent(v, { digits: 0 });

function Tile({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="rounded-md bg-surface-2 p-3">
      <p className="text-[11px] text-text-muted">{label}</p>
      <p className={`mt-1 font-mono text-lg tabular-nums ${tone ?? "text-text-primary"}`}>{value}</p>
    </div>
  );
}

/** The book at the horizon the money is for: range, chances, and the plan under stress (in today's euros). */
export function OutlookCard() {
  const tx = useTx();
  const [years, setYears] = useState(10);
  const q = useQuery({ queryKey: ["portfolio", "outlook"], queryFn: () => api<BookOutlook>("/api/portfolio/outlook"), staleTime: 3600_000 });
  const d = q.data?.available ? q.data : null;
  const h = d?.horizons?.find((x) => x.years === years) ?? d?.horizons?.[0];

  return (
    <Card data-testid="outlook">
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 space-y-0 pb-3">
        <CardTitle className="text-sm font-medium text-text-secondary">{tx("Looking ahead, in today's euros")}</CardTitle>
        {d ? (
          <div className="flex gap-1" role="group" aria-label={tx("Years ahead")}>
            {d.horizons?.map((x) => (
              <button key={x.years} type="button" aria-pressed={x.years === h?.years} onClick={() => setYears(x.years)}
                className={`min-h-6 min-w-8 rounded-md px-2 py-0.5 text-xs ${x.years === h?.years ? "bg-surface-2 font-medium text-text-primary" : "text-text-muted"}`}>
                {fill(tx("{n} y"), { n: x.years })}
              </button>
            ))}
          </div>
        ) : null}
      </CardHeader>
      <CardContent className="space-y-3">
        {q.isLoading ? (
          <Skeleton className="h-32 w-full rounded-md" />
        ) : q.isError ? (
          <p role="alert" className="text-xs text-text-muted">{tx("The outlook could not be loaded. Reload to try again.")}</p>
        ) : !d || !h ? (
          <p className="text-xs text-text-muted">{q.data?.reason ? tx(q.data.reason) : tx("Needs synced securities.")}</p>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-5">
              <Tile label={tx("Middle outcome")} value={eur(h.base.p50)} />
              <Tile label={tx("Bad case (1 in 20)")} value={eur(h.base.p5)} tone="text-danger" />
              <Tile label={fill(tx("Chance of ending below today's value plus what you add ({amount})"), { amount: eur(h.paid_in) })} value={pct(h.base.p_below_paid_in)} />
              {h.falls.slice(0, 1).map((f) => (
                <Tile key={f.fall} label={fill(tx("Chance of a {pct} fall along the way"), { pct: pct(f.fall) })} value={pct(f.probability)} />
              ))}
              {h.base.goal_probability != null ? (
                <Tile label={fill(tx("Chance of reaching {amount}"), { amount: eur(d.goal_eur ?? 0) })} value={pct(h.base.goal_probability)} />
              ) : (
                h.falls.slice(1, 2).map((f) => (
                  <Tile key={f.fall} label={fill(tx("Chance of a {pct} fall along the way"), { pct: pct(f.fall) })} value={pct(f.probability)} />
                ))
              )}
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-sm" data-testid="plan-stress">
                <caption className="pb-1 text-left text-xs font-medium text-text-secondary">{tx("Your plan under stress")}</caption>
                <thead>
                  <tr className="text-[11px] text-text-muted">
                    <th scope="col" className="py-1 text-left font-normal">{tx("Case")}</th>
                    <th scope="col" className="py-1 pl-3 text-right font-normal">{tx("Middle outcome")}</th>
                    <th scope="col" className="py-1 pl-3 text-right font-normal">{tx("Bad case (1 in 20)")}</th>
                    {h.base.goal_probability != null ? <th scope="col" className="py-1 pl-3 text-right font-normal">{tx("Goal")}</th> : null}
                  </tr>
                </thead>
                <tbody className="divide-y divide-border font-mono tabular-nums">
                  {[{ id: "base", ...h.base }, ...h.stresses].map((s) => (
                    <tr key={s.id}>
                      <th scope="row" className="py-1.5 text-left font-sans font-normal text-text-primary">
                        {s.id === "base" ? tx("No stress") : tx(STRESS_LABELS[s.id] ?? s.id)}
                      </th>
                      <td className="py-1.5 pl-3 text-right">{eur(s.p50)}</td>
                      <td className="py-1.5 pl-3 text-right">{eur(s.p5)}</td>
                      {h.base.goal_probability != null ? <td className="py-1.5 pl-3 text-right">{pct(s.goal_probability ?? 0)}</td> : null}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="text-[11px] text-text-muted">
              {fill(tx("Simulated from {ret} real return a year, {vol} yearly swing and {monthly} a month going in; the 2008-like fall is {crash}. Falls are read at month ends. An estimate, not a forecast."), {
                ret: formatPercent(d.real_return ?? 0, { digits: 1 }), vol: formatPercent(d.volatility ?? 0, { digits: 0 }),
                monthly: eur(d.monthly_contribution_eur ?? 0), crash: pct(d.crash ?? 0),
              })}{" "}
              <Link to="/quantlab/scenarios" className="text-accent hover:underline">{tx("Change the assumptions")}</Link>
            </p>
          </>
        )}
      </CardContent>
    </Card>
  );
}
