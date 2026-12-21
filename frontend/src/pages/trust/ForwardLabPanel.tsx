import { FlaskConical } from "lucide-react";
import type { TrustAlarmQuality, TrustEtfRules, TrustNewsReaction, TrustRegimeRule, TrustForwardLab, TrustForwardLabSignal, TrustScanChecks } from "../../lib/api";
import { Badge } from "../../components/ui/badge";
import { Skeleton } from "../../components/ui/skeleton";
import { fmtDay, fmtE } from "./trustFormat";
import { useTrustForwardLab } from "./useTrust";
import { formatNumber } from "../../lib/format";

const STATE: Record<TrustForwardLabSignal["state"], { label: string; variant: "secondary" | "success" | "danger" }> = {
  not_started: { label: "Not started", variant: "secondary" },
  collecting: { label: "Collecting", variant: "secondary" },
  evidence_of_skill: { label: "Works going forward", variant: "success" },
  evidence_of_harm: { label: "Works backwards", variant: "danger" },
};

const bp = (v: number | null | undefined) => (v == null ? "—" : `${formatNumber((v * 10000), { digits: 1 })} bp`);

function SignalRow({ s }: { s: TrustForwardLabSignal }) {
  const state = STATE[s.state];
  const r = s.robustness;
  return (
    <li className="space-y-0.5 border-t border-border pt-2 first:border-t-0 first:pt-0" data-testid={`forward-lab-${s.signal}`}>
      <div className="flex flex-wrap items-center gap-2 text-sm text-text-primary">
        <span className="font-medium">{s.label}</span>
        <Badge variant={state.variant} className="w-fit text-xs">
          {state.label}
        </Badge>
      </div>
      <p className="text-xs text-text-secondary">
        {s.days === 0
          ? "No day scored yet."
          : `${s.days} days on ${s.names} stocks · mean ${bp(s.mean_daily)} a day` +
            (s.ci90_daily ? ` (90 %: ${bp(s.ci90_daily[0])} to ${bp(s.ci90_daily[1])})` : "") +
            ` · evidence: works ${fmtE(s.e_skill)}, backwards ${fmtE(s.e_harm)}`}
      </p>
      {r && (
        <p className="text-xs text-text-muted">
          Stress checks: noise alone reached the bar in {r.false_alarm == null ? "—" : `${formatNumber((r.false_alarm * 100), { digits: 1 })} %`}{" "}
          of resamples; without its 5 best days {fmtE(r.without_best_days)}; first half {fmtE(r.first_half)}, second half{" "}
          {fmtE(r.second_half)}.
        </p>
      )}
      <p className="text-[11px] text-text-muted">{s.source}</p>
    </li>
  );
}

const ic = (v: number | null | undefined) => (v == null ? "—" : formatNumber(v, { digits: 3 }));

function ScanChecks({ checks }: { checks: TrustScanChecks }) {
  const n = checks.news_follow;
  const d = checks.dispersion;
  return (
    <div className="space-y-1 border-t border-border pt-2" data-testid="forward-lab-checks">
      <p className="text-sm font-medium text-text-primary">Two shadow checks (nothing here changes a pick or an alert)</p>
      <p className="text-xs text-text-secondary">
        Does the news reading just follow the price? {n.nights === 0
          ? "Not enough rated nights yet."
          : `${n.nights} nights: it agrees with the five days before it was read (rank IC ${ic(n.ic_past.mean)}, same sign on ` +
            `${n.sign_agreement == null ? "—" : `${formatNumber(n.sign_agreement * 100, { digits: 0 })} %`} of stocks); what it predicts for the ` +
            `next 5 days is ${ic(n.forward["5"]?.mean)}, and ${ic(n.resid["5"]?.mean)} once the earlier move is removed.`}
      </p>
      <p className="text-xs text-text-secondary">
        Stock dispersion as a crash warning: {d.latest.dispersion == null
          ? "no reading yet."
          : `now at the ${formatNumber((d.latest.percentile_in_history ?? 0) * 100, { digits: 0 })}th percentile of its history. ` +
            `Link to the next 21-day fall (history, descriptive): ${ic(d.history.dispersion.ic)} against ` +
            `${ic(d.history.realised_vol_baseline.ic)} for plain volatility; forward so far ${d.forward.dispersion.n} days.`}
      </p>
    </div>
  );
}

const ETF_RULE_LABELS: Record<string, string> = {
  buy_hold: "Buy and hold",
  sma10: "10-month average switch",
  volmom: "Momentum, volatility-scaled",
  volctl: "Volatility control",
};
const pct1 = (v: number | null | undefined) => (v == null ? "—" : `${formatNumber(v * 100, { digits: 1 })} %`);

function EtfRules({ rules }: { rules: TrustEtfRules }) {
  if (rules.status !== "ok" || !rules.history || !rules.forward) {
    return (
      <p className="border-t border-border pt-2 text-xs text-text-secondary" data-testid="forward-lab-etf-rules">
        Slow ETF rules: waiting for enough price history.
      </p>
    );
  }
  const names = Object.keys(ETF_RULE_LABELS);
  return (
    <div className="space-y-1 border-t border-border pt-2" data-testid="forward-lab-etf-rules">
      <p className="text-sm font-medium text-text-primary">Slow ETF rules, judged on the worst fall, not on return</p>
      <ul className="space-y-0.5 text-xs text-text-secondary">
        {names.map((n) => (
          <li key={n}>
            {ETF_RULE_LABELS[n]}: worst fall {pct1(rules.history?.[n]?.max_drawdown)}, volatility{" "}
            {pct1(rules.history?.[n]?.ann_vol)} (history); since {fmtDay(rules.start)}:{" "}
            {rules.forward?.[n]?.days ?? 0} days, worst fall {pct1(rules.forward?.[n]?.max_drawdown)}
            {rules.weights_now?.[n] != null ? ` · in the ETF now: ${pct1(rules.weights_now[n])}` : ""}
          </li>
        ))}
      </ul>
      <p className="text-[11px] text-text-muted">
        Shadow only. Switches at month end, 5 bp per trade{rules.cash_leg === "none_zero_percent" ? ", cash earns 0 % (money-market ETF has no prices yet)" : ""}.
      </p>
    </div>
  );
}

function alarmLine(a: TrustAlarmQuality): string {
  const decided = a.hits + a.false_alarms;
  if (a.alarms === 0) return "no alarms yet";
  const rate = a.hit_rate == null ? "no verdict yet" : `${formatNumber(a.hit_rate * 100, { digits: 0 })} % of ${decided}`;
  const fa = a.false_alarms_per_year == null ? "" : `, ${formatNumber(a.false_alarms_per_year, { digits: 1 })} false alarms a year`;
  return `${a.alarms} alarm${a.alarms === 1 ? "" : "s"}, ${rate} hit${fa}${a.pending ? `, ${a.pending} still open` : ""}`;
}

function RegimeRule({ r }: { r: TrustRegimeRule }) {
  const c = r.common;
  const flag = (v: boolean | null | undefined) => (v == null ? "—" : v ? "bear" : "not bear");
  return (
    <div className="space-y-1 border-t border-border pt-2" data-testid="forward-lab-regime-rule">
      <p className="text-sm font-medium text-text-primary">Plain rule against the regime model</p>
      {r.status !== "ok" || !c || !c.rule || !c.model ? (
        <p className="text-xs text-text-secondary">
          Collecting: {r.common_days ?? 0} days where both exist (needs 60). Rule: VIX above 25 or the MSCI World ETF 10 % below its high.
        </p>
      ) : (
        <p className="text-xs text-text-secondary">
          Today: rule says {flag(r.rule_flagged_now)}, model says {flag(r.model_flagged_now)}. Over {c.days} days they agree{" "}
          {pct1(c.agreement)}. Flips a year: rule {formatNumber(c.rule.flips_per_year ?? 0, { digits: 1 })}, model{" "}
          {formatNumber(c.model.flips_per_year ?? 0, { digits: 1 })}. Half in cash when flagged, worst fall: rule{" "}
          {pct1(c.rule.overlay_max_drawdown)}, model {pct1(c.model.overlay_max_drawdown)}, buy and hold {pct1(c.buy_hold?.max_drawdown)}.
        </p>
      )}
      {c?.rule?.alarms && c.model?.alarms ? (
        <p className="text-xs text-text-secondary" data-testid="regime-alarms">
          Alarms that were followed by a 5 % fall within 21 trading days: rule {alarmLine(c.rule.alarms)}, model{" "}
          {alarmLine(c.model.alarms)}.
        </p>
      ) : null}
      <p className="text-[11px] text-text-muted">Shadow only. The regime chip is unchanged.</p>
    </div>
  );
}

function NewsReaction({ r }: { r: TrustNewsReaction }) {
  const rows = Object.entries(r.by_event_type ?? {});
  return (
    <div className="space-y-1 border-t border-border pt-2" data-testid="forward-lab-news-reaction">
      <p className="text-sm font-medium text-text-primary">Price move after each kind of news</p>
      {rows.length === 0 ? (
        <p className="text-xs text-text-secondary">
          Collecting: {r.items_with_event_type} wire items have an event type, {r.items_complete} have three sessions of prices.
        </p>
      ) : (
        <ul className="space-y-0.5 text-xs text-text-secondary">
          {rows.map(([ev, x]) => (
            <li key={ev}>
              {ev}: {x.n} items{x.enough ? "" : " (too few to read)"}; move beyond the benchmark, day 0 {pct1(x.abs_day0)}, day 1{" "}
              {pct1(x.abs_day1)}, day 2 {pct1(x.abs_day2)}.
            </li>
          ))}
        </ul>
      )}
      <p className="text-[11px] text-text-muted">Ranks alert importance, not a trading signal. Read from mid-March.</p>
    </div>
  );
}

function Panel({ data }: { data: TrustForwardLab }) {
  const signals = data.signals ?? [];
  const k = signals.length;
  return (
    <div className="space-y-3">
      <p className="text-xs text-text-secondary">
        Every night the server scores every MSCI World stock on {k} published signals and freezes the result before the next
        day's prices exist; the next night it records how each signal's long-short mix did. Nothing here changes a pick.
        A signal "works" only when its evidence passes {fmtE(k / data.alpha)} for the strongest of the {k} (e-BH at{" "}
        {Math.round(data.alpha * 100)} %), so testing many signals does not make a lucky one look proven. Recorded from{" "}
        {fmtDay(data.start)}.
      </p>
      <ul className="space-y-2">
        {signals.map((s) => (
          <SignalRow key={s.signal} s={s} />
        ))}
      </ul>
      {data.checks && <ScanChecks checks={data.checks} />}
      {data.checks?.etf_rules && <EtfRules rules={data.checks.etf_rules} />}
      {data.checks?.regime_rule && <RegimeRule r={data.checks.regime_rule} />}
      {data.checks?.news_reaction && <NewsReaction r={data.checks.news_reaction} />}
      <p className="text-xs text-text-muted">{data.note}</p>
    </div>
  );
}

/** "Forward-test lab": published signals scored nightly before the outcome (plan 2026-11-09). */
export function ForwardLabPanel() {
  const query = useTrustForwardLab();
  return (
    <section aria-labelledby="trust-forward-lab" className="space-y-3 rounded-lg border border-border p-4">
      <h2 id="trust-forward-lab" className="flex items-center gap-2 text-sm font-semibold text-text-primary">
        <FlaskConical className="h-4 w-4 text-text-muted" aria-hidden="true" />
        Forward-test lab (scored every night, before the outcome)
      </h2>
      {query.isLoading ? (
        <Skeleton className="h-24 w-full rounded-md" />
      ) : query.isError || !query.data ? (
        <p className="text-sm text-text-secondary" role="status">
          The forward-test lab is unavailable right now.
        </p>
      ) : (
        <Panel data={query.data} />
      )}
    </section>
  );
}
