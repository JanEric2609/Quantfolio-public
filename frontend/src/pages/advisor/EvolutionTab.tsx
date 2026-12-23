import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Swords, Trophy, BookOpenText, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { Card } from "../../components/ui/card";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { Disclosure } from "../../components/composed/Disclosure";
import { api, type EvolutionLesson, type EvolutionPairedTest, type EvolutionStatus, type EvolutionStrategy } from "../../lib/api";
import { formatDate, formatNumber } from "../../lib/format";
import { formatMetricNumber, formatMetricPercent } from "../../components/composed/MetricTile";
import { useTx, fill } from "../../lib/pageText";

const MINIMUM_LABELS: Record<string, string> = {
  trading_days: "trading days since spawn",
  horizons: "non-overlapping horizons resolved",
  pairs: "matched forecast pairs",
};

function PairedTestCard({ test }: { test: EvolutionPairedTest }) {
  const tx = useTx();
  const { rule, last } = test;
  const fmtPct = (v: number | null | undefined) => (v == null ? "—" : `${formatNumber((v * 100), { digits: 1 })} %`);
  return (
    <Card className="p-5 space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-sm font-semibold">{tx("Promotion test (pre-registered)")}</h3>
        {last && <Badge variant="outline">{last.verdict.replaceAll("_", " ")}</Badge>}
      </div>
      {last && (
        <div className="space-y-1">
          <div className="flex justify-between text-xs text-text-muted">
            <span>{tx("Looks used")}</span>
            <span className="tabular-nums">{last.looks_done} of {rule.max_looks}</span>
          </div>
          <div className="h-1.5 rounded-full bg-border/60">
            <div className="h-1.5 rounded-full bg-accent" style={{ width: `${Math.min(100, (last.looks_done / rule.max_looks) * 100)}%` }} />
          </div>
        </div>
      )}
      <Disclosure title={tx("The rule, fixed in advance")}>
        <p className="text-xs text-text-muted">{fill(tx("{endpoint}; {test}. Up to {max_looks} looks, one every {look_spacing_trading_days} trading days, each at p < {nominal_alpha_per_look} (overall {overall_alpha}). A challenger not better at the last look is retired."), { endpoint: rule.endpoint, test: rule.test, max_looks: rule.max_looks, look_spacing_trading_days: rule.look_spacing_trading_days, nominal_alpha_per_look: rule.nominal_alpha_per_look, overall_alpha: rule.overall_alpha })}</p>
      </Disclosure>
      {!last ? (
        <p className="text-sm text-text-muted">{tx("No round has run for this pair yet.")}</p>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
          <dl className="space-y-1">
            <div className="flex justify-between gap-2">
              <dt className="text-text-secondary">{tx("Mean Brier gain d̄")}</dt>
              <dd className="tabular-nums">{fmt(last.mean_d, 4)}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-text-secondary">{tx("DM statistic")}</dt>
              <dd className="tabular-nums">{fmt(last.dm_stat, 2)}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-text-secondary">p-value</dt>
              <dd className="tabular-nums">{fmt(last.p_value, 4)}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-text-secondary">{tx("Looks used")}</dt>
              <dd className="tabular-nums">
                {last.looks_done} of {rule.max_looks}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-text-secondary">{tx("Next look")}</dt>
              <dd>{last.next_look_on ? formatDate(last.next_look_on) : "—"}</dd>
            </div>
          </dl>
          <div className="space-y-1">
            <p className="text-text-secondary">{tx("Minimums")}</p>
            <ul className="space-y-0.5">
              {Object.entries(last.minimums).map(([k, ok]) => (
                <li key={k} className={ok ? "text-text-primary" : "text-text-muted"}>
                  {ok ? "✓" : "·"} {MINIMUM_LABELS[k] ?? k}
                </li>
              ))}
            </ul>
            <p className="text-xs text-text-muted">{fill(tx("{n_pairs} pairs over {n_dates} days, {horizons_resolved} horizons, {trading_days_since_spawn} trading days."), { n_pairs: last.n_pairs, n_dates: last.n_dates, horizons_resolved: last.horizons_resolved, trading_days_since_spawn: last.trading_days_since_spawn })}</p>
            <p className="text-text-secondary pt-1">{tx("Guardrails")}</p>
            <ul className="space-y-0.5 text-xs">
              <li className={last.guardrails.return_ok ? "" : "text-text-muted"}>{fill(tx("{n} return gap, lower 90 %: {return_diff_lower_90_annual} a year (floor {return_floor_annual})"), { n: last.guardrails.return_ok ? "✓" : "·", return_diff_lower_90_annual: fmtPct(last.guardrails.return_diff_lower_90_annual), return_floor_annual: fmtPct(rule.return_floor_annual) })}</li>
              <li className={last.guardrails.mdd_ok ? "" : "text-text-muted"}>{fill(tx("{n} max drawdown {mdd_challenger} vs champion {mdd_champion} (slack {mdd_slack})"), { n: last.guardrails.mdd_ok ? "✓" : "·", mdd_challenger: fmtPct(last.guardrails.mdd_challenger), mdd_champion: fmtPct(last.guardrails.mdd_champion), mdd_slack: fmtPct(rule.mdd_slack) })}</li>
            </ul>
          </div>
          <p className="sm:col-span-2 text-xs text-text-muted">
            {last.reason}
            {last.mcnemar &&
              fill(tx(" · Where they disagree on direction, the challenger was right {challenger_right} times and the champion {champion_right} (McNemar p {p_value}, display only)."), { challenger_right: last.mcnemar.challenger_right, champion_right: last.mcnemar.champion_right, p_value: formatNumber(last.mcnemar.p_value, { digits: 3 }) })}
          </p>
        </div>
      )}
    </Card>
  );
}

const fmt = (v: number | null | undefined, digits = 3) => formatMetricNumber(v, digits, "pending");
const pct = (v: number | null | undefined) => formatMetricPercent(v, 2, "pending");

/** "insufficient data" reads as broken; when we know the next batch of
 * predictions' resolve date, surface an ETA instead. */
const compositeLabel = (nextResolutionAt: string | null | undefined) =>
  nextResolutionAt ? `next evaluation ~${formatDate(nextResolutionAt)}` : "insufficient data";

function StrategyCard({ label, strategy }: { label: string; strategy: EvolutionStrategy | null }) {
  const tx = useTx();
  if (!strategy) {
    return (
      <Card className="p-5">
        <h3 className="text-sm font-semibold mb-1">{label}</h3>
        <p className="text-sm text-text-muted">
          {tx("Not created yet — the first evolution round spawns it.")}
        </p>
      </Card>
    );
  }
  const sc = strategy.scorecard;
  const framing = strategy.config["prompt_framing"] as string | undefined;
  return (
    <Card className="p-5 space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold flex items-center gap-2">
          {label === "Champion" ? <Trophy className="h-4 w-4 text-accent" /> : <Swords className="h-4 w-4" />}
          {label}
        </h3>
        <Badge variant={label === "Champion" ? "default" : "secondary"}>
          composite{" "}
          {strategy.composite === null
            ? compositeLabel(strategy.next_resolution_at)
            : formatNumber(strategy.composite, { digits: 3 })}
        </Badge>
      </div>
      {framing && <p className="text-xs italic text-text-secondary">“{framing}”</p>}
      {sc ? (
        <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
          {/* Computed over this sleeve's own paper NAV returns (advisor/scorecard.py,
              axes 1+4) — not the user's real DKB holdings shown in QuantLab, and not
              a prediction-accuracy metric — labelled distinctly to avoid confusion. */}
          <span className="text-text-muted">{tx("Sharpe (paper sleeve)")}</span>
          <span className="tabular-nums">{fmt(sc.risk_adjusted_return.sharpe)}</span>
          <span className="text-text-muted">{tx("Brier (calibration)")}</span>
          <span className="tabular-nums">{fmt(sc.calibration.brier_avg)}</span>
          <span className="text-text-muted">{tx("MZ slope / R²")}</span>
          <span className="tabular-nums">
            {fmt(sc.magnitude_accuracy.mz_slope, 2)} / {fmt(sc.magnitude_accuracy.mz_r2, 2)}
          </span>
          <span className="text-text-muted">{tx("Max drawdown")}</span>
          <span className="tabular-nums">{pct(sc.downside_discipline.max_drawdown)}</span>
          <span className="text-text-muted">{tx("Matured predictions")}</span>
          <span className="tabular-nums">{sc.n_resolved}/{sc.n_predictions}</span>
        </div>
      ) : (
        <p className="text-xs text-text-muted">{tx("Scorecard pending — no matured predictions yet.")}</p>
      )}
      <p className="text-[11px] text-text-muted">
        {strategy.promoted_at
          ? fill(tx("Champion since {promoted_at}"), { promoted_at: formatDate(strategy.promoted_at) })
          : fill(tx("Spawned {created_at}"), { created_at: formatDate(strategy.created_at) })}
      </p>
    </Card>
  );
}

export function EvolutionTab() {
  const tx = useTx();
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ["advisor-evolution"],
    queryFn: () => api<EvolutionStatus>("/api/advisor/evolution"),
  });
  const runRound = useMutation({
    mutationFn: () => api<{ verdict: string }>("/api/advisor/evolution/run", { method: "POST" }),
    onSuccess: (res) => {
      toast.success(fill(tx("Evolution round complete: {n}"), { n: res.verdict.replaceAll("_", " ") }));
      queryClient.invalidateQueries({ queryKey: ["advisor-evolution"] });
    },
    onError: (e) => toast.error(e instanceof Error ? e.message : tx("Round failed")),
  });

  if (query.isLoading) {
    return <Card className="p-6 text-sm text-text-muted">{tx("Loading evolution arena…")}</Card>;
  }
  const data = query.data;
  if (!data) {
    return <Card className="p-6 text-sm text-text-muted">{tx("Evolution status unavailable.")}</Card>;
  }

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-4">
        <p className="text-sm text-text-secondary max-w-2xl">
          {tx("Two sleeves forecast the same shortlist daily; a challenger is promoted only by a pre-registered paired test. The champion feeds the")}{" "}
          <Link to="/graduation" className="text-accent underline">{tx("capital ladder")}</Link>.
        </p>
        <Button
          variant="outline"
          size="sm"
          onClick={() => runRound.mutate()}
          disabled={runRound.isPending}
        >
          <RefreshCw className="h-4 w-4 mr-2" />
          {runRound.isPending ? tx("Running…") : tx("Run round now")}
        </Button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <StrategyCard label={tx("Champion")} strategy={data.champion} />
        <StrategyCard label={tx("Challenger")} strategy={data.challenger} />
      </div>

      {data.paired_test && <PairedTestCard test={data.paired_test} />}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="p-5">
          <h3 className="text-sm font-semibold mb-3 flex items-center gap-2">
            <Swords className="h-4 w-4" />{" "}{tx("Recent rounds")}
          </h3>
          {data.rounds.length === 0 ? (
            <p className="text-sm text-text-muted">
              {tx("No rounds recorded yet — the arena runs each trading day at 10:30 UTC.")}
            </p>
          ) : (
            <div className="space-y-3">
              {data.rounds.map((run) => (
                <div key={run.run_id} className="rounded-md border border-border p-3 text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="text-text-muted">
                      {formatDate(run.started_at)} · {run.status}
                    </span>
                  </div>
                  {run.decisions.map((d) => (
                    <div key={d.portfolio_id + d.round} className="flex items-center justify-between">
                      <span className="truncate">
                        round {d.round} ·{" "}
                        {d.portfolio_id === data.champion?.portfolio_id ? "champion" : "challenger"}
                      </span>
                      <span className="tabular-nums flex items-center gap-2">
                        {d.score.composite === null || d.score.composite === undefined
                          ? compositeLabel(
                              d.portfolio_id === data.champion?.portfolio_id
                                ? data.champion?.next_resolution_at
                                : data.challenger?.next_resolution_at,
                            )
                          : formatNumber(d.score.composite, { digits: 3 })}
                        {d.winner && <Badge className="text-[10px]">winner</Badge>}
                      </span>
                    </div>
                  ))}
                </div>
              ))}
            </div>
          )}
          {data.promotion_history.length > 0 && (
            <div className="mt-4">
              <h4 className="text-xs font-semibold text-text-secondary mb-1">{tx("Promotion history")}</h4>
              <ul className="text-xs text-text-secondary space-y-0.5">
                {data.promotion_history.map((p) => (
                  <li key={p.strategy_id}>
                    {formatDate(p.promoted_at)}{" "}{tx("— strategy")}{" "}
                    <span className="font-mono">{p.strategy_id.slice(0, 8)}</span>{" "}{tx("became champion")}
                    {p.retired_at ? fill(tx(" (retired {retired_at})"), { retired_at: formatDate(p.retired_at) }) : ""}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Card>

        <Card className="p-5">
          <h3 className="text-sm font-semibold mb-3 flex items-center gap-2">
            <BookOpenText className="h-4 w-4" />{" "}{tx("Reflection lessons")}
          </h3>
          {data.lessons.length === 0 ? (
            <p className="text-sm text-text-muted">
              {tx("No lesson yet. A lesson appears only when at least 20 resolved calls on 8 or more tickers clearly beat or trail EUNL.DE, or when a quarter of recent orders were dropped by the executor. Each one is re-checked on calls made after it was adopted.")}
            </p>
          ) : (
            <>
              <ul className="space-y-2">
                {data.lessons.filter((l) => l.active).map((lesson) => <LessonItem key={lesson.id} lesson={lesson} />)}
              </ul>
              {data.lessons.some((l) => !l.active) && (
                <details className="mt-3 text-xs text-text-muted">
                  <summary className="cursor-pointer">{fill(tx("Retired lessons ({n}): replaced by a newer lesson, aged out, from before the last reset, refuted by later calls, or without cited evidence"), { n: data.lessons.filter((l) => !l.active).length })}</summary>
                  <ul className="mt-2 space-y-2">
                    {data.lessons.filter((l) => !l.active).map((lesson) => <LessonItem key={lesson.id} lesson={lesson} />)}
                  </ul>
                </details>
              )}
            </>
          )}
        </Card>
      </div>
    </div>
  );
}

const VERDICT_LABEL: Record<string, string> = { working: "working", not_working: "not working" };
const GROUP_LABEL: Record<string, string> = {
  buys: "buy calls", sells: "sell calls", high_confidence: "60%+ confidence", low_confidence: "under 60% confidence",
  equities: "single stocks", funds: "funds", process_ticket: "minimum order", process_cash: "no cash",
  process_sell_cap: "sell cap", process_turnover: "turnover cap",
};

/** One lesson with the evidence it rests on: the group, the number of calls, and whether later calls confirmed it. */
function LessonItem({ lesson }: { lesson: EvolutionLesson }) {
  const tx = useTx();
  const { stat, verdict, n } = lesson.tags;
  return (
    <li className="rounded-md border border-border p-2.5 text-xs">
      <p className={lesson.active ? "" : "opacity-60"}>{lesson.text}</p>
      <div className="mt-1 flex flex-wrap items-center gap-1">
        {stat ? (
          <Badge variant={lesson.tags.kind === "process" ? "secondary" : verdict === "working" ? "success" : "warning"} className="text-[10px]">
            {GROUP_LABEL[stat] ?? stat.replace(/_/g, " ")} · {n ?? "?"} calls
            {lesson.tags.kind === "process" ? fill(tx(" · {n} dropped"), { n: lesson.tags.skipped ?? "?" }) : ` · ${VERDICT_LABEL[verdict ?? ""] ?? "unrated"}`}
          </Badge>
        ) : (
          <Badge variant="secondary" className="text-[10px]">{tx("no cited evidence")}</Badge>
        )}
        {lesson.tags.kind === "forecast" && lesson.tags.status && (
          <Badge variant={lesson.tags.status === "confirmed" ? "success" : "outline"} className="text-[10px]">
            {lesson.tags.status === "pending" ? tx("not yet checked on later calls") : lesson.tags.status}
            {lesson.tags.n_after ? fill(tx(" ({n_after} later calls)"), { n_after: lesson.tags.n_after }) : ""}
          </Badge>
        )}
        {lesson.strategy_role && <Badge variant="outline" className="text-[10px]">{lesson.strategy_role}</Badge>}
        {(lesson.tags.signals ?? []).map((s) => (
          <Badge key={s} variant="secondary" className="text-[10px]">{s}</Badge>
        ))}
        {lesson.tags.regime && <Badge variant="outline" className="text-[10px]">{lesson.tags.regime}</Badge>}
        {(lesson.tags.sectors ?? []).map((s) => (
          <Badge key={s} variant="outline" className="text-[10px]">{s}</Badge>
        ))}
        <span className="ml-auto text-text-muted tabular-nums">rank {formatNumber(lesson.rank, { digits: 2 })}</span>
      </div>
    </li>
  );
}
