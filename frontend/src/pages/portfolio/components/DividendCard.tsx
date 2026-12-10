import { useQuery } from "@tanstack/react-query";
import { api } from "../../../lib/api";
import { formatCurrency, formatDate } from "../../../lib/format";
import { Badge } from "../../../components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "../../../components/ui/card";
import { Skeleton } from "../../../components/ui/skeleton";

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
  next: DividendItem | null;
  horizon_days: number;
}

export function useDividendCalendar() {
  return useQuery({ queryKey: ["portfolio", "dividends"], queryFn: () => api<DividendCalendar>("/api/portfolio/dividends"), staleTime: 3600_000 });
}

/** Dividends your holdings are likely to pay in the next months, and what came in over the last twelve. */
export function DividendCard() {
  const q = useDividendCalendar();
  const d = q.data;
  return (
    <Card data-testid="dividend-calendar">
      <CardHeader className="pb-3">
        <CardTitle className="text-sm font-medium text-text-secondary">Dividends</CardTitle>
      </CardHeader>
      <CardContent className="space-y-2">
        {q.isLoading ? (
          <Skeleton className="h-16 w-full rounded-md" />
        ) : q.isError || !d ? (
          <p role="alert" className="text-xs text-text-muted">The dividend calendar could not be loaded. Reload to try again.</p>
        ) : (
          <>
            <p className="text-sm text-text-primary">
              Received in the last 12 months: <span className="font-mono tabular-nums">{formatCurrency(d.received_12m_eur, "EUR")}</span>
            </p>
            {d.upcoming.length === 0 ? (
              <p className="text-xs text-text-muted">
                Nothing expected in the next {d.horizon_days} days. Accumulating funds pay no dividend out.
              </p>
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
                <p className="text-xs text-text-muted">
                  About {formatCurrency(d.upcoming_total_eur, "EUR")} in the next {d.horizon_days} days. Expected means last year&apos;s
                  payout carried forward at today&apos;s quantity; a company can cut or move it. Gross, before tax.
                </p>
              </>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
