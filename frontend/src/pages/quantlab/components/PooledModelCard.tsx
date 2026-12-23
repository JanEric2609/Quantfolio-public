import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../../../lib/api";
import { EvidenceCard } from "../../../components/evidence/EvidenceCard";
import { Badge } from "../../../components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "../../../components/ui/card";
import { formatDate } from "../../../lib/format";
import { useTx, fill } from "../../../lib/pageText";

interface ModelCard {
  ic: number;
  nw_t: number;
  passed: boolean;
  nw_lags?: number;
  t_fixed_b?: number;
  lags_fixed_b?: number;
  crit_fixed_b?: number;
  n_dates?: number;
}
interface PooledStatus {
  trained: boolean;
  status?: string;
  served?: boolean;
  trained_at?: string | null;
  reason?: string | null;
  study?: {
    served_model?: string;
    first_date?: string;
    last_date?: string;
    models?: Record<string, ModelCard>;
    baseline_mom_12_1?: ModelCard;
    incremental?: { parent?: string; diff_ic?: number; diff_nw_t?: number };
    rank_autocorr_20d?: number | null;
    gate?: { min_ic: number; min_nw_t: number; min_incremental_t?: number };
  };
}

const f = (v: number | undefined | null, d = 3) => (v == null || !Number.isFinite(v) ? "—" : v.toFixed(d));

/** The weekly pooled ML study behind Discover's ML score: is it served, and how far from the gate. */
export function PooledModelCard() {
  const tx = useTx();
  const q = useQuery({ queryKey: ["quant", "pooled-ml"], queryFn: () => api<PooledStatus>("/api/quant/factors/pooled-ml") });
  const d = q.data;
  const s = d?.study;
  const served = s?.models?.[s?.served_model ?? "gbm"];
  const inc = s?.incremental;
  return (
    <Card data-testid="pooled-model-card">
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center justify-between text-sm font-medium text-text-secondary">
          <span>{tx("Discover ML model")}</span>
          {d?.trained ? <Badge variant={d.served ? "success" : "secondary"}>{d.served ? "served" : tx("not served")}</Badge> : null}
        </CardTitle>
      </CardHeader>
      <CardContent>
        {q.isError ? (
          <p role="alert" className="text-sm text-danger">{tx("Couldn't load the model status.")}</p>
        ) : !d ? (
          <p className="text-sm text-text-muted">{tx("Loading…")}</p>
        ) : !d.trained ? (
          <p className="text-sm text-text-muted">{tx("Not trained yet. It runs on Saturdays.")}</p>
        ) : (
          <div className="space-y-2 text-sm">
            <dl className="grid grid-cols-2 gap-x-4 gap-y-1 font-mono text-xs sm:grid-cols-4">
              <div><dt className="text-text-muted">{fill(tx("IC (gate {min_ic})"), { min_ic: f(s?.gate?.min_ic, 2) })}</dt><dd>{f(served?.ic)}</dd></div>
              <div><dt className="text-text-muted">{fill(tx("t (gate {min_nw_t})"), { min_nw_t: f(s?.gate?.min_nw_t, 1) })}</dt><dd>{f(served?.nw_t, 2)}</dd></div>
              <div><dt className="text-text-muted">{tx("Momentum alone")}</dt><dd>{f(s?.baseline_mom_12_1?.ic)}</dd></div>
              <div><dt className="text-text-muted">{tx("Edge t vs")}{" "}{inc?.parent ?? tx("best feature")}{" "}{tx("(gate")}{" "}{f(s?.gate?.min_incremental_t, 1)})</dt><dd>{f(inc?.diff_nw_t, 2)}</dd></div>
            </dl>
            <EvidenceCard
              window={s?.first_date ? `${s.first_date} to ${s.last_date}, ${served?.n_dates} days out of sample` : null}
              cutoff="No language model: trained on prices only"
              statistic={served?.lags_fixed_b
                ? `t ${f(served.nw_t, 2)} at ${served.nw_lags} lags; ${f(served.t_fixed_b, 2)} at ${served.lags_fixed_b} (needs ${f(served.crit_fixed_b, 2)} for 5 %)`
                : null}
              sameMarket={inc?.parent ? fill(tx("Best single feature ({parent}): edge t {diff_nw_t}"), { parent: inc.parent, diff_nw_t: f(inc.diff_nw_t, 2) }) : null}
            />
            {d.reason ? <p className="line-clamp-2 text-xs text-text-secondary">{d.reason}</p> : null}
            <p className="text-xs text-text-muted">
              {tx("Trained")}{" "}{d.trained_at ? formatDate(d.trained_at) : "—"}{tx(". A forward record of the shadow ridge is on")}{" "}
              <Link className="underline" to="/trust">{tx("Trust")}</Link>.
            </p>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
