import type { TrustFamilyTest, TrustMandateTest, TrustNoiseCheck, TrustSelectionTest, TrustTimeGrid } from "../../lib/api";
import { Badge } from "../../components/ui/badge";
import { Card } from "../../components/ui/card";
import { fmtDay, fmtE, fmtPct, fmtPp, fmtYears } from "./trustFormat";
import { formatNumber } from "../../lib/format";
import { useTx, fill } from "../../lib/pageText";

const SELECTION_STATE: Record<TrustSelectionTest["state"], { label: string; meaning: string }> = {
  too_early: { label: "Too early", meaning: "Fewer than three months of trading days: read the numbers as noise." },
  no_evidence: {
    label: "No evidence yet",
    meaning: "Neither a selection edge, nor harm, nor an edge too small to follow has shown so far.",
  },
  skill: { label: "Picks well", meaning: "The picks beat the stocks Discover could have picked instead." },
  harm: { label: "Harm", meaning: "The picks did worse than the stocks Discover could have picked instead." },
  not_worth_following: {
    label: "Not worth following",
    meaning: "The picks' edge over the alternatives is below what pays for trading them.",
  },
  not_valid: {
    label: "Not valid: serial correlation",
    meaning:
      "The daily values persist from one day to the next, so these daily tests can raise false alarms. No verdict here is acted on. ADR 0018 moves the test to one observation per 21 days; that test is not built yet.",
  },
};

const MANDATE_STATE: Record<TrustMandateTest["state"], string> = {
  too_early: "Measuring its noise (first 63 days)",
  no_evidence: "Running",
  retire: "Retired: not worth running",
  retire_pending: "Shown not worth running; retires once its noise check passes at 252 days",
  not_valid: "Not valid: serial correlation (no verdict is acted on)",
};

/** One line on the §11 noise check: what it measured so far and what is next. */
export function noiseText(nc: TrustNoiseCheck): string {
  // A failure is final: the looks after it are not shown.
  const done = nc.looks.filter(
    (l) => l.vr != null && (nc.status !== "failed" || nc.failed_at_day == null || l.day <= nc.failed_at_day),
  );
  const measured = done.map((l) => `day ${l.day}: ${formatNumber(l.vr, { digits: 2 })} (limit ${l.cutoff})`).join(" · ");
  const next = nc.looks.find((l) => l.vr == null);
  if (nc.status === "failed") return `Noise check failed at day ${nc.failed_at_day}: ${measured}.`;
  if (nc.status === "passed") return `Noise check passed: ${measured}.`;
  const nextText = next ? `next look at ${next.day} trading days` : "";
  return nc.status === "pending"
    ? `Noise check: first look at ${next?.day ?? 63} trading days.`
    : `Noise check so far: ${measured}; ${nextText}.`;
}

function Stat({ label, value, sub }: { label: string; value: string; sub?: string | null }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-text-muted">{label}</dt>
      <dd className="font-mono text-sm font-semibold tabular-nums text-text-primary">{value}</dd>
      {sub ? <dd className="text-[11px] text-text-muted">{sub}</dd> : null}
    </div>
  );
}

export function gridText(t: TrustTimeGrid): string {
  return t.grid
    .map((g) => {
      const edge = `${formatNumber(g.edge_21d * 100, { digits: 2, minDigits: 0 })} %`;
      const years = g.beyond_40y || g.q50_years == null ? "> 40 years" : `about ${fmtYears(g.q50_years)} years`;
      return `${edge}: ${years}`;
    })
    .join(" · ");
}

/** S and U: Discover's picks against the stocks it could have picked (ADR 0018 amendment of 2026-10-14). */
export function SelectionCard({ sel, f1 }: { sel: TrustSelectionTest; f1?: TrustFamilyTest }) {
  const tx = useTx();
  const meta = SELECTION_STATE[sel.state];
  const ci = sel.mean_ci_21d;
  const te = f1?.sd_daily != null ? f1.sd_daily * Math.sqrt(252) : null;
  const weighted = sel.series === "selection_w";
  const primary = sel.role !== "secondary";
  return (
    <Card className="space-y-3 p-4" data-testid={weighted ? "family-S-weighted" : "family-S"}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-0.5">
          <h3 className="text-sm font-semibold text-text-primary">
            {weighted
              ? tx("Discover's picks vs the most similar stocks it could have picked")
              : tx("Discover's picks vs the stocks it could have picked")}{" "}
            <Badge variant={primary ? "outline" : "secondary"} className="ml-1 align-middle text-[10px]">
              {primary ? tx("Primary::test") : tx("Secondary (earlier design)")}
            </Badge>
          </h3>
          <p className="text-xs text-text-secondary">{sel.question}</p>
          <p className="text-xs text-text-secondary">{sel.futility_question}</p>
        </div>
        <Badge variant={sel.state === "harm" || sel.state === "not_worth_following" ? "danger" : "secondary"}>
          {meta.label}
          {sel.provisional ? tx(" (provisional)") : ""}
        </Badge>
      </div>
      <p className="text-xs text-text-secondary">
        {tx(meta.meaning)}
        {sel.provisional ? tx(" Provisional until the noise check's last look at 252 trading days.") : ""}
      </p>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-4">
        <Stat
          label={tx("Trading days tested")}
          value={formatNumber(sel.n_days, { digits: 0 })}
          sub={sel.n_days ? fill(tx("since {n}"), { n: fmtDay(sel.first_day ?? sel.start) }) : fill(tx("starts {start}"), { start: fmtDay(sel.start) })}
        />
        <Stat
          label={tx("Picks minus alternatives")}
          value={sel.mean_21d != null ? `${fmtPp(sel.mean_21d, 2)} / 21 days` : "—"}
          sub={ci ? fill(tx("90 % interval {n} to {n2}"), { n: fmtPp(ci[0], 2), n2: fmtPp(ci[1], 2) }) : null}
        />
        <Stat
          label={tx("Evidence (e-value)")}
          value={`skill ${fmtE(sel.e_skill)} · harm ${fmtE(sel.e_harm)}`}
          sub={fill(tx("one verdict needs {threshold}"), { threshold: sel.threshold })}
        />
        <Stat
          label={tx("Too small to follow")}
          value={`e ${fmtE(sel.e_futility)}`}
          sub={fill(tx("verdict at {futility_threshold}; margin {futility_delta_21d} / 21 days before costs"), { futility_threshold: sel.futility_threshold, futility_delta_21d: fmtPp(sel.futility_delta_21d, 1) })}
        />
      </dl>
      {sel.noise_check ? (
        <p className="text-[11px] text-text-muted" data-testid="selection-noise">{fill(tx("{noise_check} It measures whether the daily values persist (variance ratio over 21 days); above the limit the daily e-values are not valid."), { noise_check: noiseText(sel.noise_check) })}</p>
      ) : null}
      {sel.robustness ? (
        <p className="text-[11px] text-text-muted" data-testid="selection-robustness">{fill(tx("Stress checks (shown, not part of the rule): on resamples of this series with its mean removed, noise alone reached {threshold} in {n} of cases; without its 5 best days the evidence is {without_best_days}; first half {first_half}, second half {second_half}."), { threshold: sel.threshold, n: sel.robustness.false_alarm == null ? "—" : `${formatNumber((sel.robustness.false_alarm * 100), { digits: 1 })} %`, without_best_days: fmtE(sel.robustness.without_best_days), first_half: fmtE(sel.robustness.first_half), second_half: fmtE(sel.robustness.second_half) })}</p>
      ) : null}
      <p className="text-sm text-text-primary" data-testid="selection-grid">{fill(tx("Median time to a verdict if the picks' true edge per 21 days is {time_to_know}."), { time_to_know: gridText(sel.time_to_know) })}</p>
      <p className="text-[11px] text-text-muted">
        {tx("The comparison with MSCI World can only catch a large edge or harm. The question this page can answer in a few years is whether the picks are worth following.")}{" "}
        {weighted
          ? tx("Alternatives are the five scored stocks of the same run and sector most like the pick in beta, volatility and momentum over the year before (the five most similar of any sector when the sector has fewer than three), and quieter picks count more. Both are fixed before the pick is made, so the test stays valid and needs far less time (ADR 0018, amendment of 2026-11-08)")
          : tx("Alternatives are the same run's scored stocks in the pick's sector (all of them when the sector has fewer than three")}
        {sel.n_fallback_days ? fill(tx("; {n_fallback_days} days used that fallback"), { n_fallback_days: sel.n_fallback_days }) : ""}
        {weighted ? "." : ")."}
        {!primary ? tx(" Kept for the record: the primary test above asks the same question with less noise.") : ""}
        {sel.rho1 != null
          ? " " + fill(tx("Day-to-day correlation of the first three months: {rho}{flag}."), { rho: formatNumber(sel.rho1, { digits: 2 }), flag: sel.rho1_flag ? tx(" (above 0.15: noted, the test stays valid)") : "" })
          : ""}
        {te != null
          ? fill(tx(" Risk budget: the basket moves {te} a year apart from MSCI World (tracking error), mostly from its sector, style and currency tilt. That is reported, not tested."), { te: fmtPct(te, 0) })
          : ""}
      </p>
    </Card>
  );
}

/** M: each mandate's futility test; a rejection retires it. */
export function MandatesCard({ mandates }: { mandates: TrustMandateTest[] }) {
  const tx = useTx();
  if (!mandates.length) return null;
  return (
    <Card className="space-y-2 p-4" data-testid="mandates">
      <h3 className="text-sm font-semibold text-text-primary">{tx("Are the mandates worth running?")}</h3>
      <p className="text-xs text-text-secondary">{fill(tx("Each mandate must add at least {delta_21d} per 21 days over MSCI World after costs. When its test shows it adds less, it is retired: it stops trading and its value is still tracked."), { delta_21d: fmtPp(mandates[0].delta_21d, 1) })}</p>
      <ul className="space-y-1 text-sm">
        {mandates.map((m) => (
          <li key={m.series} className="flex flex-wrap justify-between gap-2">
            <span className="text-text-primary">{fill(tx("Mandate {mandate}: {n}"), { mandate: m.mandate, n: MANDATE_STATE[m.state] })}</span>
            <span className="font-mono text-xs tabular-nums text-text-secondary">
              {m.n_days}{" "}{tx("days ·")}{" "}{m.mean_21d != null ? `${fmtPp(m.mean_21d, 2)} / 21 d` : "—"} · e {fmtE(m.e_futility)} of{" "}
              {m.threshold}
              {m.noise_check?.status === "failed" ? fill(tx(" · noise check failed at day {failed_at_day}"), { failed_at_day: String(m.noise_check.failed_at_day) }) : ""}
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}
