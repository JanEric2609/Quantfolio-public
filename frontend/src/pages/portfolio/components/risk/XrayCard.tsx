import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../../lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "../../../../components/ui/card";
import { Skeleton } from "../../../../components/ui/skeleton";
import { formatPercent } from "../../../../lib/format";
import { useTx } from "../../../../lib/pageText";

interface XrayRow { name: string; weight: number }
interface XrayView { rows: XrayRow[]; covered: number }
export interface BookXray {
  available: boolean;
  securities_value: number;
  currency_view: XrayView | null;
  country_view: XrayView | null;
  sector_view: XrayView | null;
}

function View({ title, view }: { title: string; view: XrayView | null }) {
  const tx = useTx();
  if (!view) return null;
  return (
    <section aria-label={title} className="min-w-0 space-y-1.5">
      <h3 className="text-xs font-semibold uppercase tracking-wider text-text-secondary">{title}</h3>
      <ul className="space-y-1">
        {view.rows.map((r) => (
          <li key={r.name} className="space-y-0.5">
            <div className="flex items-baseline justify-between gap-2 text-sm">
              <span className={`min-w-0 truncate ${r.name === "Not classified" ? "text-text-muted" : "text-text-primary"}`}>{tx(r.name)}</span>
              <span className="shrink-0 font-mono tabular-nums text-text-secondary">{formatPercent(r.weight)}</span>
            </div>
            <div className="h-1.5 overflow-hidden rounded-full bg-surface-2" aria-hidden="true">
              <div className={`h-full rounded-full ${r.name === "Not classified" ? "bg-border" : "bg-accent"}`} style={{ width: `${Math.min(100, r.weight * 100)}%` }} />
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** What the securities are exposed to once funds are opened up: currency, country, sector. */
export function XrayCard() {
  const tx = useTx();
  const q = useQuery({ queryKey: ["portfolio", "xray"], queryFn: () => api<BookXray>("/api/portfolio/xray"), staleTime: 3600_000 });
  return (
    <Card data-testid="book-xray">
      <CardHeader className="pb-3">
        <CardTitle className="text-sm font-medium text-text-secondary">{tx("X-ray: what your funds hold")}</CardTitle>
      </CardHeader>
      <CardContent>
        {q.isLoading ? (
          <Skeleton className="h-40 w-full rounded-md" />
        ) : q.isError ? (
          <p role="alert" className="text-xs text-text-muted">{tx("The X-ray could not be loaded. Reload to try again.")}</p>
        ) : !q.data?.available ? (
          <p className="text-xs text-text-muted">{tx("Needs synced securities.")}</p>
        ) : (
          <div className="space-y-3">
            <div className="grid gap-6 md:grid-cols-3">
              <View title={tx("Currency")} view={q.data.currency_view} />
              <View title={tx("Country")} view={q.data.country_view} />
              <View title={tx("Sector")} view={q.data.sector_view} />
            </div>
            <p className="text-xs text-text-muted">
              {tx("Shares of your securities, cash left out. Funds are read through the index they track; \"Not classified\" is the part we hold no data for, not a guess.")}{" "}
              {tx("Too concentrated? New money goes to the most underweight sleeve first, so no sale is needed:")}{" "}
              <Link to="/plan" className="text-accent hover:underline">{tx("This month")}</Link>,{" "}
              <Link to="/portfolio/drift" className="text-accent hover:underline">{tx("Targets and drift")}</Link>.
            </p>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
