import { useQuery } from "@tanstack/react-query";
import { api } from "../../../../lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "../../../../components/ui/card";
import { Skeleton } from "../../../../components/ui/skeleton";
import { formatCurrency, formatPercent } from "../../../../lib/format";

export interface BookStress {
  available: boolean;
  reason?: string;
  value_eur?: number;
  usd_share?: number;
  scenarios?: {
    id: string; label: string; shock: number; loss_eur: number; value_after_eur: number;
    source?: "measured" | "rounded"; rounded_shock?: number | null; series?: string | null;
    peak?: string | null; trough?: string | null;
  }[];
  fx?: { id: string; label: string; change_eur: number }[];
  reverse?: { contributions_eur: number; fall_to_money_in: number; already_below: boolean } | null;
  note?: string;
}

const eur = (v: number) => formatCurrency(v, "EUR");

/** Known bad markets in euros, a dollar move, and the fall back to the money put in. */
export function HistoricStressCard() {
  const q = useQuery({ queryKey: ["portfolio", "stress"], queryFn: () => api<BookStress>("/api/portfolio/stress"), staleTime: 3600_000 });
  const d = q.data;
  return (
    <Card data-testid="historic-stress">
      <CardHeader className="pb-3">
        <CardTitle className="text-sm font-medium text-text-secondary">Bad markets in euros</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {q.isLoading ? (
          <Skeleton className="h-32 w-full rounded-md" />
        ) : q.isError ? (
          <p role="alert" className="text-xs text-text-muted">The scenarios could not be loaded. Reload to try again.</p>
        ) : !d?.available ? (
          <p className="text-xs text-text-muted">{d?.reason ?? "Needs synced securities."}</p>
        ) : (
          <>
            <ul className="divide-y divide-border">
              {d.scenarios?.map((s) => (
                <li key={s.id} className="flex items-baseline justify-between gap-3 py-2 text-sm first:pt-0">
                  <span className="min-w-0 text-text-primary">
                    {s.label} <span className="text-text-muted">({formatPercent(s.shock)})</span>
                    {s.source === "measured" ? (
                      <span className="block text-[11px] text-text-muted" data-testid={`measured-${s.id}`}>
                        Measured on {s.series}, {s.peak} to {s.trough}
                        {s.rounded_shock != null && Math.abs(s.rounded_shock - s.shock) >= 0.01
                          ? `; the old rounded figure was ${formatPercent(s.rounded_shock)}` : ""}
                      </span>
                    ) : s.id !== "mild" ? (
                      <span className="block text-[11px] text-text-muted">Rounded figure: our history does not reach back this far</span>
                    ) : null}
                  </span>
                  <span className="shrink-0 font-mono tabular-nums text-danger">-{eur(s.loss_eur)}</span>
                </li>
              ))}
              {d.fx?.map((f) => (
                <li key={f.id} className="flex items-baseline justify-between gap-3 py-2 text-sm">
                  <span className="min-w-0 truncate text-text-primary">{f.label}</span>
                  <span className={`shrink-0 font-mono tabular-nums ${f.change_eur < 0 ? "text-danger" : "text-success"}`}>
                    {f.change_eur > 0 ? "+" : ""}{eur(f.change_eur)}
                  </span>
                </li>
              ))}
            </ul>
            {d.reverse ? (
              <p className="text-sm text-text-primary" data-testid="reverse-stress">
                {d.reverse.already_below
                  ? `You have put in ${eur(d.reverse.contributions_eur)} in total (the starting value plus later deposits). The book is worth less than that today.`
                  : `You have put in ${eur(d.reverse.contributions_eur)} in total (the starting value plus later deposits). A fall of ${formatPercent(d.reverse.fall_to_money_in)} would wipe out everything the book has earned.`}
              </p>
            ) : null}
            {d.note ? <p className="text-[11px] italic text-text-muted">{d.note}</p> : null}
          </>
        )}
      </CardContent>
    </Card>
  );
}
