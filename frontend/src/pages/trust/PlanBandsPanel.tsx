import { CalendarRange } from "lucide-react";
import type { TrustPlanBandModel, TrustPlanBands } from "../../lib/api";
import { formatCurrency } from "../../lib/format";
import { Badge } from "../../components/ui/badge";
import { Skeleton } from "../../components/ui/skeleton";
import { fmtDay, fmtPct } from "./trustFormat";
import { useTrustPlanBands } from "./useTrust";
import { useTx, trNow, fill } from "../../lib/pageText";

/** Years that do not overlap before the coverage interval says anything. */
const MIN_YEARS = 5;
const NOMINAL = 0.8;

const eur = (v: number) => formatCurrency(v, "EUR", { digits: 0 });

function verdict(m: TrustPlanBandModel): { label: string; variant: "secondary" | "success" | "danger" | "warning" } {
  if (m.n_independent < MIN_YEARS || m.coverage_low == null || m.coverage_high == null) {
    return { label: trNow("Too early"), variant: "secondary" };
  }
  if (m.coverage_high < NOMINAL) return { label: trNow("Band too narrow"), variant: "danger" };
  if (m.coverage_low > NOMINAL) return { label: trNow("Band too wide"), variant: "warning" };
  return { label: trNow("No sign of trouble"), variant: "success" };
}

function ModelRow({ m }: { m: TrustPlanBandModel }) {
  const tx = useTx();
  const v = verdict(m);
  const b = m.latest;
  return (
    <div className="space-y-1" data-testid={`plan-band-${m.model}`}>
      <h3 className="flex flex-wrap items-center gap-2 text-sm font-semibold text-text-primary">
        {m.label}
        <span className="text-[11px] font-normal text-text-muted">as of {fmtDay(b.forecast_day)}</span>
        <Badge variant={v.variant} className="w-fit text-xs">
          {v.label}
        </Badge>
      </h3>
      <p className="text-xs text-text-secondary">{fill(tx("To {end_day}, in 8 years of 10: a real return between {p10} and {p90} (median {p50}). Your book would then be worth {value_p10} to {value_p90} in today's euros, with the planned {monthly_contribution} a month."), { end_day: fmtDay(b.end_day), p10: fmtPct(b.p10, 0), p90: fmtPct(b.p90, 0), p50: fmtPct(b.p50, 0), value_p10: eur(b.value_p10), value_p90: eur(b.value_p90), monthly_contribution: eur(b.monthly_contribution) })}</p>
      <p className="text-xs text-text-muted">
        {m.n_scored === 0
          ? fill(tx("Nothing to check yet: the first band is checked on {first_check}."), { first_check: fmtDay(m.first_check) })
          : fill(tx("Checked {scored}: {inside} inside, {below} below, {above} above (expected 8 in 10 inside). {independent} of them cover years that do not overlap"), { scored: m.n_scored, inside: m.inside, below: m.below, above: m.above, independent: m.n_independent }) +
            (m.coverage_low != null && m.coverage_high != null
              ? fill(tx("; inside-rate interval {lo} to {hi}."), { lo: fmtPct(m.coverage_low, 0), hi: fmtPct(m.coverage_high, 0) })
              : ".")}
      </p>
    </div>
  );
}

function Panel({ data }: { data: TrustPlanBands }) {
  const tx = useTx();
  const models = data.models ?? [];
  if (models.length === 0) {
    return (
      <p className="text-sm text-text-secondary" role="status">
        {tx("No plan band yet: the first is stored on the first evening of the month with a synced book.")}
      </p>
    );
  }
  return (
    <div className="space-y-3">
      {models.map((m) => (
        <ModelRow key={m.model} m={m} />
      ))}
      {data.note && <p className="text-xs text-text-muted">{data.note}</p>}
    </div>
  );
}

/** "Plan bands": next year's range for the book, stored monthly before the fact and checked a year later (plan D6). */
export function PlanBandsPanel() {
  const tx = useTx();
  const query = useTrustPlanBands();
  return (
    <section aria-labelledby="trust-plan-bands" className="space-y-3 rounded-lg border border-border p-4">
      <h2 id="trust-plan-bands" className="flex items-center gap-2 text-sm font-semibold text-text-primary">
        <CalendarRange className="h-4 w-4 text-text-muted" aria-hidden="true" />
        {tx("Plan bands (next year, stored before the fact)")}
      </h2>
      {query.isLoading ? (
        <Skeleton className="h-24 w-full rounded-md" />
      ) : query.isError || !query.data ? (
        <p className="text-sm text-text-secondary" role="status">
          {tx("The plan bands are unavailable right now.")}
        </p>
      ) : (
        <Panel data={query.data} />
      )}
    </section>
  );
}
