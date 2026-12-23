import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "../../components/ui/button";
import { Link } from "react-router-dom";
import { Card } from "../../components/ui/card";
import { api, type AdvisorCycleResponse } from "../../lib/api";
import { formatMetricNumber, formatMetricPercent } from "../../components/composed/MetricTile";
import { PaperRunCard } from "../portfolio/components/PaperRunCard";
import { formatCurrency, formatDate, formatDateTime, formatNumber, formatPercent } from "../../lib/format";
import { Table } from "../../components/ui/table";
import { skippedAreTooSmall } from "./skippedAreTooSmall";
import { Badge } from "../../components/ui/badge";
import { KpiTile } from "../../components/composed/KpiTile";
import { ClampText } from "../../components/composed/ClampText";
import { useTx, fill } from "../../lib/pageText";

const ACTION_VARIANT: Record<string, "success" | "danger" | "secondary"> = {
  buy: "success",
  add: "success",
  sell: "danger",
  trim: "danger",
  exit: "danger",
  hold: "secondary",
};

const fmt = (v: number | null | undefined, digits = 3) => formatMetricNumber(v, digits, "pending");
const pct = (v: number | null | undefined) => formatMetricPercent(v, 2, "pending");

/** Run today's advisor cycle now instead of waiting for the daily job (POST /api/advisor/cycle/run, once per day). */
function RunCycleNow() {
  const tx = useTx();
  const queryClient = useQueryClient();
  const run = useMutation({
    mutationFn: () => api<{ status?: string }>("/api/advisor/cycle/run", { method: "POST" }),
    onSuccess: (res) => {
      toast.success(res?.status ? fill(tx("Cycle: {status}"), { status: res.status }) : tx("Cycle finished"));
      queryClient.invalidateQueries({ queryKey: ["advisor-cycle-latest"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });
  return (
    <Button type="button" size="sm" variant="outline" disabled={run.isPending} onClick={() => run.mutate()} title={tx("Runs today's paper cycle if it has not run yet. Paper only.")}>
      {run.isPending ? tx("Running…") : tx("Run today's cycle now")}
    </Button>
  );
}

export function AdvisorLoopTab() {
  const tx = useTx();
  const query = useQuery({
    queryKey: ["advisor-cycle-latest"],
    queryFn: () => api<AdvisorCycleResponse>("/api/advisor/cycle/latest"),
  });

  if (query.isLoading) {
    return <Card className="p-6 text-sm text-text-muted">{tx("Loading advisor loop…")}</Card>;
  }
  const data = query.data;
  if (!data || !data.portfolio_id) {
    return (
      <Card className="p-6 text-sm text-text-muted">
        {tx("No advisor cycle has run yet. The autonomous paper-trade cycle runs once per trading day; its first run seeds the paper portfolio from your real book.")}
        <div className="mt-3"><RunCycleNow /></div>
      </Card>
    );
  }

  const decision = data.decision;
  const scorecard = data.scorecard;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-text-secondary" aria-label={tx("How the loop fits together")}>
        <Link to="/discover" className="rounded-full border border-border px-2.5 py-1 hover:border-accent">{tx("Discover ideas")}</Link>
        <span aria-hidden="true">→</span>
        <span className="rounded-full bg-accent/10 px-2.5 py-1 text-accent">{tx("Daily paper trades")}</span>
        <span aria-hidden="true">→</span>
        <Link to="/advisor/evolution" className="rounded-full border border-border px-2.5 py-1 hover:border-accent">{tx("Champion vs challenger")}</Link>
        <span aria-hidden="true">→</span>
        <Link to="/graduation" className="rounded-full border border-border px-2.5 py-1 hover:border-accent">{tx("Capital ladder")}</Link>
        <RunCycleNow />
        <span className="ml-auto text-text-muted">{tx("Paper only. Your real book moves only via")}{" "}<Link to="/plan" className="text-accent hover:underline">{tx("This month")}</Link>.</span>
      </div>
      <PaperRunCard portfolioId={data.portfolio_id} invalidate={[["advisor-cycle-latest"]]} />
      <Card className="p-6">
        <h3 className="text-sm font-semibold text-text-primary mb-2">{tx("Latest cycle")}</h3>
        {decision ? (
          <div className="space-y-3">
            <p className="text-xs text-text-muted">
              {formatDateTime(decision.review_date)} ·{" "}
              status {decision.status}
              {decision.optimizer_status ? fill(tx(" · optimizer {optimizer_status}"), { optimizer_status: decision.optimizer_status }) : ""}
            </p>
            {decision.error && (
              <p className="text-xs text-danger">{fill(tx("Error: {error}"), { error: decision.error })}</p>
            )}
            {(decision.decisions?.length ?? 0) > 0 && (
              <div className="grid gap-3 md:grid-cols-2">
                {decision.decisions!.map((d) => (
                  <div key={d.ticker + d.action} className="rounded-lg border border-border p-3 space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-2">
                        <Badge variant={ACTION_VARIANT[String(d.action).toLowerCase()] ?? "secondary"} className="uppercase">{d.action}</Badge>
                        <span className="font-semibold">{d.ticker}</span>
                      </span>
                      <span className="text-xs tabular-nums text-text-muted">target {pct(d.target_weight)}</span>
                    </div>
                    <div>
                      <div className="flex justify-between text-[11px] text-text-muted" title={tx("The model's own confidence, not a probability. A calibrated probability appears once 100 issue dates have resolved.")}>
                        <span>{tx("Model confidence")}</span>
                        <span className="tabular-nums">
                          {fmt(d.confidence_raw ?? d.confidence, 2)}
                          {d.confidence_calibrated == null ? tx(" · not yet calibrated") : ` → ${fmt(d.confidence_calibrated, 2)}`}
                        </span>
                      </div>
                      <div className="mt-1 h-1.5 rounded-full bg-border/60">
                        <div
                          className="h-1.5 rounded-full bg-accent"
                          style={{ width: `${Math.round(Math.min(1, Math.max(0, d.confidence_raw ?? d.confidence ?? 0)) * 100)}%` }}
                        />
                      </div>
                    </div>
                    <ClampText text={d.thesis} className="text-xs text-text-secondary" />
                  </div>
                ))}
              </div>
            )}
            {(decision.funding_sells?.length ?? 0) > 0 && (
              <div>
                <h4 className="text-xs font-semibold text-text-primary mb-1">
                  {tx("Funding sells (optimiser, not the model)")}
                </h4>
                <ul className="text-xs text-text-secondary space-y-0.5">
                  {decision.funding_sells!.map((f, i) => (
                    <li key={i}>
                      <span className="font-medium">{f.ticker}</span> {formatCurrency(f.value, "EUR", { digits: 0 })} — {f.reason}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {(decision.skipped?.length ?? 0) > 0 && (
              <details open={!skippedAreTooSmall(decision.skipped!)}>
                <summary className="text-xs font-semibold text-warn mb-1 cursor-pointer">
                  {skippedAreTooSmall(decision.skipped!)
                    ? fill(tx("No action needed: {n} skipped orders (details)"), { n: decision.skipped!.length })
                    : tx("Not executed")}
                </summary>
                <ul className="text-xs text-text-secondary space-y-0.5">
                  {decision.skipped!.map((s, i) => (
                    <li key={i}>
                      <span className="font-medium uppercase">{s.action}</span>{" "}
                      <span className="font-medium">{s.ticker}</span>: {s.reason}
                    </li>
                  ))}
                </ul>
              </details>
            )}
            {decision.trade_flow && (
              <p className="text-xs text-text-muted">{fill(tx("Trade budget — cash {cash_before} · traded {turnover_used} of {turnover_budget} cap ({max_turnover_pct} of NAV) · min ticket {min_ticket_eur} · fees {fees_paid}"), { cash_before: formatCurrency(decision.trade_flow.cash_before, "EUR"), turnover_used: formatCurrency(decision.trade_flow.turnover_used, "EUR", { digits: 0 }), turnover_budget: formatCurrency(decision.trade_flow.turnover_budget, "EUR", { digits: 0 }), max_turnover_pct: formatPercent(decision.trade_flow.max_turnover_pct, { digits: 0 }), min_ticket_eur: formatCurrency(decision.trade_flow.min_ticket_eur, "EUR", { digits: 0 }), fees_paid: formatCurrency(decision.trade_flow.fees_paid, "EUR") })}</p>
            )}
            {(decision.blocked?.length ?? 0) > 0 && (
              <div>
                <h4 className="text-xs font-semibold text-danger mb-1">{tx("Blocked by risk gate")}</h4>
                <ul className="text-xs text-text-secondary space-y-0.5">
                  {decision.blocked!.map((b, i) => (
                    <li key={i}>
                      <span className="font-medium">{b.symbol}</span>: {b.reason}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {decision.risk_envelope && (
              <p className="text-xs text-text-muted">{fill(tx("Risk envelope — VaR95 {var_95_daily} · CVaR95 {cvar_95_daily} · MaxDD {max_drawdown}"), { var_95_daily: pct(decision.risk_envelope.var_95_daily), cvar_95_daily: pct(decision.risk_envelope.cvar_95_daily), max_drawdown: pct(decision.risk_envelope.max_drawdown) })}</p>
            )}
          </div>
        ) : (
          <p className="text-sm text-text-muted">{tx("No cycle decision recorded yet.")}</p>
        )}
      </Card>

      <Card className="p-6">
        <h3 className="text-sm font-semibold text-text-primary mb-2">{tx("Executed paper trades")}</h3>
        {data.trades.length > 0 ? (
          <div className="overflow-x-auto">
            <Table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs text-text-muted border-b border-border">
                  <th className="py-1 pr-3">{tx("Date")}</th>
                  <th className="py-1 pr-3">{tx("Ticker")}</th>
                  <th className="py-1 pr-3">{tx("Side")}</th>
                  <th className="py-1 pr-3">{tx("Qty")}</th>
                  <th className="py-1 pr-3">{tx("Price")}</th>
                  <th className="py-1 pr-3">{tx("Value")}</th>
                  <th className="py-1 pr-3">{tx("Fee")}</th>
                  <th className="py-1">{tx("Rationale")}</th>
                </tr>
              </thead>
              <tbody>
                {data.trades.map((t) => (
                  <tr key={t.id} className="border-b border-border/50 align-top">
                    <td className="py-1.5 pr-3 whitespace-nowrap">
                      {formatDate(t.executed_at)}
                    </td>
                    <td className="py-1.5 pr-3 font-medium">{t.ticker}</td>
                    <td className="py-1.5 pr-3 uppercase">{t.side}</td>
                    <td className="py-1.5 pr-3">{formatNumber(t.quantity, { digits: 4 })}</td>
                    <td className="py-1.5 pr-3">{formatNumber(t.price, { digits: 2 })}</td>
                    <td className="py-1.5 pr-3">{formatNumber(t.value, { digits: 2 })}</td>
                    <td className="py-1.5 pr-3 text-text-secondary">{t.fee ? formatNumber(t.fee, { digits: 2 }) : "—"}</td>
                    <td className="py-1.5 text-text-secondary max-w-sm"><ClampText text={t.rationale} /></td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        ) : (
          <p className="text-sm text-text-muted">{tx("No trades executed yet.")}</p>
        )}
      </Card>

      <Card className="p-6">
        <h3 className="text-sm font-semibold text-text-primary mb-3">{tx("Scorecard")}</h3>
        {scorecard ? (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <KpiTile label={tx("Sharpe (paper sleeve)")} value={
                  scorecard.risk_adjusted_return.sharpe_se != null
                    ? `${fmt(scorecard.risk_adjusted_return.sharpe, 2)} ± ${fmt(scorecard.risk_adjusted_return.sharpe_se, 2)}`
                    : fmt(scorecard.risk_adjusted_return.sharpe, 2)
                }
              />
              <KpiTile label={tx("Sortino")} value={fmt(scorecard.risk_adjusted_return.sortino, 2)} />
              <KpiTile label={tx("Calmar")} value={fmt(scorecard.risk_adjusted_return.calmar, 2)} />
              <KpiTile label={tx("Max drawdown")} value={pct(scorecard.downside_discipline.max_drawdown)} />
              <KpiTile label="CVaR 95" value={pct(scorecard.downside_discipline.cvar_95)} />
              <KpiTile label={tx("Brier (calibration)")} value={fmt(scorecard.calibration.brier_avg, 3)} />
              <KpiTile label={tx("Log-loss")} value={fmt(scorecard.calibration.log_loss_avg, 3)} />
              <KpiTile label={tx("MZ slope / R²")} value={`${fmt(scorecard.magnitude_accuracy.mz_slope, 2)} / ${fmt(scorecard.magnitude_accuracy.mz_r2, 2)}`} />
            </div>
            {scorecard.risk_adjusted_return.sharpe_ci_spans_zero === true && (
              <p className="text-xs text-warn">{fill(tx("Sharpe ± {sharpe_se} cannot be told apart from zero yet ({n} NAV returns). Do not rank on it."), { sharpe_se: fmt(scorecard.risk_adjusted_return.sharpe_se, 2), n: scorecard.risk_adjusted_return.n_nav_returns ?? "few" })}</p>
            )}
            <p className="text-xs text-text-muted">{fill(tx("Window {window_start} → {window_end} · {n_resolved}/{n_predictions} predictions matured. Ratios need 30 daily NAV returns, tail risk 60, calibration 21 trading days of matured predictions."), { window_start: scorecard.window_start, window_end: scorecard.window_end, n_resolved: scorecard.n_resolved, n_predictions: scorecard.n_predictions })}</p>
          </div>
        ) : (
          <p className="text-sm text-text-muted">
            {tx("Scorecard pending. Ratios start at 30 daily NAV returns, tail risk at 60, calibration once predictions mature (21 trading days).")}
          </p>
        )}
      </Card>
    </div>
  );
}
