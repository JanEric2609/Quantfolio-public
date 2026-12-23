import type { TrustDailyTests, TrustFamilyTest } from "../../lib/api";
import { Badge } from "../../components/ui/badge";
import { Disclosure } from "../../components/composed/Disclosure";
import { Card } from "../../components/ui/card";
import { LineChart } from "../../components/charts/LineChart";
import { EvidenceChip } from "./EvidenceChip";
import { PairedComparisonCard } from "./SecondaryRows";
import { MandatesCard, SelectionCard } from "./SelectionTests";
import { STATE_META, assumptionLabel, fmtDay, fmtE, fmtPct, fmtPp, fmtYears, timeToKnowText } from "./trustFormat";
import { formatNumber } from "../../lib/format";
import { useTx, fill } from "../../lib/pageText";

const TITLES: Record<TrustFamilyTest["family"], string> = {
  F1: "Discover's picks vs your ETF",
  F2: "Discover's ranking of every scored stock",
  F3: "Advisor's calls vs your ETF",
};

function Stat({ label, value, sub }: { label: string; value: string; sub?: string | null }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-text-muted">{label}</dt>
      <dd className="font-mono text-sm font-semibold tabular-nums text-text-primary">{value}</dd>
      {sub ? <dd className="text-[11px] text-text-muted">{sub}</dd> : null}
    </div>
  );
}

/** The e-value path on a log scale against the bar one verdict needs. */
function EPath({ family }: { family: TrustFamilyTest }) {
  const tx = useTx();
  if (family.path.length < 2) return null;
  const bar = family.path.map((p) => [p.day, family.threshold] as [string, number]);
  return (
    <LineChart
      ariaLabel={fill(tx("{family}: evidence over time"), { family: title(family) })}
      height={160}
      yLog
      yFormat={(v) => fmtE(v)}
      series={[
        { name: "Skill", data: family.path.map((p) => [p.day, p.e_skill] as [string, number]) },
        { name: "Harm", data: family.path.map((p) => [p.day, p.e_harm] as [string, number]) },
        { name: `Bar (${family.threshold})`, data: bar },
      ]}
    />
  );
}

const isRanking = (f: TrustFamilyTest) => f.series === "ranking" || f.series === "ranking_ef";

function title(family: TrustFamilyTest): string {
  return family.series === "ranking_ef" ? `${TITLES.F2} (least-noise weights)` : TITLES[family.family];
}

function Posterior({ family }: { family: TrustFamilyTest }) {
  const tx = useTx();
  const post = family.posterior;
  if (!post) return null;
  const tau = fmtPct(post.tau_21d, 2).replace(" %", "");
  const unit = isRanking(family) ? "long-short return" : "edge";
  return (
    <div className="space-y-1 rounded-md bg-surface-2 p-3" data-testid={`posterior-${family.family}`}>
      <p className="text-sm text-text-primary">
        {tx("Chance the")}{" "}{unit}{" "}{tx("is positive:")}{" "}<span className="font-mono font-semibold">{fmtPct(post.p_positive)}</span>{" "}
        <span className="text-text-muted">{fill(tx("(90 % credible range {ci_low_21d} to {ci_high_21d} per 21 days; sceptical prior, ±{tau} % per 21 days)"), { ci_low_21d: fmtPp(post.ci_low_21d, 2), ci_high_21d: fmtPp(post.ci_high_21d, 2), tau })}</span>
      </p>
      <p className="text-[11px] text-text-muted">{fill(tx("This number cannot declare skill: with no edge at all it passes 95 % at some point in 8–22 % of simulated histories. Only the test can. With a different prior: {n}."), { n: post.sensitivity.map((s) => `±${Math.round(s.tau_21d * 10000) / 100} % → ${fmtPct(s.p_positive)}`).join(" · ") })}</p>
    </div>
  );
}

function TimeToKnow({ family }: { family: TrustFamilyTest }) {
  const tx = useTx();
  const t = family.time_to_know;
  const assumption = assumptionLabel(t.assumption_unit, t.assumption);
  const noise =
    t.assumption_unit === "rank_ic"
      ? `IC noise ${t.ic_sd ?? "—"} per run`
      : t.basket_sd_21d != null
        ? `${Math.round(t.basket_sd_21d * 100)} % basket noise per 21 days`
        : `the measured daily noise (${fmtPct(t.sd_daily, 2)})`;
  return (
    <div className="space-y-1">
      <p className="text-sm text-text-primary">
        {tx("If the true")}{" "}{t.assumption_unit === "rank_ic" ? tx("ranking skill") : "edge"} is {assumption}{tx(", a verdict most likely takes")}{" "}
        <span className="font-semibold">{timeToKnowText(t)}</span>{" "}{tx("from the start.")}
      </p>
      <p className="text-[11px] text-text-muted">
        {tx("Simulated with")}{" "}{noise}{t.sd_measured ? tx(" (measured)") : tx(" (assumed)")}{tx(". Chance of a verdict within")}{" "}
        {t.p_within.map((w) => `${w.years} years: ${fmtPct(w.p)}`).join(", ")}{tx(". Median at other values:")}{" "}
        {t.grid.map((g) => `${assumptionLabel(t.assumption_unit, g.assumption)} → ${g.q50_years != null ? `${fmtYears(g.q50_years)} y` : "never within the simulation"}`).join(" · ")}{tx(". If there is no edge, no verdict ever comes; that is the test working.")}
      </p>
    </div>
  );
}

export function FamilyCard({ family, start }: { family: TrustFamilyTest; start: string }) {
  const tx = useTx();
  const chip = { state: family.state, n: family.n_days, n_needed: null, benchmarked: true, type: "ideas" as const };
  const ci = family.mean_ci_21d;
  return (
    <Card className="space-y-3 p-4" data-testid={family.series === "ranking_ef" ? "family-F2-ef" : `family-${family.family}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-0.5">
          <h3 className="text-sm font-semibold text-text-primary">
            {title(family)}{" "}
            <Badge variant={family.role === "primary" ? "outline" : "secondary"} className="ml-1 align-middle text-[10px]">
              {family.role === "primary" ? tx("Primary::test") : tx("Secondary")}
            </Badge>
          </h3>
          <p className="text-xs text-text-secondary">{family.question}</p>
        </div>
        <EvidenceChip type={chip} />
      </div>
      <p className="text-xs text-text-secondary">{tx(STATE_META[family.state].meaning)}</p>

      <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-4">
        <Stat
          label={tx("Trading days tested")}
          value={`${formatNumber(family.n_days, { digits: 0 })}`}
          sub={family.n_days ? fill(tx("since {n}"), { n: fmtDay(family.first_day ?? start) }) : fill(tx("starts {start}"), { start: fmtDay(start) })}
        />
        <Stat
          label={isRanking(family) ? tx("Long-short return") : tx("Mean vs your ETF")}
          value={family.mean_21d != null ? `${fmtPp(family.mean_21d, 2)} / 21 days` : "—"}
          sub={ci ? fill(tx("90 % interval {n} to {n2}"), { n: fmtPp(ci[0], 2), n2: fmtPp(ci[1], 2) }) : null}
        />
        <Stat
          label={tx("Evidence (e-value)")}
          value={`skill ${fmtE(family.e_skill)} · harm ${fmtE(family.e_harm)}`}
          sub={fill(tx("one verdict needs {threshold} (skill and harm, 5 % false discoveries)"), { threshold: family.threshold })}
        />
        <Stat
          label={tx("Open on an average day")}
          value={family.mean_open != null ? formatNumber(family.mean_open, { digits: 1 }) : "—"}
          sub={isRanking(family) ? tx("scored runs (cohorts)") : "calls"}
        />
      </dl>

      <EPath family={family} />
      <Disclosure title={tx("Details")} summary={tx("Chance of positive edge, time to a verdict, data notes")} className="border-0 bg-surface-2">
      <Posterior family={family} />
      <TimeToKnow family={family} />

      <p className="text-[11px] text-text-muted">
        {family.pre_registration.n_days
          ? fill(tx("{n_days} trading days before {start} are shown for context only (before pre-registration); they never enter the e-value. "), { n_days: family.pre_registration.n_days, start: fmtDay(start) })
          : ""}
        {family.n_stale_days ? fill(tx("{n_stale_days} days used a carried-forward price for at least one name. "), { n_stale_days: family.n_stale_days }) : ""}
        {family.n_clipped
          ? fill(tx("{n_clipped} days were beyond the ±{n} % clip. "), { n_clipped: family.n_clipped, n: family.series === "ranking_ef" ? 2 : 5 })
          : ""}
        {family.series === "ranking_ef"
          ? tx("The weights hold the score's rank exposure fixed and take the least risky mix of stocks for it, with covariances from the year before each run (Ledoit, Wolf and Zhao, 2019). ")
          : ""}
        {family.rho1 != null
          ? fill(tx("Day-to-day correlation of the first three months: {rho}{flag}."), { rho: formatNumber(family.rho1, { digits: 2 }), flag: family.rho1_flag ? tx(" (above 0.15: noted, the test stays valid)") : "" })
          : ""}
      </p>
      </Disclosure>
    </Card>
  );
}

/** The pre-registered calendar-time tests (ADR 0018): one card per family. */
export function FamilyTests({ tests }: { tests: TrustDailyTests }) {
  const tx = useTx();
  return (
    <section aria-labelledby="trust-tests" className="space-y-3">
      <div>
        <h2 id="trust-tests" className="text-sm font-semibold text-text-primary">
          {tx("The pre-registered tests")}
        </h2>
        <p className="text-xs text-text-secondary">{fill(tx("Fixed in advance (ADR 0018) before the results they judge. Each trading day the open calls form one portfolio held as issued; its return against your ETF that day is one observation, recorded once and never rewritten. Days count from {start}."), { start: fmtDay(tests.start) })}</p>
      </div>
      <div className="grid gap-3 xl:grid-cols-2">
        {tests.selection_weighted ? (
          <SelectionCard sel={tests.selection_weighted} f1={tests.families.find((f) => f.family === "F1")} />
        ) : null}
        {tests.ranking_efficient ? (
          <FamilyCard family={tests.ranking_efficient} start={tests.ranking_efficient.start} />
        ) : null}
        {tests.mandates?.length ? <MandatesCard mandates={tests.mandates} /> : null}
        {tests.selection ? (
          <SelectionCard sel={tests.selection} f1={tests.families.find((f) => f.family === "F1")} />
        ) : null}
        {tests.families
          .filter((f) => !f.alarm_only)
          .map((f) => (
            <FamilyCard key={f.series} family={f} start={tests.start} />
          ))}
        {tests.paired ? <PairedComparisonCard paired={tests.paired} /> : null}
      </div>
      {tests.families.some((f) => f.alarm_only) ? (
        <div className="space-y-2" data-testid="trust-alarms">
          <h3 className="text-sm font-semibold text-text-primary">{tx("Alarms")}</h3>
          <p className="text-xs text-text-secondary">
            {tx("These speak only when they cross: harm, or an edge large enough to beat MSCI World on its own.")}
          </p>
          <div className="grid gap-3 xl:grid-cols-2">
            {tests.families
              .filter((f) => f.alarm_only)
              .map((f) => (
                <FamilyCard key={f.series} family={f} start={tests.start} />
              ))}
          </div>
        </div>
      ) : null}
    </section>
  );
}
