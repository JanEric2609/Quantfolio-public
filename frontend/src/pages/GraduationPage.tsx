import { formatDateTime, formatNumber, formatPercent } from "../lib/format";
import { useEffect, useState } from "react";
import {
  GraduationCap,
  CheckCircle2,
  XCircle,
  Lock,
  Sparkles,
  RefreshCw,
  AlertTriangle,
  ShieldCheck,
} from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../components/ui/card";
import { Badge } from "../components/ui/badge";
import { Button } from "../components/ui/button";
import { Progress } from "../components/ui/progress";
import { Disclosure } from "../components/composed/Disclosure";
import { ClampText } from "../components/composed/ClampText";
import { LegacyHistory } from "../components/graduation/LegacyHistory";
import { LadderCards } from "../components/graduation/LadderCards";
import { LearningSleeveCard } from "../components/graduation/LearningSleeveCard";
import { toast } from "sonner";
import { Link } from "react-router-dom";
import {
  api,
  getGraduationStatus,
  generateGraduatedRecommendations,
  getLadderState,
  type GraduationStatus,
  type GraduationTransition,
  type LadderState,
  type GraduatedRecommendation,
} from "../lib/api";
import { useTx, fill } from "../lib/pageText";

const METRIC_LABELS: Record<string, string> = {
  dsr: "Deflated Sharpe",
  psr: "Probabilistic Sharpe",
  sharpe: "Sharpe (ann.)",
  sortino: "Sortino (ann.)",
  max_drawdown: "Max drawdown",
  min_track_record_length: "Min. track length (days)",
  observations: "Observations",
  n_trials: "Strategies (trials)",
  pbo: "Backtest overfitting (PBO)",
  competition_win_rate: "Competition win rate",
  paper_total_return: "Paper return",
  real_total_return: "Real return",
};

/**
 * Formats a metric value for display.
 *
 * @param key - The metric key; determines whether the value is treated as a percentage or formatted as a number
 * @param value - The metric value to format
 * @returns The formatted string, with null/undefined as "—", strings unchanged, percentage keys multiplied by 100 with one decimal place and "%", and other numbers as integers or two decimal places
 */
function fmtMetric(key: string, value: number | string | null): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") return value;
  if (["dsr", "psr", "max_drawdown", "pbo", "competition_win_rate", "paper_total_return", "real_total_return"].includes(key)) {
    return formatPercent(value, { digits: 1 });
  }
  return Number.isInteger(value) ? String(value) : formatNumber(value, { digits: 2 });
}

/**
 * Displays LLM graduation status and track-record metrics, and enables real-portfolio recommendation generation.
 */
export function GraduationPage() {
  const tx = useTx();
  const [status, setStatus] = useState<GraduationStatus | null>(null);
  const [transitions, setTransitions] = useState<GraduationTransition[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);
  const [recs, setRecs] = useState<GraduatedRecommendation[] | null>(null);
  const [ladder, setLadder] = useState<LadderState | null>(null);

  function load() {
    setLoading(true);
    setError(null);
    getGraduationStatus()
      .then(setStatus)
      .catch((e) => setError(e instanceof Error ? e.message : tx("Failed to load graduation status")))
      .finally(() => setLoading(false));
    getLadderState()
      .then(setLadder)
      .catch(() => setLadder(null));
    api<GraduationTransition[]>("/api/graduation/transitions")
      .then(setTransitions)
      .catch(() => setTransitions([]));
  }

  useEffect(load, []);

  async function generate() {
    setGenerating(true);
    try {
      const res = await generateGraduatedRecommendations();
      setRecs(res.recommendations);
      toast.success(fill(tx("Generated {n} recommendation(s)."), { n: res.recommendations.length }));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : tx("Could not generate recommendations"));
    } finally {
      setGenerating(false);
    }
  }

  if (loading) {
    return <div className="p-6 text-text-secondary">{tx("Loading graduation status…")}</div>;
  }
  if (error || !status) {
    return (
      <div className="p-6">
        <div className="flex items-center gap-2 text-danger">
          <AlertTriangle className="h-4 w-4" /> {error ?? tx("No data")}
        </div>
        <Button variant="outline" className="mt-3" onClick={load}>
          <RefreshCw className="h-4 w-4 mr-2" />{" "}{tx("Retry")}
        </Button>
      </div>
    );
  }

  const pct = Math.round(status.overall_progress * 100);

  return (
    <div className="p-6 space-y-6 max-w-4xl">
      {/* Header */}
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold flex items-center gap-2">
            <GraduationCap className="h-5 w-5" />{" "}{tx("Capital ladder")}
          </h1>
          <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs" aria-label={tx("Ladder steps")}>
            {["Paper", "Tuition", "10 %", "15 %"].map((step, i) => (
              <span key={step} className="flex items-center gap-1.5">
                {i > 0 && <span aria-hidden="true" className="text-text-muted">→</span>}
                <span className="rounded-full border border-border px-2.5 py-0.5">{tx(step)}</span>
              </span>
            ))}
            <span className="ml-1 text-text-muted">{tx("of your book for stock picks. Advisory only.")}</span>
          </div>
          <Disclosure className="mt-3 max-w-2xl" title={tx("How the ladder works")}>
            <p className="text-xs text-text-secondary">
              {tx("The LLM advisor and the rules control (Mandate B) climb as their paper record against MSCI World builds evidence. Evidence of harm, or a drawdown beyond the band, sends a candidate back to paper. The monthly plan sets the satellite weight from it. Never auto-traded.")}
            </p>
          </Disclosure>
        </div>
        <Badge variant={status.graduated ? "default" : "secondary"} className="shrink-0">
          {status.graduated ? tx("Earned or above") : tx("Below Earned")}
        </Badge>
      </div>

      {ladder ? (
        <LadderCards state={ladder} />
      ) : (
        <Card className="p-5 text-sm text-text-muted">{tx("Capital ladder unavailable.")}</Card>
      )}

      <LearningSleeveCard />

      {/* Passive core (ADR 0015 silent-period default) */}
      {!status.graduated && status.passive_core && (
        <Card className="border-accent/50">
          <CardContent className="pt-4 flex items-start gap-3">
            <ShieldCheck className="h-5 w-5 text-accent shrink-0 mt-0.5" />
            <div className="text-sm">
              <span className="font-medium">{tx("Passive core in effect:")}{" "}</span>
              {status.passive_core.message}{" "}
              <Link to="/evidence" className="text-accent underline">
                {tx("See evidence")}
              </Link>
              .
            </div>
          </CardContent>
        </Card>
      )}

      {/* Switch state */}
      {status.state && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">{tx("Graduation switch")}</CardTitle>
            <CardDescription>
              {status.state.graduated
                ? fill(tx("Graduated since {since} — the "), { since: formatDateTime(status.state.since) })
                : tx("Off — the ")}
              <Link to="/advisor/divergence" className="text-accent underline">
                {tx("what-would-change diff")}
              </Link>{" "}
              {status.state.graduated
                ? tx("is shown for research only: the LLM loop stays paper-only, and only the This month plan sets weights for your real book.")
                : tx("renders as a read-only preview; no recommendations are surfaced.")}
            </CardDescription>
          </CardHeader>
          {(status.state.last_transition_at || transitions.length > 0) && (
            <CardContent className="space-y-2">
              {status.state.last_reason && (
                <p className="text-xs text-text-secondary">{fill(tx("Last transition {n}: {last_reason}"), { n: status.state.last_transition_at
                    ? formatDateTime(status.state.last_transition_at)
                    : "—", last_reason: status.state.last_reason })}</p>
              )}
              {transitions.length > 0 && (
                <div>
                  <div className="text-[11px] uppercase tracking-wide text-text-secondary mb-1">
                    {tx("History")}
                  </div>
                  <ul className="space-y-1">
                    {transitions.map((t) => (
                      <li key={t.id} className="text-xs flex items-start gap-2">
                        <Badge
                          variant={t.to_graduated ? "default" : "secondary"}
                          className="text-[10px] shrink-0"
                        >
                          {t.criteria?.ladder ? "ladder" : t.to_graduated ? "graduated" : "de-graduated"}
                        </Badge>
                        <span className="text-text-secondary">
                          {formatDateTime(t.created_at)} — {t.reason}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </CardContent>
          )}
        </Card>
      )}

      <Disclosure
        title={tx("Old graduation criteria and track-record metrics")}
        summary={fill(tx("Display only since the capital ladder replaced them. {pct}% met."), { pct })}
      >
        <div className="space-y-4">
          <Progress value={pct} />
          {status.criteria.map((c) => (
            <div key={c.key} className="space-y-1">
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  {c.passed ? (
                    <CheckCircle2 className="h-4 w-4 text-success" />
                  ) : (
                    <XCircle className="h-4 w-4 text-text-secondary" />
                  )}
                  <span className="text-sm font-medium">{c.label}</span>
                </div>
                <span className="text-xs text-text-secondary">{Math.round(c.progress * 100)}%</span>
              </div>
              <Progress value={Math.round(c.progress * 100)} />
              <p className="text-xs text-text-secondary">{c.detail}</p>
            </div>
          ))}
          <LegacyHistory />
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
            {Object.entries(METRIC_LABELS).map(([key, label]) => (
              <div key={key} className="rounded-md border border-border p-2">
                <div className="text-[11px] uppercase tracking-wide text-text-secondary">{label}</div>
                <div className="text-sm font-semibold">{fmtMetric(key, status.metrics[key] ?? null)}</div>
              </div>
            ))}
          </div>
        </div>
      </Disclosure>

      {/* Action */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base flex items-center gap-2">
            <Sparkles className="h-4 w-4" />{" "}{tx("Real-portfolio recommendations")}
          </CardTitle>
          <CardDescription>
            {status.recommendations_unlocked
              ? tx("Unlocked. Recommendations appear on the Dossiers page for manual action.")
              : tx("Locked until a candidate reaches Earned on the capital ladder.")}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Button onClick={generate} disabled={!status.recommendations_unlocked || generating}>
            {status.recommendations_unlocked ? (
              <Sparkles className="h-4 w-4 mr-2" />
            ) : (
              <Lock className="h-4 w-4 mr-2" />
            )}
            {generating ? tx("Generating…") : tx("Generate recommendations")}
          </Button>

          {recs && recs.length > 0 && (
            <div className="mt-4 space-y-2">
              {recs.map((r, i) => (
                <div key={i} className="rounded-md border border-border p-3">
                  <div className="flex items-center gap-2">
                    <Badge variant="outline">{r.action}</Badge>
                    <span className="font-medium">{r.ticker}</span>
                    <span className="text-xs text-text-secondary">conf: {r.confidence}</span>
                  </div>
                  <ClampText text={r.thesis} className="text-sm mt-1" />
                </div>
              ))}
            </div>
          )}

          <p className="text-[11px] text-text-secondary mt-4">
            {tx("Estimate · not tax advice · not financial advice. Broker statements are the source of truth.")}
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
