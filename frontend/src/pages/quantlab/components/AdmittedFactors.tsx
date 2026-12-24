import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { useState } from "react";
import { api } from "../../../lib/api";
import { formatDate, formatNumber } from "../../../lib/format";
import { useTx } from "../../../lib/pageText";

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
interface DiagnosticsResult {
  status: string;
  summary: string;
  steps: { key: string; label: string; status: string; message: string }[];
}

export function AdmittedFactors() {
  const tx = useTx();
  const queryClient = useQueryClient();
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const retire = useMutation({
    mutationFn: (id: string) => api(`/api/alphacrafter/factors/${id}/retire`, { method: "POST" }),
    onSuccess: () => {
      setConfirmId(null);
      return queryClient.invalidateQueries({ queryKey: ["alphacrafter", "factors"] });
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const check = useMutation({ mutationFn: () => api<DiagnosticsResult>("/api/alphacrafter/diagnostics", { method: "POST" }) });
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
        {tx("Factors the miner kept")}
      </h3>
      <div className="flex items-center gap-2 text-xs">
        <button type="button" className="text-accent underline" disabled={check.isPending} onClick={() => check.mutate()}>
          {check.isPending ? tx("Checking…") : tx("Check the factor pipeline")}
        </button>
        {check.isError ? <span role="alert" className="text-danger">{tx("The check could not run.")}</span> : null}
        {check.data ? <span className="text-text-secondary">{check.data.summary}</span> : null}
      </div>
      {check.data ? (
        <ul className="space-y-0.5 text-xs text-text-secondary" data-testid="pipeline-check">
          {check.data.steps.map((st) => (
            <li key={st.key}>{st.label}: {st.status}. {st.message}</li>
          ))}
        </ul>
      ) : null}
      {q.isLoading ? null : q.isError ? (
        <p role="alert" className="text-xs text-text-muted">{tx("The factor library could not be loaded. Reload to try again.")}</p>
      ) : rows.length === 0 ? (
        <p className="text-xs text-text-muted">{tx("None yet. The miner admits a factor only after its out-of-sample checks.")}</p>
      ) : (
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-text-muted">
            <tr>
              <th className="px-3 py-1.5 font-medium">{tx("Factor")}</th>
              <th className="px-3 py-1.5 text-right font-medium">IC</th>
              <th className="px-3 py-1.5 text-right font-medium">ICIR</th>
              <th className="px-3 py-1.5 text-right font-medium">{tx("Kept since")}</th>
              <th className="px-3 py-1.5" />
            </tr>
          </thead>
          <tbody>
            {rows.map((f) => (
              <tr key={f.id} className="border-t border-border">
                <td className="px-3 py-1.5">{f.name}</td>
                <td className="px-3 py-1.5 text-right font-mono tabular-nums">{f.ic == null ? "—" : formatNumber(f.ic, { digits: 3 })}</td>
                <td className="px-3 py-1.5 text-right font-mono tabular-nums">{f.icir == null ? "—" : formatNumber(f.icir, { digits: 2 })}</td>
                <td className="px-3 py-1.5 text-right text-text-secondary">{formatDate(f.created_at, { style: "short" })}</td>
                <td className="px-3 py-1.5 text-right text-xs">
                  {confirmId === f.id ? (
                    <span className="space-x-2">
                      <button type="button" className="text-danger underline" disabled={retire.isPending} onClick={() => retire.mutate(f.id)}>{tx("Retire it")}</button>
                      <button type="button" className="underline" onClick={() => setConfirmId(null)}>{tx("Keep")}</button>
                    </span>
                  ) : (
                    <button type="button" className="text-text-muted underline" onClick={() => setConfirmId(f.id)}>{tx("Retire")}</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
