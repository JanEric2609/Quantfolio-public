import { useQuery } from "@tanstack/react-query";
import { api } from "../../../lib/api";
import { formatDate, formatNumber } from "../../../lib/format";

export interface AdmittedFactor {
  id: string;
  name: string;
  source?: string | null;
  created_at?: string | null;
  ic?: number | null;
  icir?: number | null;
  turnover?: number | null;
}

/** Factors AlphaCrafter's miner kept after its checks, strongest information coefficient first. */
export function AdmittedFactors() {
  const q = useQuery({
    queryKey: ["alphacrafter", "factors"],
    queryFn: () => api<AdmittedFactor[]>("/api/alphacrafter/factors/library?sort_by=abs_ic"),
    staleTime: 600_000,
  });
  // Imported hypotheses (Obsidian sync) have no measured IC: they were never admitted by the miner.
  const rows = (q.data ?? []).filter((f) => typeof f.ic === "number" && f.source !== "obsidian_sync").slice(0, 10);
  return (
    <section data-testid="admitted-factors" aria-labelledby="admitted-factors-h" className="space-y-2">
      <h3 id="admitted-factors-h" className="text-[11px] font-semibold uppercase tracking-wider text-text-secondary">
        Factors the miner kept
      </h3>
      {q.isLoading ? null : q.isError ? (
        <p role="alert" className="text-xs text-text-muted">The factor library could not be loaded. Reload to try again.</p>
      ) : rows.length === 0 ? (
        <p className="text-xs text-text-muted">None yet. The miner admits a factor only after its out-of-sample checks.</p>
      ) : (
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-text-muted">
            <tr>
              <th className="px-3 py-1.5 font-medium">Factor</th>
              <th className="px-3 py-1.5 text-right font-medium">IC</th>
              <th className="px-3 py-1.5 text-right font-medium">ICIR</th>
              <th className="px-3 py-1.5 text-right font-medium">Kept since</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((f) => (
              <tr key={f.id} className="border-t border-border">
                <td className="px-3 py-1.5">{f.name}</td>
                <td className="px-3 py-1.5 text-right font-mono tabular-nums">{f.ic == null ? "—" : formatNumber(f.ic, { digits: 3 })}</td>
                <td className="px-3 py-1.5 text-right font-mono tabular-nums">{f.icir == null ? "—" : formatNumber(f.icir, { digits: 2 })}</td>
                <td className="px-3 py-1.5 text-right text-text-secondary">{formatDate(f.created_at, { style: "short" })}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
