import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../../lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "../../../../components/ui/card";
import { Skeleton } from "../../../../components/ui/skeleton";
import { formatPercent } from "../../../../lib/format";
import { useTx } from "../../../../lib/pageText";

export interface EtfOverlapPair {
  etf_a: string;
  name_a?: string | null;
  etf_b: string;
  name_b?: string | null;
  /** Sum of the smaller weight of each shared holding, a fraction. */
  overlap: number;
  common_holdings: unknown[];
}

export interface PortfolioEtfOverlap {
  details: EtfOverlapPair[];
  message?: string | null;
}

/** Colour step for an overlap share: none, light, medium, strong. Text stays readable on each. */
function shade(overlap: number): string {
  if (overlap >= 0.6) return "bg-danger/40";
  if (overlap >= 0.3) return "bg-warn/30";
  if (overlap >= 0.1) return "bg-accent/20";
  return "bg-surface-2";
}

/** Every pair of your ETFs as a grid, so the one that duplicates another stands out at a glance. */
function OverlapHeatmap({ pairs }: { pairs: EtfOverlapPair[] }) {
  const tx = useTx();
  const names = [...new Set(pairs.flatMap((p) => [p.etf_a, p.etf_b]))];
  if (names.length < 2) return null;
  const by = new Map<string, number>();
  for (const p of pairs) {
    by.set(`${p.etf_a}|${p.etf_b}`, p.overlap);
    by.set(`${p.etf_b}|${p.etf_a}`, p.overlap);
  }
  return (
    <div className="overflow-x-auto" role="table" aria-label={tx("Overlap between each pair of your ETFs")}>
      <div role="row" className="flex">
        <div role="columnheader" className="w-24 shrink-0" />
        {names.map((n) => (
          <div key={n} role="columnheader" className="w-16 shrink-0 truncate px-1 text-center text-[11px] text-text-secondary" title={n}>{n}</div>
        ))}
      </div>
      {names.map((row) => (
        <div key={row} role="row" className="flex items-center">
          <div role="rowheader" className="w-24 shrink-0 truncate pr-2 text-[11px] text-text-secondary" title={row}>{row}</div>
          {names.map((col) => {
            const v = row === col ? null : by.get(`${row}|${col}`);
            return (
              <div
                key={col}
                role="cell"
                className={`m-0.5 flex h-8 w-15 shrink-0 items-center justify-center rounded text-xs tabular-nums ${v == null ? "bg-transparent text-text-muted" : shade(v)}`}
                style={{ width: 60 }}
              >
                {v == null ? "·" : formatPercent(v, { digits: 0 })}
              </div>
            );
          })}
        </div>
      ))}
    </div>
  );
}

/** How much of one ETF you already own through another, worst pairs first. */
export function EtfOverlapCard() {
  const tx = useTx();
  const q = useQuery({
    queryKey: ["etf", "portfolio-overlap"],
    queryFn: () => api<PortfolioEtfOverlap>("/api/etf/portfolio/overlap"),
    staleTime: 3600_000,
  });
  const pairs = [...(q.data?.details ?? [])].sort((a, b) => b.overlap - a.overlap).slice(0, 5);
  return (
    <Card data-testid="etf-overlap">
      <CardHeader className="pb-3">
        <CardTitle className="text-sm font-medium text-text-secondary">{tx("Overlap between your ETFs")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-2">
        {q.isLoading ? (
          <Skeleton className="h-24 w-full rounded-md" />
        ) : q.isError ? (
          <p role="alert" className="text-xs text-text-muted">{tx("The overlap could not be loaded. Reload to try again.")}</p>
        ) : pairs.length === 0 ? (
          <p className="text-xs text-text-muted">{q.data?.message ?? tx("Needs two ETFs with known holdings.")}</p>
        ) : (
          <>
            <OverlapHeatmap pairs={q.data?.details ?? []} />
            <ul className="divide-y divide-border">
              {pairs.map((p) => (
                <li key={`${p.etf_a}-${p.etf_b}`} className="flex items-baseline justify-between gap-3 py-1.5 text-sm">
                  <span className="min-w-0 truncate text-text-primary">
                    {p.etf_a} <span className="text-text-muted">and</span> {p.etf_b}
                  </span>
                  <span className="shrink-0 font-mono tabular-nums">
                    {formatPercent(p.overlap, { digits: 0 })}
                    <span className="ml-2 text-xs text-text-muted">{p.common_holdings.length} shared</span>
                  </span>
                </li>
              ))}
            </ul>
            {pairs[0] && pairs[0].overlap >= 0.6 ? (
              <p className="text-xs text-text-secondary">
                {pairs[0].etf_b}{" "}{tx("mostly buys what")}{" "}{pairs[0].etf_a}{" "}{tx("already holds (")}{formatPercent(pairs[0].overlap, { digits: 0 })}{tx("). Before adding to both, check the target in")}{" "}<Link to="/portfolio/drift" className="text-accent hover:underline">{tx("Targets and drift")}</Link>{tx("; this month's money is planned in")}{" "}<Link to="/plan" className="text-accent hover:underline">{tx("This month")}</Link>.
              </p>
            ) : (
              <p className="text-xs text-text-muted">{tx("A high share means the second ETF mostly buys what you already hold.")}</p>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
