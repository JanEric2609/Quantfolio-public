import { useQuery } from "@tanstack/react-query";
import { Badge } from "../ui/badge";
import { Card } from "../ui/card";
import { getRecentSignals, type UnifiedSignal } from "../../lib/api";

const DIRECTION_BADGE: Record<UnifiedSignal["direction"], "success" | "danger" | "secondary"> = {
  long: "success", short: "danger", flat: "secondary",
};

const dayLabel = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });

/** What every paper strategy last said about an instrument, from the one signal table. */
export function SignalsCard({ ticker, limit = 8, title = "Latest signals" }: { ticker?: string; limit?: number; title?: string }) {
  const q = useQuery({ queryKey: ["signals-recent", ticker ?? "all", limit], queryFn: () => getRecentSignals({ ticker, limit }), retry: false });
  const rows = q.data?.signals ?? [];
  return (
    <Card className="p-4" data-testid="signals-card">
      <h2 className="text-sm font-semibold text-text-primary">{title}</h2>
      {q.isLoading ? <p className="mt-2 text-xs text-text-muted">Loading…</p>
        : q.isError ? <p className="mt-2 text-xs text-text-muted">Could not be loaded right now.</p>
        : rows.length === 0 ? <p className="mt-2 text-xs text-text-muted">No paper strategy has taken a position here yet.</p>
        : (
          <ul className="mt-2 divide-y divide-border">
            {rows.map((s) => (
              <li key={s.id} className="flex items-center justify-between gap-3 py-2 text-xs">
                <span className="min-w-0 truncate">
                  <span className="font-medium text-text-primary">{s.instrument_name ?? s.instrument_key.replace(/^(sym|isin):/, "")}</span>
                  <span className="ml-2 text-text-muted">{s.strategy_id.replace(/[:_]/g, " ")}</span>
                </span>
                <span className="flex shrink-0 items-center gap-2">
                  <Badge variant={DIRECTION_BADGE[s.direction]} className="text-[10px]">{s.direction}</Badge>
                  <span className="w-12 text-right text-text-muted">{dayLabel(s.ts)}</span>
                </span>
              </li>
            ))}
          </ul>
        )}
    </Card>
  );
}
