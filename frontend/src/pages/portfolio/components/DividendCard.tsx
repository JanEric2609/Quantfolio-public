import { useQuery } from "@tanstack/react-query";
import { api } from "../../../lib/api";
import { formatCurrency, formatDate } from "../../../lib/format";
import { Badge } from "../../../components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "../../../components/ui/card";
import { Skeleton } from "../../../components/ui/skeleton";
import { useTx, fill } from "../../../lib/pageText";

export interface DividendItem {
  ticker: string;
  name: string;
  ex_date: string;
  status: "announced" | "expected";
  per_share: number;
  quantity: number;
  amount_eur: number | null;
}
export interface DividendCalendar {
  received_12m_eur: number;
  upcoming: DividendItem[];
  upcoming_total_eur: number;
  next_12m_total_eur?: number;
  next: DividendItem | null;
  horizon_days: number;
  monthly?: { month: string; announced_eur: number; expected_eur: number }[];
  unreadable?: string[];
}

/** Twelve months of expected and announced payouts as plain bars (no chart library needed for one series). */
function MonthlyBars({ monthly }: { monthly: NonNullable<DividendCalendar["monthly"]> }) {
  const tx = useTx();
  const top = Math.max(1, ...monthly.map((m) => m.announced_eur + m.expected_eur));
  return (
    <div className="flex h-16 items-end gap-1" role="img" aria-label={tx("Dividends by month, next twelve months")} data-testid="dividend-months">
      {monthly.map((m) => (
        <div key={m.month} className="flex min-w-0 flex-1 flex-col justify-end" title={`${m.month}: ${formatCurrency(m.announced_eur + m.expected_eur, "EUR")}`}>
          <div className="rounded-t-sm bg-border" style={{ height: `${(m.expected_eur / top) * 100}%` }} />
          <div className="bg-accent" style={{ height: `${(m.announced_eur / top) * 100}%` }} />
          <span className="mt-0.5 truncate text-center text-[10px] text-text-muted">{m.month.slice(5)}</span>
        </div>
      ))}
    </div>
  );
}

export function useDividendCalendar() {
  return useQuery({ queryKey: ["portfolio", "dividends"], queryFn: () => api<DividendCalendar>("/api/portfolio/dividends"), staleTime: 3600_000 });
}

/** Dividends your holdings are likely to pay in the next months, and what came in over the last twelve. */
export function DividendCard() {
  const tx = useTx();
  const q = useDividendCalendar();
  const d = q.data;
  return (
    <Card data-testid="dividend-calendar">
      <CardHeader className="pb-3">
        <CardTitle className="text-sm font-medium text-text-secondary">{tx("Dividends")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-2">
        {q.isLoading ? (
          <Skeleton className="h-16 w-full rounded-md" />
        ) : q.isError || !d ? (
          <p role="alert" className="text-xs text-text-muted">{tx("The dividend calendar could not be loaded. Reload to try again.")}</p>
        ) : (
          <>
            <p className="text-sm text-text-primary">
              {tx("Received in the last 12 months:")}{" "}<span className="font-mono tabular-nums">{formatCurrency(d.received_12m_eur, "EUR")}</span>
            </p>
            {d.next_12m_total_eur != null && d.next_12m_total_eur > 0 && (
              <p className="text-sm text-text-primary">
                {tx("Expected in the next 12 months:")}{" "}<span className="font-mono tabular-nums">≈ {formatCurrency(d.next_12m_total_eur, "EUR")}</span>
              </p>
            )}
            {d.unreadable && d.unreadable.length > 0 && (
              <p role="status" className="text-xs text-text-muted">{fill(tx("Could not read dividends for {n}; they are missing below, not zero."), { n: d.unreadable.join(", ") })}</p>
            )}
            {d.monthly && d.monthly.length > 0 && <MonthlyBars monthly={d.monthly} />}
            {d.upcoming.length === 0 ? (
              <p className="text-xs text-text-muted">{fill(tx("Nothing expected in the next {horizon_days} days. Accumulating funds pay no dividend out."), { horizon_days: d.horizon_days })}</p>
            ) : (
              <>
                <ul className="divide-y divide-border">
                  {d.upcoming.map((i) => (
                    <li key={`${i.ticker}-${i.ex_date}`} className="flex items-baseline justify-between gap-3 py-1.5 text-sm">
                      <span className="min-w-0 truncate text-text-primary">
                        {i.ticker} <span className="text-text-muted">ex {formatDate(i.ex_date)}</span>
                      </span>
                      <span className="flex shrink-0 items-center gap-2 font-mono tabular-nums">
                        {i.amount_eur === null ? "-" : `≈ ${formatCurrency(i.amount_eur, "EUR")}`}
                        <Badge variant={i.status === "announced" ? "success" : "outline"}>{i.status}</Badge>
                      </span>
                    </li>
                  ))}
                </ul>
                <p className="text-xs text-text-muted">{fill(tx("About {upcoming_total_eur} in the next {horizon_days} days. Expected means last year's payout carried forward at today's quantity; a company can cut or move it. Gross, before tax."), { upcoming_total_eur: formatCurrency(d.upcoming_total_eur, "EUR"), horizon_days: d.horizon_days })}</p>
              </>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
