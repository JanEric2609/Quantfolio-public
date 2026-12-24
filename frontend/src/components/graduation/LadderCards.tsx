import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { Badge } from "../ui/badge";
import { LineChart } from "../charts/LineChart";
import { formatDate, formatNumber, formatPercent } from "../../lib/format";
import type { LadderCandidateState, LadderState } from "../../lib/api";
import { useTx, fill } from "../../lib/pageText";

const SLOT_LABELS: Record<string, string> = {
  llm: "LLM advisor (champion lineage)",
  rules: "Rules control (Mandate B)",
};

const STAGES = ["Paper", "Tuition", "Earned", "Proven"];

function pct(v: number | null | undefined, digits = 1): string {
  return v == null || !Number.isFinite(v) ? "—" : formatPercent(v, { digits });
}

function CandidateCard({ c }: { c: LadderCandidateState }) {
  const tx = useTx();
  const days = c.history.map((h) => h.day);
  const series = [
    { name: tx("Skill e-value"), data: c.history.map((h, i) => [days[i], h.e_skill ?? NaN] as [string, number]) },
    { name: tx("Harm e-value"), data: c.history.map((h, i) => [days[i], h.e_harm ?? NaN] as [string, number]) },
    { name: `${tx("Earned")} (${c.thresholds.earned})`, data: days.map((d) => [d, c.thresholds.earned] as [string, number]) },
    { name: `${tx("Proven")} (${c.thresholds.proven})`, data: days.map((d) => [d, c.thresholds.proven] as [string, number]) },
  ];
  const ddShare = c.drawdown_band ? c.relative_drawdown / c.drawdown_band : null;
  return (
    <Card data-testid={`ladder-${c.slot}`}>
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <CardTitle className="text-base">{tx(SLOT_LABELS[c.slot] ?? c.slot)}</CardTitle>
            <CardDescription>{fill(tx("Epoch {epoch} since {born_at} · {days_of_evidence} trading days of paired returns"), { epoch: c.epoch, born_at: formatDate(c.born_at), days_of_evidence: c.days_of_evidence })}</CardDescription>
          </div>
          <Badge variant={c.stage >= 2 ? "default" : "secondary"}>{fill(tx("Stage {stage}: {stage_name} · {weight_pct} %"), { stage: c.stage, stage_name: tx(c.stage_name), weight_pct: formatNumber(c.weight_pct, { digits: 1 }) })}</Badge>
        </div>
        <ol className="mt-2 flex flex-wrap gap-1 text-xs" aria-label={tx("Ladder stages")}>
          {STAGES.map((name, i) => (
            <li
              key={name}
              className={`rounded px-2 py-0.5 ${i === c.stage ? "bg-accent text-white" : "bg-surface-2 text-text-muted"}`}
            >
              {i} {tx(name)}
            </li>
          ))}
        </ol>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <p>{c.next_step}</p>
        <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div>
            <dt className="text-xs text-text-muted">{tx("Skill e-value")}</dt>
            <dd className="tabular-nums">{formatNumber(c.e_skill, { digits: 2 })}</dd>
          </div>
          <div>
            <dt className="text-xs text-text-muted">{tx("Harm e-value")}</dt>
            <dd className="tabular-nums">{formatNumber(c.e_harm, { digits: 2 })} / {c.thresholds.harm}</dd>
          </div>
          <div>
            <dt className="text-xs text-text-muted">{tx("Tracking error")}</dt>
            <dd className="tabular-nums">{pct(c.tracking_error)}</dd>
          </div>
          <div>
            <dt className="text-xs text-text-muted">{tx("Relative drawdown / band")}</dt>
            <dd className="tabular-nums">
              {pct(c.relative_drawdown)} / {pct(c.drawdown_band)}
              {ddShare != null && ddShare > 0.8 && <span className="text-danger">{" "}{tx("(near the band)")}</span>}
            </dd>
          </div>
        </dl>
        {c.history.length > 1 && (
          <LineChart
            ariaLabel={fill(tx("Evidence of the {slot} candidate against the thresholds"), { slot: c.slot })}
            className="h-56"
            xType="category"
            yLog
            series={series.map((s) => ({ ...s, data: s.data.filter((p) => Number.isFinite(p[1]) && p[1] > 0) }))}
            yFormat={(v) => formatNumber(v, { digits: 2 })}
          />
        )}
        {c.bayes && (
          <p className="text-xs text-text-muted">{fill(tx("Bayesian view (display only): prior alpha {prior_mean} ± {prior_sd} a year; posterior {posterior_mean} ± {posterior_sd}; a quarter-Kelly weight of {quarter_kelly_weight}. {note}"), { prior_mean: pct(c.bayes.prior_mean), prior_sd: pct(c.bayes.prior_sd), posterior_mean: pct(c.bayes.posterior_mean), posterior_sd: pct(c.bayes.posterior_sd), quarter_kelly_weight: pct(c.bayes.quarter_kelly_weight), note: c.bayes.note })}</p>
        )}
        {c.confidence_sequence && (
          <p className="text-xs text-text-muted">{fill(tx("Alpha lies between {alpha_low} and {alpha_high} a year ({level} confidence sequence, valid at any stopping time)."), { alpha_low: pct(c.confidence_sequence.alpha_low), alpha_high: pct(c.confidence_sequence.alpha_high), level: pct(c.confidence_sequence.level, 0) })}</p>
        )}
        {c.self_normalized_cs && (
          <p
            className="text-xs text-text-muted"
            title={tx("Kutta and Shao 2026: needs no volatility scaling or independence assumption, only weak serial dependence. A check beside the ladder's own e-process; it gates nothing.")}
          >
            {tx("Cross-check without the independence assumption: alpha between")}{" "}{pct(c.self_normalized_cs.alpha_low)} {tx("and")}{" "}
            {pct(c.self_normalized_cs.alpha_high)}{" "}{tx("a year (")}{pct(c.self_normalized_cs.level, 0)}{tx(", self-normalised)")}
            {c.self_normalized_cs.excludes_zero ? tx("; zero is outside the band.") : tx("; zero is inside the band.")}
            {c.self_normalized_cs.beyond_calibrated_horizon ? tx(" Past the horizon it was calibrated for.") : ""}
          </p>
        )}
        <p className="text-xs text-text-muted">{fill(tx("Authorisation expires {expires_at}; renewal starts a new epoch."), { expires_at: formatDate(c.expires_at) })}</p>
      </CardContent>
    </Card>
  );
}

/**
 * One e-value for "neither candidate has skill" (roadmap P2). The mean of e-values is an e-value under any dependence
 * between them, so the two candidates' shared market days do not matter. Display only: the ladder's own stages still
 * use each candidate's own e-process.
 */
export function jointSkillE(candidates: { e_skill: number }[]): number | null {
  const e = candidates.map((c) => c.e_skill).filter((v) => Number.isFinite(v));
  return e.length >= 2 ? e.reduce((a, b) => a + b, 0) / e.length : null;
}

export function LadderCards({ state }: { state: LadderState }) {
  const tx = useTx();
  const g = state.epoch_guarantee;
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base">{tx("Capital ladder")}</CardTitle>
          <CardDescription>
            {tx("How much of your book the satellite (single stocks) may hold, given the evidence. It caps what an unproven idea can cost; it does not detect skill, and at realistic edges it stays at Paper or Tuition for years.")}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <p>
            {state.funding ? (
              <>
                {tx("This month the satellite target is")}{" "}
                <strong>{formatNumber(state.funding.weight_pct, { digits: 1 })} %</strong>{tx(", funded by the")}{" "}
                {tx(SLOT_LABELS[state.funding.slot] ?? state.funding.slot)}{" "}{tx("at stage")}{" "}{state.funding.stage} (
                {tx(state.funding.stage_name)}), {fill(tx("as of {when}"), { when: formatDate(state.funding.as_of) })}.
              </>
            ) : (
              <>{tx("This month the satellite target is")}{" "}<strong>0 %</strong>{tx(": no candidate is past the Paper stage.")}</>
            )}{" "}
            {tx("Stage changes take effect at the next monthly plan.")}
          </p>
          {jointSkillE(state.candidates) != null && (
            <p className="text-xs text-text-muted" data-testid="ladder-joint-e">{fill(tx("Both candidates together: joint skill e-value {n} (the average of the two, valid however closely they move together; 20 is the usual bar). Shown for reading only, it moves no stage."), { n: formatNumber(jointSkillE(state.candidates) ?? 0, { digits: 2 }) })}</p>
          )}
          <p className="text-xs text-text-muted">{fill(tx("A candidate with no skill reaches Earned in its first epoch with a chance of at most {n}, Proven at most {n2}; over every epoch of both slots together at most {earned_ever_max} and {proven_ever_max}."), { n: pct(g.earned_epoch1 / 2, 0), n2: pct(g.proven_epoch1 / 2, 1), earned_ever_max: pct(g.earned_ever_max, 0), proven_ever_max: pct(g.proven_ever_max, 0) })}</p>
        </CardContent>
      </Card>
      {state.candidates.length === 0 ? (
        <Card className="p-5 text-sm text-text-muted">{tx("No candidate is registered yet; the nightly ladder job registers them.")}</Card>
      ) : (
        state.candidates.map((c) => <CandidateCard key={c.candidate_id} c={c} />)
      )}
    </div>
  );
}
