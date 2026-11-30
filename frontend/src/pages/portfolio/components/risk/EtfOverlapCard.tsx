import { useQuery } from "@tanstack/react-query";
import { api } from "../../../../lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "../../../../components/ui/card";
import { Skeleton } from "../../../../components/ui/skeleton";
import { formatPercent } from "../../../../lib/format";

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

/** How much of one ETF you already own through another, worst pairs first. */
export function EtfOverlapCard() {
  const q = useQuery({
    queryKey: ["etf", "portfolio-overlap"],
    queryFn: () => api<PortfolioEtfOverlap>("/api/etf/portfolio/overlap"),
    staleTime: 3600_000,
  });
  const pairs = [...(q.data?.details ?? [])].sort((a, b) => b.overlap - a.overlap).slice(0, 5);
  return (
    <Card data-testid="etf-overlap">
      <CardHeader className="pb-3">
        <CardTitle className="text-sm font-medium text-text-secondary">Overlap between your ETFs</CardTitle>
      </CardHeader>
      <CardContent className="space-y-2">
        {q.isLoading ? (
          <Skeleton className="h-24 w-full rounded-md" />
        ) : q.isError ? (
          <p role="alert" className="text-xs text-text-muted">The overlap could not be loaded. Reload to try again.</p>
        ) : pairs.length === 0 ? (
          <p className="text-xs text-text-muted">{q.data?.message ?? "Needs two ETFs with known holdings."}</p>
        ) : (
          <>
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
            <p className="text-xs text-text-muted">A high share means the second ETF mostly buys what you already hold.</p>
          </>
        )}
      </CardContent>
    </Card>
  );
}
