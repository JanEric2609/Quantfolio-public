import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { formatCurrency, formatPercent } from "../../../lib/format";
import { FanChart } from "../../../components/charts/FanChart";
import { Skeleton } from "../../../components/ui/skeleton";
import { SummaryStrip } from "../components/SummaryStrip";
import type { MetricItem } from "../components/SummaryStrip";
import { useLongHistoryProjection, useProjection } from "../hooks/useProjection";
import { useGoals } from "../hooks/useGoals";
import type { Goal, LongHistoryProjection } from "../../../lib/api";
import { formatNumber } from "../../../lib/format";
import { useTx, fill } from "../../../lib/pageText";
import { useInFamily } from "../../../lib/useInFamily";

const eur = (v?: number | null) => (v == null ? "-" : formatCurrency(v, "EUR", { digits: 0 }));
const pct = (v?: number | null, digits = 1) => formatPercent(v, { digits });
// "1.5" is 1.5 and "1,5" is 1.5; "12.000" and "12.000,50" use the dot as thousands separator.
const num = (v: string): number | undefined => {
  const t = v.trim();
  if (t === "") return undefined;
  const normalised = t.includes(",") || /^\d{1,3}(\.\d{3})+$/.test(t) ? t.replace(/\./g, "").replace(",", ".") : t;
  const n = Number.parseFloat(normalised);
  return Number.isFinite(n) ? n : undefined;
};

/** Whole years from today to a goal's target date, at least 1 (undefined without a date). */
const yearsUntil = (date?: string | null): number | undefined => {
  if (!date) return undefined;
  const ms = Date.parse(date) - Date.now();
  return Number.isFinite(ms) ? Math.max(1, Math.round(ms / (365.25 * 24 * 3600 * 1000))) : undefined;
};

/** The plan drawn from history instead of one model: before and after tax, and after a bad first decade. */
function LongHistoryCard({ data, years }: { data: LongHistoryProjection; years: number }) {
  const tx = useTx();
  if (!data.available || !data.terminal || !data.after_tax || !data.bad_start || !data.assumptions || !data.inputs) {
    return (
      <section className="rounded-md p-3 text-xs text-text-secondary bg-surface" data-testid="long-history">
        <h2 className="mb-1 text-sm font-semibold text-text-primary">{tx("Checked against history")}</h2>
        <p>{data.reason ?? tx("Not available.")}</p>
      </section>
    );
  }
  const t = data.terminal;
  const a = data.assumptions;
  const mix = data.inputs.mix;
  return (
    <section className="rounded-md p-3 text-xs text-text-secondary bg-surface space-y-1" data-testid="long-history">
      <h2 className="text-sm font-semibold text-text-primary">{tx("Checked against history")}</h2>
      <p>{fill(tx("The same plan replayed on {n} years of {n2} euro-area countries since 1870, in blocks of about {mean_block_years} years, for your mix ({equity} equity, {bond} bonds, {cash} money market). Equity returns are cut by {haircut} of their historical premium, as in ADR 0022."), { n: a.years_of_history.toLocaleString("de-DE"), n2: a.homes.length, mean_block_years: a.mean_block_years, equity: pct(mix.equity, 0), bond: pct(mix.bond, 0), cash: pct(mix.cash, 0), haircut: pct(a.haircut, 0) })}</p>
      <ul className="list-disc space-y-0.5 pl-4">
        <li>{fill(tx("In {years} years: median {median}, bad case (5th percentile) {p5}; {p_below_contributed} of paths end below the {contributed} paid in by then (portfolio today plus what you add)."), { years, median: eur(t.median), p5: eur(t.p5), p_below_contributed: pct(t.p_below_contributed, 0), contributed: eur(t.contributed) })}</li>
        <li>{fill(tx("After selling everything at the end and paying the flat tax on the nominal gain: median {median} (tax about {median_tax}), bad case {p5}."), { median: eur(data.after_tax.median), median_tax: eur(data.after_tax.median_tax), p5: eur(data.after_tax.p5) })}</li>
        <li>{fill(tx("If the first {first_years} years go as badly as the worst tenth: median {median}, bad case {p5}."), { first_years: data.bad_start.first_years, median: eur(data.bad_start.median), p5: eur(data.bad_start.p5) })}</li>
        {data.all_countries && (
          <li>{fill(tx("All {homes} countries instead: median {median}, bad case {p5}."), { homes: data.all_countries.homes, median: eur(data.all_countries.median), p5: eur(data.all_countries.p5) })}</li>
        )}
        {data.goal && (
          <li>{fill(tx("Chance of the goal: {probability} before tax, {probability_after_tax} after."), { probability: pct(data.goal.probability, 0), probability_after_tax: pct(data.goal.probability_after_tax, 0) })}</li>
        )}
      </ul>
      <p className="text-text-muted">{fill(tx("Source: {source}. Yearly steps; the Vorabpauschale counts against the final tax and is not shown separately. Estimate, not a forecast, tax advice or advice."), { source: a.source })}</p>
    </section>
  );
}

/**
 * Where the book could be in N years, in today's euros: a fan of 10,000
 * paths with monthly contributions, drift from a published long-run estimate
 * (Control Center › Profile › Projections), drift uncertainty and fat tails
 * (foundation/wealth_planner.py). The median is the central path; the mean
 * is higher and shown only for contrast.
 */
export function ScenariosView() {
  const tx = useTx();
  const inFamily = useInFamily();
  const [years, setYears] = useState(30);
  const [goal, setGoal] = useState("");
  const [contribution, setContribution] = useState("");
  const [realReturn, setRealReturn] = useState("");
  const [params, setParams] = useSearchParams();
  const goals = useGoals().data ?? [];
  const selectedGoal = params.get("goal");
  const pickGoal = (g: Goal | null) => {
    setParams((old) => {
      if (g) old.set("goal", g.id);
      else old.delete("goal");
      return old;
    });
    if (!g) return;
    if (g.target_amount) setGoal(String(g.target_amount));
    const y = yearsUntil(g.target_date);
    if (y) setYears(y);
    if (g.monthly_contribution) setContribution(String(g.monthly_contribution));
  };
  // A link such as /quantlab/scenarios?goal=<id> applies that goal once the list has loaded.
  const [applied, setApplied] = useState<string | null>(null);
  useEffect(() => {
    if (!selectedGoal || applied === selectedGoal || goals.length === 0) return;
    setApplied(selectedGoal);
    const g = goals.find((x) => x.id === selectedGoal);
    if (g) pickGoal(g);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedGoal, applied, goals]);
  const rr = num(realReturn);
  const proj = useProjection({
    years,
    goal: num(goal),
    contribution: num(contribution),
    realReturn: rr != null ? rr / 100 : undefined,
  });
  const history = useLongHistoryProjection({ years, goal: num(goal), contribution: num(contribution) });
  const d = proj.data;
  const fan = d?.fan ?? [];
  const g = d?.goal;

  const metrics: MetricItem[] = [
    { label: fill(tx("Median in {years} years"), { years }), value: eur(d?.terminal.median), hint: tx("today's euros") },
    { label: tx("Bad case (5th percentile)"), value: eur(d?.terminal.p5), hint: tx("1 path in 20 ends lower") },
    { label: tx("Portfolio today"), value: eur(d?.terminal.start_value) },
    {
      label: fill(tx("You add over {years} years"), { years }),
      value: eur(d?.terminal.future_contributions),
      hint: contribution ? fill(tx("{n} a month"), { n: eur(num(contribution)) }) : undefined,
    },
    { label: tx("Total paid in by then"), value: eur(d?.terminal.contributed), hint: tx("today's portfolio plus what you add") },
    {
      label: tx("Chance of the goal"),
      value: g ? pct(g.probability, 0) : "-",
      hint: g
        ? fill(tx("{probability_low_drift} – {probability_high_drift} if the return is 1 SE lower / higher"), { probability_low_drift: pct(g.probability_low_drift, 0), probability_high_drift: pct(g.probability_high_drift, 0) })
        : tx("set a goal below"),
    },
  ];

  return (
    <div className="space-y-0">
      <SummaryStrip metrics={metrics} />
      <div className="space-y-4 pt-4">
        <section className="flex flex-wrap items-end gap-3 rounded-md p-3 text-xs bg-surface">
          <label className="flex flex-col gap-1">
            <span className="text-text-muted">{tx("Years")}</span>
            <select className="rounded border border-line bg-surface px-2 py-1" value={years} onChange={(e) => setYears(Number(e.target.value))}>
              {[...new Set([5, 10, 15, 20, 25, 30, 40, years])].sort((a, b) => a - b).map((y) => (
                <option key={y} value={y}>{y}</option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-text-muted">{tx("Goal (€, today's money)")}</span>
            <input className="w-32 rounded border border-line bg-surface px-2 py-1" inputMode="decimal" value={goal}
              placeholder={d?.inputs.goal_eur ? String(d.inputs.goal_eur) : tx("none")} onChange={(e) => setGoal(e.target.value)} />
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-text-muted">{tx("Monthly contribution (€)")}</span>
            <input className="w-28 rounded border border-line bg-surface px-2 py-1" inputMode="decimal" value={contribution}
              placeholder={d ? String(d.inputs.monthly_contribution_eur) : ""} onChange={(e) => setContribution(e.target.value)} />
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-text-muted">{tx("Real return (% a year)")}</span>
            <input className="w-20 rounded border border-line bg-surface px-2 py-1" inputMode="decimal" value={realReturn}
              placeholder={d ? formatNumber((100 * d.inputs.real_return), { digits: 1 }) : ""} onChange={(e) => setRealReturn(e.target.value)} />
          </label>
          <span className="text-text-muted">{inFamily ? tx("Empty fields use your book.") : tx("Empty fields use your book and your settings.")}</span>
        </section>

        {goals.length > 0 && (
          <section className="rounded-md p-3 text-xs bg-surface" data-testid="goal-presets">
            <h2 className="mb-1 text-sm font-semibold text-text-primary">{tx("Your goals")}</h2>
            <p className="mb-2 text-text-muted">{tx("Pick one to fill in the goal amount, the years and the monthly amount below.")}</p>
            <div className="flex flex-wrap gap-2">
              {goals.map((g) => (
                <button
                  key={g.id}
                  type="button"
                  aria-pressed={selectedGoal === g.id}
                  onClick={() => pickGoal(selectedGoal === g.id ? null : g)}
                  className={`rounded border px-2 py-1 text-left ${selectedGoal === g.id ? "border-accent text-accent" : "border-line"}`}
                >
                  <span className="font-medium">{g.title}</span>
                  {g.target_amount ? <span className="ml-2 text-text-muted">{eur(Number(g.target_amount))}</span> : null}
                  {g.target_date ? <span className="ml-2 text-text-muted">by {g.target_date}</span> : null}
                </button>
              ))}
            </div>
          </section>
        )}

        <section className="rounded-xl bg-surface p-4">
          <h2 className="mb-1 text-sm font-semibold text-text-primary">{tx("Your book in today's euros")}</h2>
          <p className="mb-2 text-[11px] text-text-muted">{fill(tx("Shaded: the middle half and nine in ten of {n} simulated paths. Dashed: the money you put in."), { n: d?.inputs.paths.toLocaleString("de-DE") ?? "10.000" })}</p>
          {proj.isLoading ? (
            <Skeleton className="h-80 w-full" />
          ) : (
            <FanChart
              ariaLabel={tx("Projected real wealth by year")}
              className="h-80"
              steps={fan.length}
              labels={fan.map((f) => f.year)}
              bands={fan.map((f) => ({ p05: f.p5, p25: f.p25, median: f.p50, p75: f.p75, p95: f.p95 }))}
              lines={[
                { name: tx("Total paid in (portfolio today + contributions)"), data: fan.map((f) => f.contributed), dashed: true },
                ...(g ? [{ name: tx("Goal"), data: fan.map(() => g.goal_eur), color: "#f59e0b", dashed: true }] : []),
              ]}
              xName={tx("Years from now")}
              yFormat={(v) => eur(v)}
            />
          )}
        </section>

        {d && (
          <section className="rounded-md p-3 text-xs text-text-secondary bg-surface space-y-1">
            <h2 className="text-sm font-semibold text-text-primary">{tx("Assumptions")}</h2>
            <p>
              {tx("Return")}{" "}{pct(d.inputs.real_return)}{" "}{tx("a year after inflation, compounded (")}{d.assumptions.real_return_overridden
                ? tx("your input") : fill(tx("{source}, as of {date}"), { source: d.assumptions.real_return_source, date: d.assumptions.real_return_as_of })}).{" "}
              {!inFamily && <Link to="/settings/profile#row-mc_cma_real_return" className="tap-target text-accent underline underline-offset-2">{tx("Change")}</Link>}
            </p>
            <p>{fill(tx("Each path draws its own long-run return: ± {drift_standard_error} (one standard error, as if estimated from {calibration_years} years of data), because nobody knows the future average."), { drift_standard_error: pct(d.inputs.drift_standard_error), calibration_years: d.inputs.calibration_years })}</p>
            <p>{fill(tx("Volatility {volatility} a year: {volatility_source}. Monthly shocks are {fat_tails}."), { volatility: pct(d.inputs.volatility), volatility_source: d.assumptions.volatility_source, fat_tails: d.assumptions.fat_tails })}</p>
            <p>
              {tx("The average of all paths (")}{eur(d.terminal.mean)}{tx(") is higher than the median because a few paths do very well; the median is what to plan with.")}
              {g ? fill(tx(" The chance of the goal is ±{mc_standard_error} from sampling alone."), { mc_standard_error: pct(g.mc_standard_error, 1) }) : ""}
            </p>
            <p className="text-text-muted">{tx("Estimate, not a forecast or advice. Taxes and fees are not deducted.")}</p>
          </section>
        )}

        {history.data && <LongHistoryCard data={history.data} years={years} />}
      </div>
    </div>
  );
}
