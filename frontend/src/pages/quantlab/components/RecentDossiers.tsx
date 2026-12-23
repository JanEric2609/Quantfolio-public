import { useQuery } from "@tanstack/react-query";
import { api } from "../../../lib/api";
import { Badge } from "../../../components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "../../../components/ui/card";
import { formatDate, formatPercent } from "../../../lib/format";
import { useTx } from "../../../lib/pageText";

interface Dossier {
  id: string;
  ts: string;
  conviction: number;
  dossier_json: string;
}

interface Parsed {
  symbol: string;
  verdict: string;
  rationale: string;
}

function parse(raw: string): Parsed | null {
  try {
    const d = JSON.parse(raw);
    return typeof d?.symbol === "string" ? { symbol: d.symbol, verdict: String(d.verdict ?? ""), rationale: String(d.rationale ?? "") } : null;
  } catch {
    return null;
  }
}

/** The latest write-ups the factor search produced, with verdict and conviction. */
export function RecentDossiers() {
  const tx = useTx();
  const q = useQuery({ queryKey: ["alphacrafter", "dossiers"], queryFn: () => api<Dossier[]>("/api/alphacrafter/dossiers?limit=8") });
  const rows = (q.data ?? []).map((d) => ({ d, p: parse(d.dossier_json) })).filter((r) => r.p);
  return (
    <Card data-testid="recent-dossiers">
      <CardHeader className="pb-3">
        <CardTitle className="text-sm font-medium text-text-secondary">{tx("Recent dossiers")}</CardTitle>
      </CardHeader>
      <CardContent>
        {q.isError ? (
          <p role="alert" className="text-sm text-danger">{tx("Couldn't load dossiers.")}</p>
        ) : rows.length === 0 ? (
          <p className="text-sm text-text-muted">{q.isPending ? tx("Loading…") : tx("None yet.")}</p>
        ) : (
          <ul className="divide-y divide-border text-sm">
            {rows.map(({ d, p }) => (
              <li key={d.id} className="space-y-0.5 py-2">
                <div className="flex items-center justify-between gap-3">
                  <span className="font-medium">{p!.symbol} <Badge variant={p!.verdict === "buy" ? "success" : "secondary"}>{p!.verdict || "n/a"}</Badge></span>
                  <span className="font-mono text-xs text-text-muted">{formatPercent(d.conviction, { digits: 0 })} · {formatDate(d.ts)}</span>
                </div>
                {p!.rationale ? <p className="line-clamp-2 text-xs text-text-secondary">{p!.rationale}</p> : null}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
