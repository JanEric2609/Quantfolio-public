import { useTx, fill } from "../../../lib/pageText";
import { useUiStore } from "../../../lib/store";
import { EvidenceCard } from "../../../components/evidence/EvidenceCard";
import { useMemo, useState } from "react";
import { formatCurrency, formatNumber, formatPercent } from "../../../lib/format";
import { LineChart } from "../../../components/charts/LineChart";
import { Button } from "../../../components/ui/button";
import { SummaryStrip } from "../components/SummaryStrip";
import type { MetricItem } from "../components/SummaryStrip";
import { useBacktest, useBacktestStrategies } from "../hooks/useBacktest";
import type { BacktestLineStats, BacktestRun, BacktestRunRequest } from "../../../lib/api";
import { Table } from "../../../components/ui/table";

const pct = (v?: number | null, digits = 1) => formatPercent(v, { digits });
const eur = (v?: number | null) => (v == null ? "-" : formatCurrency(v, "EUR", { digits: 0 }));
const num = (v?: number | null, digits = 2) => formatNumber(v, { digits });

const FUND_CLASSES: { value: NonNullable<BacktestRunRequest["fund_class"]>; label: string }[] = [
  { value: "aktien", label: "Equity fund (30 % exempt)" },
  { value: "misch", label: "Mixed fund (15 % exempt)" },
  { value: "immobilien", label: "Real-estate fund (60 % exempt)" },
  { value: "other", label: "Stock, bond fund or unknown (0 %)" },
];

const VERDICT: Record<string, { title: string; tone: string }> = {
  evidence: { title: "Evidence of timing skill", tone: "border-success/40 bg-success/10" },
  insufficient_evidence: { title: "Insufficient evidence", tone: "border-warn/40 bg-warn/10" },
  too_short: { title: "Too short to judge", tone: "border-warn/40 bg-warn/10" },
  reference: { title: "Reference", tone: "border-line bg-surface" },
};

const inputCls = "mt-1 w-full rounded border border-line bg-bg px-2 py-1";

/**
 * One timing rule on one instrument, in EUR, traded a day after its signal,
 * after costs and German tax, next to holding the same instrument and the
 * benchmark. Every run is a trial: the verdict deflates the excess over
 * holding for all trials so far (DSR) and checks the rule's parameter grid
 * for overfitting (PBO).
 */
// The rules' parameter names as the API spells them, in words.
const PARAM_LABELS: Record<string, string> = {
  window: "Window (days)", fast: "Fast average (days)", slow: "Slow average (days)", lookback: "Look-back (days)",
  period: "RSI period (days)", width: "Band width (σ)", oversold: "Buy below RSI", overbought: "Sell above RSI",
};

export function BacktestView() {
  const tx = useTx();
  const strategies = useBacktestStrategies();
  const backtest = useBacktest();
  const [ticker, setTicker] = useState("EUNL.DE");
  const [strategy, setStrategy] = useState("trend");
  const [edited, setEdited] = useState<Record<string, Record<string, string>>>({});
  const [years, setYears] = useState(10);
  const [commission, setCommission] = useState("10");
  const [spread, setSpread] = useState("5");
  const [fundClass, setFundClass] = useState<NonNullable<BacktestRunRequest["fund_class"]>>("aktien");
  const [tax, setTax] = useState(true);

  const selected = strategies.data?.find((s) => s.key === strategy);
  // Each rule keeps its own edits; untouched fields show its defaults.
  const params: Record<string, string> = {
    ...Object.fromEntries(Object.entries(selected?.defaults ?? {}).map(([k, v]) => [k, String(v)])),
    ...(edited[strategy] ?? {}),
  };
  const setParams = (next: Record<string, string>) => setEdited({ ...edited, [strategy]: next });

  const run = (event: React.FormEvent) => {
    event.preventDefault();
    backtest.mutate({
      ticker: ticker.trim().toUpperCase(),
      strategy,
      params: Object.fromEntries(Object.entries(params).map(([k, v]) => [k, Number(v.replace(",", "."))])),
      years,
      commission_bps: Number(commission.replace(",", ".")) || 0,
      spread_bps: Number(spread.replace(",", ".")) || 0,
      fund_class: fundClass,
      apply_tax: tax,
    });
  };

  return (
    <div className="space-y-4">
      <form onSubmit={run} className="rounded-md bg-surface p-3 text-xs" aria-label={tx("Backtest rule")}>
        <div className="flex flex-wrap items-end gap-x-4 gap-y-3">
          <label className="block">
            <span className="text-text-muted">{tx("Ticker")}</span>
            <input value={ticker} onChange={(e) => setTicker(e.target.value)} className={`${inputCls} w-28 uppercase`} />
          </label>
          <label className="block min-w-48">
            <span className="text-text-muted">{tx("Rule")}</span>
            <select value={strategy} onChange={(e) => setStrategy(e.target.value)} className={inputCls}>
              {(strategies.data ?? []).map((s) => (
                <option key={s.key} value={s.key}>{s.label}</option>
              ))}
            </select>
          </label>
          {Object.entries(params).map(([k, v]) => (
            <label key={k} className="block">
              <span className="text-text-muted">{tx(PARAM_LABELS[k] ?? k)}</span>
              <input inputMode="decimal" value={v} onChange={(e) => setParams({ ...params, [k]: e.target.value })} className={`${inputCls} w-20`} />
            </label>
          ))}
          <label className="block">
            <span className="text-text-muted">{tx("Years")}</span>
            <select value={years} onChange={(e) => setYears(Number(e.target.value))} className={`${inputCls} w-20`}>
              {[5, 10, 15, 20].map((y) => <option key={y} value={y}>{y}</option>)}
            </select>
          </label>
          <Button disabled={backtest.isPending}>{backtest.isPending ? tx("Running…") : tx("Run backtest")}</Button>
        </div>
        {selected && <p className="mt-2 text-[11px] text-text-muted">{selected.about}</p>}
        <details className="mt-2">
          <summary className="py-1 [@media(pointer:coarse)]:py-3 cursor-pointer text-text-secondary">{tx("Costs and tax (")}{commission} bp + {spread} bp{tax ? tx(", tax on") : tx(", tax off")})</summary>
          <div className="mt-2 flex flex-wrap items-end gap-3">
            <label className="block">
              <span className="text-text-muted">{tx("Commission (bp)")}</span>
              <input inputMode="decimal" value={commission} onChange={(e) => setCommission(e.target.value)} className={`${inputCls} w-24`} />
            </label>
            <label className="block">
              <span className="text-text-muted">{tx("Half-spread (bp)")}</span>
              <input inputMode="decimal" value={spread} onChange={(e) => setSpread(e.target.value)} className={`${inputCls} w-24`} />
            </label>
            <label className="block">
              <span className="text-text-muted">{tx("Fund type for tax")}</span>
              <select value={fundClass} onChange={(e) => setFundClass(e.target.value as typeof fundClass)} className={`${inputCls} w-64`}>
                {FUND_CLASSES.map((f) => <option key={f.value} value={f.value}>{tx(f.label)}</option>)}
              </select>
            </label>
            <label className="flex min-h-6 items-center gap-2">
              <input type="checkbox" checked={tax} onChange={(e) => setTax(e.target.checked)} />
              <span>{tx("Tax on sales")}</span>
            </label>
          </div>
        </details>
        <p className="mt-2 text-[11px] text-text-muted">{tx("Every run counts as a trial: the more rules and settings you try, the higher the bar for any of them.")}</p>
      </form>

      {backtest.error && (
        <div className="rounded-md border border-danger/30 bg-danger/10 p-3 text-sm">
          {backtest.error instanceof Error ? backtest.error.message : tx("The backtest failed.")}
        </div>
      )}
      {backtest.data && !backtest.data.available && (
        <div className="rounded-md bg-surface p-3 text-sm text-text-secondary">{backtest.data.reason}</div>
      )}
      {backtest.data?.available && <BacktestResultPanel r={backtest.data} />}
      {!backtest.data && !backtest.error && (
        <div className="rounded-md bg-surface p-6 text-center text-sm text-text-secondary">
          {tx("Pick a rule and run it. You get the rule next to holding the same fund and next to the benchmark, and a verdict on whether the difference is more than luck.")}
        </div>
      )}
    </div>
  );
}

function BacktestResultPanel({ r }: { r: BacktestRun }) {
  const tx = useTx();
  const lang = useUiStore((s) => s.lang);
  const label = (lang === "de" && r.label_de) || r.label;
  const s = r.stats!;
  const ev = r.evidence!;
  const v = VERDICT[ev.verdict];
  const series = r.series ?? [];
  const lines = useMemo(() => {
    const out = [
      { name: label, data: series.map((p) => [p.date, p.strategy] as [string, number]) },
      { name: fill(tx("Hold {ticker}"), { ticker: r.ticker }), data: series.map((p) => [p.date, p.buy_hold] as [string, number]) },
    ];
    if (r.benchmark) out.push({ name: r.benchmark, data: series.filter((p) => p.benchmark != null).map((p) => [p.date, p.benchmark!] as [string, number]) });
    return out;
  }, [series, label, r.ticker, r.benchmark]);

  const metrics: MetricItem[] = [
    { label: tx("Rule, a year"), value: pct(s.strategy.cagr), hint: fill(tx("holding: {cagr}"), { cagr: pct(s.buy_hold.cagr) }) },
    { label: tx("Worst fall"), value: pct(s.strategy.max_drawdown), hint: fill(tx("holding: {max_drawdown}"), { max_drawdown: pct(s.buy_hold.max_drawdown) }) },
    { label: tx("Invested"), value: pct(s.strategy.exposure, 0), hint: fill(tx("{n} trades"), { n: s.strategy.trades ?? 0 }) },
    { label: tx("Costs + tax"), value: eur((s.strategy.costs_eur ?? 0) + (s.strategy.taxes_eur ?? 0)), hint: tx("on €10.000") },
  ];
  const rows: [string, BacktestLineStats | null][] = [
    [label, s.strategy],
    [fill(tx("Hold {ticker}"), { ticker: r.ticker }), s.buy_hold],
    [r.benchmark ?? tx("Benchmark"), s.benchmark],
  ];

  return (
    <>
      <section className={`rounded-md border p-3 text-sm ${v.tone}`} data-testid="verdict">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="font-semibold">{tx(v.title)}</h2>
          <span className="text-[11px] text-text-muted">
            {r.start} – {r.end} · {num(r.years, 1)}{" "}{tx("years after a")}{" "}{r.warmup_days}{tx("-day warm-up · EUR")}
          </span>
        </div>
        <p className="mt-1 text-text-secondary">{(lang === "de" && ev.why_de) || ev.why}</p>
      </section>

      <SummaryStrip metrics={metrics} />
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <div className="min-w-0 space-y-4">

      <section className="rounded-xl bg-surface p-4">
        <h2 className="mb-1 text-sm font-semibold text-text-primary">{tx("Value of €100, after costs and tax")}</h2>
        <LineChart
          ariaLabel={tx("Backtest: rule, holding and benchmark")}
          className="h-80"
          series={lines}
          yLog
          xName={tx("Date")}
          yName={tx("€ (log scale)")}
          yFormat={(x) => formatNumber(x, { digits: 0 })}
        />
      </section>

      <section className="rounded-xl bg-surface p-4">
        <h2 className="mb-1 text-sm font-semibold text-text-primary">{tx("How far the rule fell from its high")}</h2>
        <LineChart
          ariaLabel={tx("Backtest drawdown")}
          className="h-40"
          area
          series={[{ name: "Drawdown", data: series.map((p) => [p.date, 100 * p.drawdown] as [string, number]), color: "#ef4444" }]}
          xName={tx("Date")}
          yName={tx("% below the high")}
          yFormat={(x) => `${Math.round(x)} %`}
        />
      </section>

      </div>
      <div className="min-w-0 space-y-4">
        <div className="rounded-md p-3 text-xs bg-surface space-y-1">
          <h2 className="mb-1 text-sm font-semibold text-text-primary">{tx("Is it more than luck?")}</h2>
          {ev.verdict === "reference" ? (
            <p className="text-text-secondary">{tx("Nothing to test: this is what the timing rules are measured against.")}</p>
          ) : (
            <>
              <EvidenceCard
                window={ev.window_from ? fill(tx(ev.judged_on === "daily" ? "{from} to {to}, {n} daily returns" : "{from} to {to}, {n} monthly returns"), { from: ev.window_from, to: ev.window_to ?? "", n: ev.observations ?? 0 }) : null}
                cutoff={tx("No language model: a price rule")}
                breakEven={ev.breakeven_cost_bps == null ? null
                  : fill(tx("{n} bp a trade (charged {charged})"), { n: num(ev.breakeven_cost_bps, 0), charged: num(ev.cost_bps, 0) })}
                trials={fill(tx("{n} ({distinct} distinct searches)"), { n: ev.n_trials, distinct: ev.n_trials_effective })}
                statistic={ev.sharpe_haircut == null ? null
                  : fill(tx("Sharpe of the excess {excess}, {haircut} after the haircut"), { excess: num(ev.sharpe_excess), haircut: num(ev.sharpe_haircut) })}
                sameMarket={fill(tx("Holding the same asset: {alpha} a year against it"), { alpha: pct(r.vs_buy_hold?.alpha) })}
              />
              <p>
                {tx("Deflated Sharpe of the excess over holding:")}{" "}<b className="font-mono">{num(ev.dsr)}</b> at {ev.n_trials}{" "}{tx("trials (")}{num(ev.dsr_effective)} at {ev.n_trials_effective}{" "}{tx("distinct searches). Needs")}{" "}{ev.dsr_threshold}.
              </p>
              <p>
                {tx("Probability the best of")}{" "}{ev.pbo_grid_size}{" "}{tx("parameter settings is overfit:")}{" "}
                <b className="font-mono">{ev.pbo == null ? "-" : pct(ev.pbo, 0)}</b>{tx(". Above")}{" "}{pct(ev.pbo_threshold, 0)}{" "}{tx("the in-sample winner usually loses out of sample.")}
              </p>
              <p>{fill(tx("Timing alpha against holding: {alpha} a year, t = {alpha_t_stat} (Newey-West)."), { alpha: pct(r.vs_buy_hold?.alpha), alpha_t_stat: num(r.vs_buy_hold?.alpha_t_stat) })}</p>
              {ev.min_track_record_years != null ? (
                <p>{fill(tx("Years of this excess needed to be 95 % sure it is above zero: {min_track_record_years}."), { min_track_record_years: num(ev.min_track_record_years, 1) })}</p>
              ) : (
                <p>{tx("The excess is not above zero, so no track record would make it significant.")}</p>
              )}
            </>
          )}
          {r.vs_benchmark && (
            <p className="text-text-muted">
              {tx("Against")}{" "}{r.benchmark}{tx(": beta")}{" "}{num(r.vs_benchmark.beta)}{tx(", alpha")}{" "}{pct(r.vs_benchmark.alpha)}{" "}{tx("a year (t =")}{" "}
              {num(r.vs_benchmark.alpha_t_stat)}).
            </p>
          )}
        </div>
        <div className="overflow-x-auto rounded-xl bg-surface p-4">
          <Table className="w-full text-xs">
            <thead className="text-text-muted">
              <tr>
                <th className="text-left font-normal" />
                <th className="text-right font-normal">{tx("Total")}</th>
                <th className="text-right font-normal">{tx("A year")}</th>
                <th className="text-right font-normal">Vol.</th>
                <th className="text-right font-normal">{tx("Sharpe")}</th>
                <th className="text-right font-normal">{tx("Worst fall")}</th>
              </tr>
            </thead>
            <tbody className="font-mono tabular-nums">
              {rows.map(([name, st]) => (
                <tr key={name} className="border-t border-line">
                  <td className="font-sans">{name}</td>
                  <td className="text-right">{pct(st?.total_return)}</td>
                  <td className="text-right">{pct(st?.cagr)}</td>
                  <td className="text-right">{pct(st?.volatility)}</td>
                  <td className="text-right">{num(st?.sharpe)}</td>
                  <td className="text-right">{pct(st?.max_drawdown)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
          <p className="mt-2 text-[11px] text-text-muted">{fill(tx("Sharpe in excess of {risk_free} cash."), { risk_free: pct(r.risk_free) })}</p>
        </div>
      </div>
      </div>

      {(r.trades?.length ?? 0) > 0 && (
        <details className="rounded-md p-3 text-xs bg-surface">
          <summary className="py-1 [@media(pointer:coarse)]:py-3 cursor-pointer text-sm font-semibold text-text-primary">Trades ({r.trades!.length})</summary>
          <Table className="mt-2 w-full">
            <thead className="text-text-muted">
              <tr><th className="text-left font-normal">{tx("Date")}</th><th className="text-left font-normal">{tx("Side")}</th><th className="text-right font-normal">{tx("Price (EUR)")}</th></tr>
            </thead>
            <tbody>
              {r.trades!.map((t) => (
                <tr key={`${t.date}-${t.side}`} className="border-t border-line">
                  <td className="font-mono">{t.date}</td>
                  <td>{t.side}</td>
                  <td className="text-right font-mono tabular-nums">{num(t.price_eur)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        </details>
      )}

      <details className="rounded-md p-3 text-xs text-text-secondary bg-surface">
        <summary className="py-1 [@media(pointer:coarse)]:py-3 cursor-pointer text-sm font-semibold text-text-primary">{tx("Assumptions")}</summary>
        <div className="mt-2 space-y-1">
          {Object.values(r.assumptions ?? {}).map((a) => <p key={a}>{a}</p>)}
          <p className="text-text-muted">{tx("A backtest, not a forecast or advice.")}</p>
        </div>
      </details>
    </>
  );
}
