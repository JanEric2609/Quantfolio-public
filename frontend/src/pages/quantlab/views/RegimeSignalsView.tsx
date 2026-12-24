import { useTx, fill } from "../../../lib/pageText";
import { formatDate, formatNumber } from "../../../lib/format";
import { regimeRuns, useRegimeHistory } from "../hooks/useRegimeHistory";
import type { RegimeRun } from "../hooks/useRegimeHistory";
import { useRegimeWeights } from "../hooks/useRegimeWeights";
import { CissCard } from "../../../components/regime/CissCard";
import { SummaryStrip } from "../components/SummaryStrip";
import type { MetricItem } from "../components/SummaryStrip";

const STATE_COLOUR: Record<string, string> = {
  bull: "bg-success",
  bear: "bg-danger",
  sideways: "bg-text-muted",
  unknown: "bg-surface-2",
};
const colourOf = (label: string) => STATE_COLOUR[label] ?? "bg-info";

/** Two years of states as one coloured bar (width = days) with the share of time in each state. */
function Timeline({ runs }: { runs: RegimeRun[] }) {
  const tx = useTx();
  const total = runs.reduce((n, r) => n + r.days, 0);
  if (total === 0) return null;
  const share = new Map<string, number>();
  for (const r of runs) share.set(r.label, (share.get(r.label) ?? 0) + r.days);
  return (
    <section data-testid="regime-timeline" aria-labelledby="regime-tl" className="rounded-md bg-surface p-4">
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="regime-tl" className="text-sm font-semibold text-text-primary">{tx("Last")}{" "}{total >= 730 ? fill(tx("{n} years"), { n: Math.round(total / 365 * 10) / 10 }) : total >= 90 ? fill(tx("{n} months"), { n: Math.round(total / 30) }) : fill(tx("{total} days"), { total })}</h2>
        <ul className="flex flex-wrap gap-3 text-[11px] text-text-secondary">
          {[...share.entries()].sort((x, y) => y[1] - x[1]).map(([label, days]) => (
            <li key={label} className="flex items-center gap-1.5 capitalize">
              <span className={`inline-block h-2 w-2 rounded-full ${colourOf(label)}`} aria-hidden="true" />
              {label} {Math.round((100 * days) / total)} %
            </li>
          ))}
        </ul>
      </div>
      <div className="flex h-5 overflow-hidden rounded" role="img" aria-label={tx("Market state over time")}>
        {runs.map((r) => (
          <div
            key={r.from}
            className={`${colourOf(r.label)} h-full`}
            style={{ width: `${(100 * r.days) / total}%` }}
            title={`${r.label}: ${formatDate(r.from, { style: "short" })} to ${formatDate(r.to, { style: "short" })} (${r.days} d)`}
          />
        ))}
      </div>
      <div className="mt-1 flex justify-between font-mono text-[10px] text-text-muted">
        <span>{formatDate(runs[0].from, { style: "short" })}</span>
        <span>{formatDate(runs[runs.length - 1].to, { style: "short" })}</span>
      </div>
    </section>
  );
}

/** The last states the model was in: when each began and how long it lasted. */
function PastStates({ runs }: { runs: RegimeRun[] }) {
  const tx = useTx();
  const recent = runs.slice(-8).reverse();
  if (recent.length === 0) return null;
  return (
    <section data-testid="regime-history" aria-labelledby="regime-past" className="rounded-md bg-surface p-4">
      <h2 id="regime-past" className="mb-1 text-sm font-semibold text-text-primary">{tx("Past states (jump model)")}</h2>
      <ul className="divide-y divide-border text-sm">
        {recent.map((r) => (
          <li key={r.from} className="flex items-center justify-between gap-3 py-1.5">
            <span className="flex items-center gap-2 font-medium capitalize">
              <span className={`inline-block h-2 w-2 rounded-full ${colourOf(r.label)}`} aria-hidden="true" />
              {r.label}
            </span>
            <span className="font-mono text-xs tabular-nums text-text-secondary">
              {formatDate(r.from, { style: "short" })} to {formatDate(r.to, { style: "short" })} · {r.days} d
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function RegimeSignalsView() {
  const tx = useTx();
  const { data, isLoading } = useRegimeWeights();
  const history = useRegimeHistory();
  const runs = regimeRuns(history.data ?? []);
  if (isLoading)
    return (
      <div className="p-4 text-sm text-text-secondary">{tx("Loading regime data...")}</div>
    );
  if (!data)
    return (
      <div className="p-4 text-sm text-text-secondary">{tx("Regime data unavailable.")}</div>
    );

  const label = data.regime_label ?? "unknown";

  const metrics: MetricItem[] = [
    {
      label: tx("Market state"),
      value: tx(label.charAt(0).toUpperCase() + label.slice(1)).toUpperCase(),
      mono: false,
      hint: data.available ? tx("statistical jump model") : (data.reason ?? tx("not classified yet")),
    },
    {
      label: tx("In this state since"),
      value: data.state_since ?? "-",
      mono: false,
      hint: data.as_of ? fill(tx("data to {as_of}"), { as_of: data.as_of }) : undefined,
    },
    { label: tx("Crisis"), value: tx(data.crisis ? "Yes" : "No").toUpperCase(), mono: false },
  ];
  if (data.vix != null)
    metrics.push({ label: "VIX", value: formatNumber(data.vix, { digits: 1 }), metricKey: "vix", metricValue: data.vix });

  // What the state changes, and nothing more: Discover pauses new picks in
  // bear or crisis (decision/discover/regime_gate.py); no optimiser, plan or
  // backtest reads it.
  const descriptions: Record<string, string> = {
    bull: tx("Bull: the jump model reads rising prices with calm volatility. Discover runs as usual."),
    bear: tx("Bear: falling prices with high volatility. Discover pauses new picks until the state changes."),
    sideways: tx("Sideways: no clear direction. Discover runs as usual."),
    unknown: tx("Unknown: the jump model has no recent classification. Nothing is guessed; Discover runs as usual."),
  };
  const crisisNote = data.crisis ? ` ${tx("VIX is above 30, so Discover pauses new picks.")}` : "";

  return (
    <div className="space-y-0">
      <SummaryStrip metrics={metrics} />

      <div className="space-y-4 pt-4">
        <div className="rounded-md bg-surface p-3 text-sm text-text-secondary">
          {(descriptions[label] ?? descriptions.unknown) + crisisNote}
        </div>
        <CissCard />
        <Timeline runs={runs} />
        <PastStates runs={runs} />
      </div>
    </div>
  );
}
