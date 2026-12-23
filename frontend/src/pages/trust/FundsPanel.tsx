import { Layers } from "lucide-react";
import type { TrustFunds, TrustHeldFund } from "../../lib/api";
import { Badge } from "../../components/ui/badge";
import { Skeleton } from "../../components/ui/skeleton";
import { fmtDay } from "./trustFormat";
import { useTrustFunds } from "./useTrust";
import { formatNumber } from "../../lib/format";
import { useTx, fill } from "../../lib/pageText";

/** Signed % a year with two decimals: tracking differences are a few hundredths of a percent. */
function fmtTd(v: number): string {
  return `${v > 0 ? "+" : v < 0 ? "−" : ""}${formatNumber(Math.abs(v), { digits: 2 })} % a year`;
}

function FundRow({ f }: { f: TrustHeldFund }) {
  const tx = useTx();
  return (
    <div role="listitem" className="flex flex-wrap items-start justify-between gap-2 text-xs" data-testid={`fund-${f.isin}`}>
      <div className="min-w-0 space-y-0.5">
        <p className="font-medium text-text-primary">{f.name}</p>
        <p className="text-text-secondary">
          {f.td_pct == null
            ? fill(tx("{index}: no measured peer on the same index."), { index: f.index })
            : fill(tx("{index}: {td_pct} against the median of its peers."), { index: f.index, td_pct: fmtTd(f.td_pct) })}
          {f.best_peer && f.gap_pct != null
            ? fill(tx(" {name} tracked {gap_pct} % a year better."), { name: f.best_peer.name, gap_pct: formatNumber(f.gap_pct, { digits: 2 }) })
            : ""}
        </p>
      </div>
      {f.td_pct != null ? (
        <Badge variant={f.flag ? "warning" : "success"} className="w-fit text-xs">
          {f.flag ? tx("Trails a peer") : tx("Tracks well")}
        </Badge>
      ) : null}
    </div>
  );
}

function Panel({ data }: { data: TrustFunds }) {
  const tx = useTx();
  const funds = data.funds ?? [];
  if (funds.length === 0) {
    return (
      <p className="text-sm text-text-secondary" role="status">
        {tx("None of your synced positions is a fund from the curated plan list, so there is nothing to compare.")}
      </p>
    );
  }
  return (
    <div className="space-y-3">
      <div role="list" className="space-y-2">
        {funds.map((f) => (
          <FundRow key={f.isin} f={f} />
        ))}
      </div>
      <p className="text-xs text-text-muted">
        {data.as_of ? fill(tx("Measured {as_of} over {years} years. "), { as_of: fmtDay(data.as_of), years: data.years }) : tx("No current measurement: the figures come with the monthly refresh. ")}
        {fill(tx("A fund more than {flag_pct} % a year behind its best same-index peer is flagged. "), { flag_pct: data.flag_pct })}
        {data.n_other_positions > 0 ? fill(tx("{n_other_positions} other positions are not compared. "), { n_other_positions: data.n_other_positions }) : ""}
        {data.note}
      </p>
    </div>
  );
}

/** "Funds": each held curated fund against the funds on the same index (plan 2026-10-14, C4 live check). */
export function FundsPanel() {
  const tx = useTx();
  const query = useTrustFunds();
  return (
    <section aria-labelledby="trust-funds" className="space-y-3 rounded-lg border border-border p-4">
      <h2 id="trust-funds" className="flex items-center gap-2 text-sm font-semibold text-text-primary">
        <Layers className="h-4 w-4 text-text-muted" aria-hidden="true" />
        {tx("Funds: do yours track their index well?")}
      </h2>
      {query.isLoading ? (
        <Skeleton className="h-16 w-full rounded-md" />
      ) : query.isError || !query.data ? (
        <p className="text-sm text-text-secondary" role="status">
          {tx("The fund comparison is unavailable right now.")}
        </p>
      ) : (
        <Panel data={query.data} />
      )}
    </section>
  );
}
