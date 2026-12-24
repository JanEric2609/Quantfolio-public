import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, getCrashGuard, getLadderState, getMonthlyPlan, type DiscoverRunSummary, type DiscoverRunDetail } from "../../lib/api";
import { formatCurrency, formatPercentPoints } from "../../lib/format";
import { splitContribution } from "./lessonMath";
import { useProjection } from "../quantlab/hooks/useProjection";
import { useTrustVerdict } from "../trust/useTrust";
import { Feedback, Station } from "./Station";
import type { LearnState } from "./progress";
import { APP_LOCALE, formatNumber } from "../../lib/format";
import { fill, useTx } from "../../lib/pageText";
import { rich } from "./rich";

export interface StationProps {
  state: LearnState;
  onAnswer: (id: string, value: number) => void;
}

const pctText = (v: number) => formatPercentPoints(v, { digits: v >= 10 || v === 0 ? 0 : 1 });

/** Slider that reveals the answer only after it was moved: predict first, then see. */
export function Guess({ id, state, onAnswer, min, max, step, unit, label }: StationProps & {
  id: string; min: number; max: number; step: number; unit: string; label: string;
}) {
  const tx = useTx();
  const value = state.answers[id] ?? null;
  return (
    <label className="block text-sm">
      <span className="text-text-secondary">{label}</span>
      <input
        type="range" min={min} max={max} step={step} value={value ?? min}
        onChange={(e) => onAnswer(id, Number(e.target.value))}
        className={`mt-2 w-full accent-[rgb(var(--c-accent))] ${value == null ? "opacity-50" : ""}`} aria-label={label}
      />
      <span className="text-text-primary" data-testid={`${id}-guess`}>{value == null ? tx("Not answered yet: move the slider") : `${value.toLocaleString(APP_LOCALE)}${unit}`}</span>
    </label>
  );
}

/** 1. Where my money is. */
export function WhereMyMoney(p: StationProps) {
  const tx = useTx();
  const plan = useQuery({ queryKey: ["plan", "month"], queryFn: getMonthlyPlan });
  const core = plan.data?.sleeves?.find((s) => s.key === "core");
  const empty = plan.isLoading ? tx("Loading.") : !plan.data || !plan.data.has_holdings || !core ? tx("No synced holdings yet.") : null;
  const guess = p.state.answers["where"];
  return (
    <Station id="where" title={tx("Where my money is")} question={tx("What share of your book is in the core fund?")}
      source={tx("This month")} sourceTo="/plan" empty={empty}>
      <Guess id="where" {...p} min={0} max={100} step={5} unit=" %" label={tx("Your guess for the core share")} />
      <Feedback show={guess != null && !!core}>
        {fill(tx("It is {share} of {book}."), { share: core ? pctText(core.current_pct) : "", book: plan.data ? formatCurrency(plan.data.book_eur, "EUR") : "" })}
        {guess != null && core ? " " + (Math.abs(guess - core.current_pct) <= 5 ? tx("You were close.") : fill(tx("You were {n} points off."), { n: Math.round(Math.abs(guess - core.current_pct)) })) : ""}
      </Feedback>
    </Station>
  );
}

/** 2. What the monthly plan does with a contribution. */
export function MonthlyPlanStation(p: StationProps) {
  const tx = useTx();
  const plan = useQuery({ queryKey: ["plan", "month"], queryFn: getMonthlyPlan });
  const sleeves = plan.data?.sleeves ?? [];
  const contribution = p.state.answers["plan"] ?? plan.data?.contribution_eur ?? 0;
  const empty = plan.isLoading ? tx("Loading.") : sleeves.length === 0 ? tx("No plan yet.") : null;
  const split = useMemo(() => {
    const parts = splitContribution(sleeves.map((s) => ({ current: s.current_eur, targetPct: s.target_pct })), contribution);
    // As in the plan: a stock order below the minimum is not worth its fee and goes to the core.
    const small = sleeves.findIndex((s, i) => s.key === "satellite" && parts[i] > 0 && parts[i] < (plan.data?.min_order_eur ?? 0));
    const core = sleeves.findIndex((s) => s.key === "core");
    if (small >= 0 && core >= 0) { parts[core] += parts[small]; parts[small] = 0; }
    return sleeves.map((s, i) => ({ label: s.label, eur: parts[i], open: s.key === "core" || s.target_pct > 0 })).filter((s) => s.open);
  }, [sleeves, contribution, plan.data?.min_order_eur]);
  return (
    <Station id="plan" title={tx("What the monthly plan does")} question={tx("Move the monthly amount: where does the plan send it?")}
      source={tx("This month")} sourceTo="/plan" empty={empty}>
      <Guess id="plan" {...p} min={0} max={3000} step={50} unit=" €" label={tx("Monthly amount")} />
      <Feedback show={p.state.answers["plan"] != null}>
        {split.map((s) => `${s.label} ${formatCurrency(s.eur, "EUR")}`).join(" · ")}. {tx("New money goes to whatever is below its target; locked parts get nothing yet.")}
      </Feedback>
    </Station>
  );
}

/** 3. The long-run range. */
export function LongRun(p: StationProps) {
  const tx = useTx();
  const years = p.state.answers["years"] ?? 20;
  const monthly = p.state.answers["monthly"] ?? 100;
  const proj = useProjection({ years, contribution: monthly });
  const t = proj.data?.terminal;
  const empty = proj.isError ? tx("The projection is not available.") : null;
  return (
    <Station id="longrun" title={tx("The long-run range")} question={tx("How wide is the range of outcomes? Move the years and the monthly amount.")}
      source={tx("Quant Lab → Scenarios")} sourceTo="/quantlab/scenarios" empty={empty}>
      <Guess id="years" {...p} min={5} max={40} step={5} unit={tx(" years")} label={tx("Years")} />
      <Guess id="monthly" {...p} min={0} max={1000} step={50} unit={tx(" € a month")} label={tx("Monthly contribution")} />
      <Feedback show={!!t}>
        {t ? fill(tx("In {years} years the median is {median} in today's money and the bad case (1 path in 20) {bad}. Of the {paid} paid in, {held} is what you hold today."), {
          years,
          median: formatCurrency(t.median, "EUR", { digits: 0 }),
          bad: formatCurrency(t.p5, "EUR", { digits: 0 }),
          paid: formatCurrency(t.contributed, "EUR", { digits: 0 }),
          held: t.start_value != null ? formatCurrency(t.start_value, "EUR", { digits: 0 }) : tx("today's portfolio"),
        }) : ""}
      </Feedback>
    </Station>
  );
}

const SIGNAL_LABEL: Record<string, string> = {
  momentum: "Momentum", portfolio: "Portfolio fit", fundamentals: "Fundamentals", risk: "Risk", benchmark: "Versus benchmark",
  analyst: "Analysts", sentiment: "News tone", ic_icir: "Factor exposure", ml_signal: "ML signal",
  estimate_revision: "Estimate revisions", insider_signal: "Insiders",
};

/** Composite of one stock for weights the reader sets; the rank among the shortlist is recomputed in the browser. */
export function compositeFor(inputs: { signal: string; score: number }[], weights: Record<string, number>): number {
  const total = inputs.reduce((acc, i) => acc + (weights[i.signal] ?? 1), 0);
  return total > 0 ? inputs.reduce((acc, i) => acc + i.score * (weights[i.signal] ?? 1), 0) / total : 0;
}

/** 4. Why a stock is on the list. */
export function WhyOnList(p: StationProps) {
  const tx = useTx();
  const runs = useQuery({ queryKey: ["discover-runs"], queryFn: () => api<DiscoverRunSummary[]>("/api/discover/runs") });
  const latest = runs.data?.find((r) => r.status === "completed");
  const detail = useQuery({
    queryKey: ["discover-run", latest?.id],
    queryFn: () => api<DiscoverRunDetail>(`/api/discover/runs/${latest!.id}`),
    enabled: !!latest,
  });
  const rows = (detail.data?.shortlisted ?? [])
    .map((c) => ({ symbol: c.symbol, inputs: ((c.scores as { composite_inputs?: { signal: string; score: number; weight: number }[] } | undefined)?.composite_inputs ?? []) }))
    .filter((r) => r.inputs.length > 0);
  const signals = rows[0]?.inputs.map((i) => i.signal) ?? [];
  const [weights, setWeights] = useState<Record<string, number>>({});
  const ranked = rows.map((r) => ({ symbol: r.symbol, c: compositeFor(r.inputs, weights) })).sort((a, b) => b.c - a.c);
  const empty = runs.isLoading || detail.isLoading ? tx("Loading.") : rows.length === 0 ? tx("No finished Discover run with stored scores yet.") : null;
  const first = ranked[0]?.symbol;
  return (
    <Station id="why" title={tx("Why a stock is on the list")} question={fill(tx("Give each signal a weight and see who ranks first among the {n} names on the list."), { n: rows.length })}
      source={tx("Discover")} sourceTo="/discover" empty={empty}>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {signals.map((s) => (
          <label key={s} className="text-xs text-text-secondary">
            {tx(SIGNAL_LABEL[s] ?? s)}
            <input type="range" min={0} max={3} step={0.5} value={weights[s] ?? 1} aria-label={tx(SIGNAL_LABEL[s] ?? s)}
              onChange={(e) => setWeights({ ...weights, [s]: Number(e.target.value) })} className="w-full" />
          </label>
        ))}
      </div>
      <Feedback show={!!first}>{fill(tx("With these weights {first} ranks first; the list's own weights are shown on each name's card in Discover."), { first: first ?? "" })}</Feedback>
    </Station>
  );
}

/** 5. Shadow or recommendation: the hit rate against a coin flip. */
export function HitRate(p: StationProps) {
  const tx = useTx();
  const verdict = useTrustVerdict();
  const ideas = verdict.data?.types.find((t) => t.type === "ideas") ?? verdict.data?.types[0];
  const empty = verdict.isLoading ? tx("Loading.") : !ideas || ideas.hit_rate == null ? tx("No resolved calls yet.") : null;
  return (
    <Station id="hit" title={tx("Shadow or recommendation?")} question={tx("Out of 100 resolved picks, how many beat MSCI World?")}
      source={tx("Can I trust it?")} sourceTo="/trust" empty={empty}>
      <Guess id="hit" {...p} min={0} max={100} step={5} unit={tx(" of 100")} label={tx("Your guess")} />
      <Feedback show={p.state.answers["hit"] != null && ideas?.hit_rate != null}>
        {ideas?.hit_rate != null ? fill(tx("{did} of 100 did ({hits} of {n} resolved). A coin flip gives 50, so the list is a shadow until the evidence says more."), { did: Math.round(ideas.hit_rate * 100), hits: ideas.hits ?? 0, n: ideas.n_calls ?? ideas.n }) : ""}
      </Feedback>
    </Station>
  );
}

/** 6. The capital ladder. */
export function Ladder(_p: StationProps) {
  const tx = useTx();
  const ladder = useQuery({ queryKey: ["graduation", "ladder"], queryFn: getLadderState });
  const c = ladder.data?.candidates?.[0];
  const empty = ladder.isLoading ? tx("Loading.") : !c ? tx("No candidate on the ladder yet.") : null;
  return (
    <Station id="ladder" title={tx("The capital ladder")} question={tx("How much evidence does a stock-picking strategy need before it gets real money?")}
      source={tx("Capital ladder")} sourceTo="/graduation" empty={empty}>
      <Feedback show={!!c}>
        {c ? fill(tx("{stage}: evidence {e} against {needed} needed for the next stage, after {days} days. {next}"), { stage: tx(c.stage_name), e: formatNumber(c.e_skill, { digits: 1 }), needed: c.thresholds.earned, days: c.days_of_evidence, next: c.next_step }) : ""}
      </Feedback>
    </Station>
  );
}

/** 7. Crash guard. */
export function CrashGuard(p: StationProps) {
  const tx = useTx();
  const guard = useQuery({ queryKey: ["plan", "crash-guard"], queryFn: getCrashGuard });
  const m = guard.data?.market;
  const empty = guard.isLoading ? tx("Loading.") : !m ? tx("No market data yet.") : null;
  return (
    <Station id="crash" title={tx("Crash guard")} question={tx("How far below its high is the world market today?")}
      source={tx("Home")} sourceTo="/" empty={empty}>
      <Guess id="crash" {...p} min={0} max={50} step={1} unit={tx(" % below")} label={tx("Your guess")} />
      <Feedback show={p.state.answers["crash"] != null && !!m}>
        {m ? fill(tx("{pct} % below its high: {level}. {rule}"), {
          pct: Math.round(m.drawdown * 100),
          level: m.level_label,
          rule: guard.data?.plan_note ? fill(tx("Your own rule: {note}"), { note: guard.data.plan_note }) : tx("You have not written a rule for a fall yet."),
        }) : ""}
      </Feedback>
    </Station>
  );
}

interface SaleTax {
  gain_eur: number; teilfreistellung_pct: number; taxable_gain_eur: number; kest_rate: number; soli_rate: number;
  tax_eur: number; estimate: boolean; not_tax_advice: boolean; note: string;
}

/** 8. Tax: the figure comes from the tax module (GET /api/learn/sale-tax), not from a copy of its rule here. */
export function TaxStation(p: StationProps) {
  const tx = useTx();
  const proceeds = p.state.answers["sale"] ?? 10000;
  const cost = 8000;
  const answered = p.state.answers["sale"] != null;
  const tax = useQuery({
    queryKey: ["learn", "sale-tax", proceeds, cost],
    queryFn: () => api<SaleTax>(`/api/learn/sale-tax?proceeds_eur=${proceeds}&cost_eur=${cost}&fund_class=aktien`),
    enabled: answered,
  });
  const t = tax.data;
  return (
    <Station id="tax" title={tx("What would one sale cost?")} question={fill(tx("You bought an equity fund for {cost}. What does a sale cost in tax?"), { cost: formatCurrency(cost, "EUR", { digits: 0 }) })}
      source={tx("Tax cockpit")} sourceTo="/tax">
      <Guess id="sale" {...p} min={8000} max={20000} step={500} unit={tx(" € proceeds")} label={tx("Sale proceeds")} />
      <Feedback show={answered}>
        {t ? (
          <>
            {fill(tx("About {tax}: {rate} plus solidarity surcharge on {taxable}, the gain after the {exempt} partial exemption for equity funds."), {
              tax: formatCurrency(t.tax_eur, "EUR", { digits: 0 }),
              rate: pctText(t.kest_rate * 100),
              taxable: formatCurrency(t.taxable_gain_eur, "EUR", { digits: 0 }),
              exempt: pctText(t.teilfreistellung_pct * 100),
            })}{" "}{t.note}{" "}
          </>
        ) : tax.isError ? tx("The tax estimate could not be loaded.") + " " : tx("Calculating.") + " "}
        {rich(tx("{label}; your broker's statement is the source of truth."), { label: <strong>{tx("Estimate, not tax advice")}</strong> })}
      </Feedback>
    </Station>
  );
}
