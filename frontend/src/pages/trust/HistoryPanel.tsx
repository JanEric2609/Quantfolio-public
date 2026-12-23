import { History } from "lucide-react";
import type { TrustHistory, TrustTiltCard } from "../../lib/api";
import { Badge } from "../../components/ui/badge";
import { Card } from "../../components/ui/card";
import { Skeleton } from "../../components/ui/skeleton";
import { fmtDay, fmtPct } from "./trustFormat";
import { useTrustHistory } from "./useTrust";
import { formatNumber } from "../../lib/format";
import { useTx, fill } from "../../lib/pageText";

function pctYear(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  const sign = v > 0 ? "+" : v < 0 ? "−" : "";
  return `${sign}${formatNumber(Math.abs(v * 100), { digits: 1 })} % a year`;
}

function StatusChip({ passed, label }: { passed: boolean | null; label: string }) {
  return (
    <Badge variant={passed == null ? "secondary" : passed ? "success" : "danger"} className="text-xs">
      {label}
    </Badge>
  );
}

/** Full period | last ten years | after the haircut, on one scale. */
function DecayBars({ card }: { card: TrustTiltCard }) {
  const tx = useTx();
  const rows: [string, number | null][] = [
    ["Full period", card.decay.full_period],
    ["Last 10 years", card.decay.last_10_years],
    ["After the haircut, costs and tax", card.decay.after_haircut],
  ];
  const max = Math.max(0.0001, ...rows.map(([, v]) => Math.abs(v ?? 0)));
  return (
    <div className="space-y-1" role="list" aria-label={fill(tx("{label}: decay of the premium"), { label: String(card.label) })}>
      {rows.map(([label, v]) => (
        <div key={label} role="listitem" className="grid grid-cols-[9rem_1fr_6rem] items-center gap-2 text-xs">
          <span className="text-text-muted">{label}</span>
          <span className="h-2 rounded bg-surface-2">
            <span
              className={`block h-2 rounded ${v != null && v < 0 ? "bg-danger" : "bg-primary"}`}
              style={{ width: `${Math.round((Math.abs(v ?? 0) / max) * 100)}%` }}
            />
          </span>
          <span className="text-right font-mono tabular-nums">{pctYear(v)}</span>
        </div>
      ))}
    </div>
  );
}

function TiltCard({ card }: { card: TrustTiltCard }) {
  const tx = useTx();
  const fan = card.fan;
  return (
    <Card className="space-y-3 p-4" data-testid={`history-tilt-${card.region}-${card.strategy}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h4 className="text-sm font-semibold text-text-primary">
            {card.label} · {card.region === "world" ? tx("World") : card.region === "europe" ? tx("Europe") : card.region}
          </h4>
          <p className="text-[11px] text-text-muted">
            {card.gates_tilt ? tx("Decides the plan's tilt.") : tx("Shown for comparison; does not decide the tilt.")} {card.citation}
          </p>
        </div>
        <StatusChip
          passed={card.passed}
          label={`${card.passed ? tx("Passed our tests") : tx("Did not pass")}${card.long_short_t != null ? ` · ${fill(tx("t = {t} vs bar {bar}"), { t: formatNumber(card.long_short_t, { digits: 2 }), bar: formatNumber(card.t_bar, { digits: 1 }) })}` : ""}`}
        />
      </div>
      <DecayBars card={card} />
      {fan ? (
        <p className="text-xs text-text-secondary">{fill(tx("Over {years} years against your ETF, after costs and tax: in the middle half of simulated periods {n} to {n2}; in the worst 5 % {n3} or less. It came out ahead in about {n4} of 100 periods."), { years: fan.years, n: fmtPct(fan.percentiles.find((p) => p.p === 25)?.cumulative_excess ?? null, 1), n2: fmtPct(fan.percentiles.find((p) => p.p === 75)?.cumulative_excess ?? null, 1), n3: fmtPct(fan.percentiles.find((p) => p.p === 5)?.cumulative_excess ?? null, 1), n4: Math.round(fan.share_beat * 100) })}</p>
      ) : null}
      <p className={`text-[11px] ${card.stale ? "text-warning" : "text-text-muted"}`}>
        {card.months ? fill(tx("{months} months of data"), { months: card.months }) : tx("Data")} {card.start ? fill(tx("from {start} "), { start: fmtDay(card.start) }) : ""}to {fmtDay(card.end)}
        {card.stale ? tx(" — older than 12 months: re-run the factor study on a fresh data export.") : "."}
      </p>
    </Card>
  );
}

function Panel({ data }: { data: TrustHistory }) {
  const tx = useTx();
  const rm = data.ranking_model;
  const sat = data.satellite;
  const best = rm.models.reduce<(typeof rm.models)[number] | null>(
    (acc, m) => (acc == null || (m.ic_t ?? 0) > (acc.ic_t ?? 0) ? m : acc),
    null,
  );
  return (
    <div className="space-y-3">
      <p className="text-xs text-text-secondary">
        {tx("What decades of past data say about the factor tilt and the stock-ranking research, after costs, tax and a haircut for overfitting. We plan on")}{" "}{Math.round((1 - data.haircut.publication_decay) * 100)}{" "}{tx("% of the historical edge: published effects lost about")}{" "}{Math.round(data.haircut.publication_decay * 100)}{" "}{tx("% after publication (McLean and Pontiff 2016).")}{" "}{data.n_trials != null ? fill(tx("{n_trials} ideas have been tried and recorded; results are judged against that many. "), { n_trials: formatNumber(data.n_trials, { digits: 0 }) }) : ""}
        {tx("It says nothing about the live tests above.")}
      </p>

      <h3 className="text-xs font-semibold uppercase tracking-wide text-text-muted">{tx("Factor tilt")}</h3>
      {data.tilt_cards.length > 0 ? (
        <div className="grid gap-3 lg:grid-cols-2">
          {data.tilt_cards.map((c) => (
            <TiltCard key={`${c.region}-${c.strategy}`} card={c} />
          ))}
        </div>
      ) : (
        <p className="text-sm text-text-secondary">{tx("The factor study has not been run yet.")}</p>
      )}
      <p className="text-[11px] text-text-muted" data-testid="history-tilt-review">{fill(tx("Live check: {note}"), { note: data.tilt_review.note })}</p>

      <div className="grid gap-3 lg:grid-cols-2">
        <Card className="space-y-2 p-4" data-testid="history-ranking-model">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <h3 className="text-sm font-semibold text-text-primary">{tx("Stock-ranking model")}</h3>
            <StatusChip passed={null} label={tx("Strong ranking evidence · not live, gates no money")} />
          </div>
          {best ? (
            <>
              <p className="text-sm text-text-secondary">
                {tx("Across")}{" "}{best.months}{" "}{tx("out-of-sample months it ranked stocks better than chance (rank IC")}{" "}
                {formatNumber(best.ic_mean, { digits: 3 })}
                {best.ic_t != null ? `, t ≈ ${formatNumber(best.ic_t, { digits: 0 })}` : ""}{tx("). Long-only it earned")}{" "}{pctYear(best.long_only_annual)}{" "}{tx("over the market before costs; in the last")}{" "}{Math.round((best.recent_months ?? 120) / 12)}{" "}{tx("years the rank IC was")}{" "}
                {formatNumber(best.recent_ic_mean, { digits: 3 })}.
              </p>
              <p className="text-[11px] text-text-muted">
                {tx("Data to")}{" "}{fmtDay(rm.data_to)}{rm.stale ? tx(" (older than 12 months)") : ""}{tx(". Pseudo out-of-sample: walk-forward with a purge and embargo.")}
              </p>
            </>
          ) : (
            <p className="text-sm text-text-secondary">{tx("No stored model record yet (the weekly evidence gate stores it).")}</p>
          )}
        </Card>
        <Card className="space-y-2 p-4" data-testid="history-satellite">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <h3 className="text-sm font-semibold text-text-primary">{tx("Stock-picking satellite")}</h3>
            {sat.available ? (
              <StatusChip passed={sat.unlocked} label={sat.unlocked ? tx("Passed: may join the ladder") : tx("Did not pass")} />
            ) : (
              <StatusChip passed={null} label={tx("Not graded yet")} />
            )}
          </div>
          <p className="text-sm text-text-secondary">
            {tx("Turning those rankings into a handful of stocks you can actually hold, after fees and German tax.")}
            {sat.best?.dsr != null
              ? fill(tx(" Best mined score: Deflated Sharpe {dsr} against a bar of {dsr_bar}."), { dsr: formatNumber(sat.best.dsr, { digits: 2 }), dsr_bar: sat.dsr_bar })
              : ""}
            {" "}{tx("How much your book holds in stock picks is set by the capital ladder from paper records; this check only decides whether a backtest-picked strategy may become a ladder candidate.")}
          </p>
          {sat.reason ? <p className="text-[11px] text-text-muted">{sat.reason}</p> : null}
        </Card>
      </div>

      <Card className="p-4" data-testid="history-not-covered">
        <h3 className="text-sm font-semibold text-text-primary">{tx("Not covered")}</h3>
        <p className="text-sm text-text-secondary">{data.not_covered}</p>
      </Card>
      <ul className="space-y-0.5 text-[11px] text-text-muted">
        {data.disclosures.map((d) => (
          <li key={d}>{d}</li>
        ))}
      </ul>
    </div>
  );
}

/** "Historical evidence (simulated, not live)": below the live tests, never mixed into them. */
export function HistoryPanel() {
  const tx = useTx();
  const query = useTrustHistory();
  return (
    <section aria-labelledby="trust-history" className="space-y-3 rounded-lg border border-dashed border-border p-4">
      <h2 id="trust-history" className="flex items-center gap-2 text-sm font-semibold text-text-primary">
        <History className="h-4 w-4 text-text-muted" aria-hidden="true" />
        {query.data?.title ?? tx("Historical evidence (simulated, not live)")}
      </h2>
      {query.isLoading ? (
        <Skeleton className="h-40 w-full rounded-md" />
      ) : query.isError || !query.data ? (
        <p className="text-sm text-text-secondary" role="status">
          {tx("The historical record is unavailable right now.")}
        </p>
      ) : (
        <Panel data={query.data} />
      )}
    </section>
  );
}
