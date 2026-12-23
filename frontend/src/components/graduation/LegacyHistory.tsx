import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { formatDate, formatPercent } from "../../lib/format";
import { useTx, fill } from "../../lib/pageText";

interface LegacyReading {
  id: string;
  graduated: boolean;
  overall_progress: number;
  created_at: string | null;
}

/** Earlier readings of the old graduation criteria: when the share met changed. */
export function LegacyHistory() {
  const tx = useTx();
  const history = useQuery({
    queryKey: ["graduation-history"],
    queryFn: () => api<LegacyReading[]>("/api/graduation/history?limit=10"),
  });
  if (history.isError) return <p role="alert" className="text-xs text-danger">{tx("Couldn't load earlier readings.")}</p>;
  const rows = history.data ?? [];
  if (rows.length < 2) return null;
  return (
    <details className="text-xs">
      <summary className="cursor-pointer text-text-secondary">{fill(tx("Earlier readings ({n})"), { n: rows.length })}</summary>
      <ul className="mt-2 divide-y divide-border">
        {rows.map((r) => (
          <li key={r.id} className="flex justify-between py-1">
            <span className="text-text-muted">{r.created_at ? formatDate(r.created_at) : "—"}</span>
            <span className="font-mono tabular-nums">{formatPercent(r.overall_progress, { digits: 0 })}{r.graduated ? tx(" · graduated") : ""}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}
