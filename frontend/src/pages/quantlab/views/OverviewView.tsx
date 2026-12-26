import { useTx, fill } from "../../../lib/pageText";
import { formatCurrency, formatDate, formatNumber } from "../../../lib/format";
import { fxNote } from "./fxNote";
import { useState } from "react";
import { useInFamily } from "../../../lib/useInFamily";
import { useQueryClient } from "@tanstack/react-query";
import { useBackfillJob } from "../hooks/useBackfillJob";
import { AreaChart } from "../../../components/charts/AreaChart";
import { DonutChart } from "../../../components/charts/DonutChart";
import { LineChart } from "../../../components/charts/LineChart";
import { Skeleton } from "../../../components/ui/skeleton";
import { EmptyState } from "../../../components/shared/EmptyState";
import { useQuantSummary } from "../hooks/useQuantSummary";
import { SummaryStrip } from "../components/SummaryStrip";
import type { MetricItem } from "../components/SummaryStrip";
import { BarChart3, XCircle } from "lucide-react";
import { formatMetricPercent } from "../../../components/composed/MetricTile";
import { useBookPerformance } from "../hooks/useBookPerformance";

const pct = (value: number | null | undefined) => formatMetricPercent(value, 2, "-");

/**
 * The book's own return: a time-weighted unit value from the daily position
 * snapshots of every broker (book_performance.py), its money-weighted return
 * and the benchmark rebased to the same start. It replaces the old curve of
 * today's weights applied to two years of prices, in which every purchase
 * counted as return.
 */
export function OverviewView() {
  const tx = useTx();
  const summary = useQuantSummary();
  // A member has no price backfill and no Control Center.
  const inFamily = useInFamily();
  const book = useBookPerformance();
  const [logScale, setLogScale] = useState(false);
  const qc = useQueryClient();
  const backfill = useBackfillJob(() =>
    qc.invalidateQueries({ queryKey: ["quant", "portfolio", "summary"] })
  );

  if (summary.isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-72 w-full" />
        <div className="grid grid-cols-1 gap-3 xl:grid-cols-[1.4fr_1fr]">
          <Skeleton className="h-56 w-full" />
          <Skeleton className="h-56 w-full" />
        </div>
      </div>
    );
  }

  if (summary.error) {
    return (
      <EmptyState
        icon={XCircle}
        title={tx("Failed to load portfolio summary")}
        description={
          summary.error instanceof Error
            ? summary.error.message
            : tx("An unexpected error occurred.")
        }
      />
    );
  }

  if (!summary.data?.available) {
    const diagnostics = summary.data?.diagnostics;
    const emptyLines: string[] = [];
    emptyLines.push(
      summary.data?.message ?? "Add holdings with price history to activate QuantLab."
    );
    const priced = diagnostics?.priced_assets?.length ?? 0;
    const considered = priced + (diagnostics?.missing_history?.length ?? 0);
    if (considered > 0) {
      emptyLines.push(fill(tx("{n} of {total} holdings have price history."), { n: priced, total: considered }));
    }
    if (diagnostics?.missing_history?.length) {
      emptyLines.push(fill(tx("Missing history for: {names}."), { names: diagnostics.missing_history.join(", ") }));
    }
    if (!inFamily && diagnostics?.dkb_positions_without_symbol_mapping) {
      emptyLines.push(
        `${diagnostics.dkb_positions_without_symbol_mapping} synced positions have no symbol mapping — add an ISIN→ticker override in Control Center.`
      );
    }
    if (
      backfill.job &&
      (backfill.job.status === "succeeded" || backfill.job.status === "failed")
    ) {
      const j = backfill.job;
      emptyLines.push(
        `Last backfill: ${j.succeeded ?? 0}/${j.total ?? 0} succeeded${
          j.failed ? `, ${j.failed} failed` : ""
        }.`
      );
    }
    if (backfill.error) {
      emptyLines.push(`Backfill error: ${backfill.error}`);
    }
    const emptyDescription = emptyLines.join(" ");

    return (
      <EmptyState
        icon={BarChart3}
        title={tx("No portfolio data available")}
        description={emptyDescription}
        actionLabel={
          inFamily ? undefined : backfill.isRunning ? tx("Backfilling...") : tx("Backfill prices now")
        }
        onAction={inFamily ? undefined : () => backfill.start()}
      />
    );
  }

  const perf = book.data;
  const series = perf?.available ? perf.series : [];
  const unit = series.map((p) => [p.date, p.unit_value] as [string, number]);
  const bench = series
    .filter((p) => p.benchmark != null)
    .map((p) => [p.date, p.benchmark as number] as [string, number]);
  const mix = series
    .filter((p) => p.simple_mix != null)
    .map((p) => [p.date, p.simple_mix as number] as [string, number]);
  const ucits = series
    .filter((p) => p.ucits_mix != null)
    .map((p) => [p.date, p.ucits_mix as number] as [string, number]);
  const calm = series
    .filter((p) => p.calm_mix != null)
    .map((p) => [p.date, p.calm_mix as number] as [string, number]);
  let peak = 0;
  const drawdown = series.map((p) => {
    peak = Math.max(peak, p.unit_value);
    return [p.date, peak > 0 ? p.unit_value / peak - 1 : 0] as [string, number];
  });
  const maxDd = drawdown.reduce((m, [, v]) => Math.min(m, v), 0);
  const days = perf?.days ?? 0;
  const yearly = days >= 365;
  const periodHint = perf?.available ? `${formatDate(perf.start)} – ${formatDate(perf.end)}${yearly ? ", a year" : ""}` : undefined;

  const metrics: MetricItem[] = [
    {
      label: yearly ? tx("Return a year (TWR)") : tx("Return (TWR)"),
      value: pct(yearly ? perf?.twr_annualised : perf?.twr),
      hint: perf?.available ? (yearly ? tx("time-weighted, annualised") : fill(tx("since {start}, not annualised"), { start: formatDate(perf.start) })) : undefined,
    },
    {
      label: yearly ? tx("Money-weighted a year") : tx("Money-weighted (IRR)"),
      value: pct(yearly ? perf?.irr_annualised : perf?.irr_period),
      hint: perf?.available ? tx("what your own deposits earned, timing included") : undefined,
    },
    {
      label: `${perf?.benchmark ?? "Benchmark"} (EUR)`,
      value: pct(yearly ? perf?.benchmark_annualised : perf?.benchmark_return),
      hint: periodHint,
    },
    ...(perf?.simple_mix_return != null
      ? [{
          label: tx("Simple mix (EUR)"),
          value: pct(yearly ? perf.simple_mix_annualised : perf.simple_mix_return),
          hint: fill(tx("a third each in US stocks, bonds and gold, the bar a plan should beat{fx_usd}"), { fx_usd: fxNote(perf.fx_usd) }),
        }]
      : []),
    ...(perf?.ucits_mix_return != null
      ? [{
          label: tx("World, bonds, gold"),
          value: pct(perf.ucits_mix_return),
          hint: `${tx("Since the start")}; ${tx("calmer version")} ${pct(perf.calm_mix_return)}. ${tx("Its bonds are hedged to euros, so the dollar does not move them.")}${perf.ucits_mix_as_of ? ` ${tx("Prices to")} ${formatDate(perf.ucits_mix_as_of)}.` : ""}`,
        }]
      : []),
    { label: tx("Max drawdown"), value: series.length ? pct(maxDd) : "-", hint: perf?.start ? `${tx("Your real book, deposits excluded, since")} ${formatDate(perf.start)}. ${tx("Portfolio > Risk instead measures today's holdings over up to a year.")}` : undefined, metricKey: "max_drawdown", metricValue: series.length ? maxDd : undefined },
    {
      label: tx("Money put in"),
      value: perf?.available ? formatCurrency((perf.value_start_eur ?? 0) + (perf.net_contributions_eur ?? 0), "EUR") : "-",
      hint: perf?.available
        ? fill(tx("{n} at the start plus {n2} added since; worth {n3} now"), { n: formatCurrency(perf.value_start_eur ?? 0, "EUR"), n2: formatCurrency(perf.net_contributions_eur ?? 0, "EUR"), n3: formatCurrency(perf.value_end_eur ?? 0, "EUR") })
        : undefined,
    },
  ];

  return (
    <div className="space-y-0">
      <SummaryStrip metrics={metrics} />

      <div className="space-y-4 pt-4">
        {summary.data?.available && summary.data?.diagnostics?.partial_data && (
          <div className="rounded-md border border-warn/30 bg-warn/10 p-3 text-xs text-warn">
            {tx("Some holdings have no price history:")}{" "}{summary.data.diagnostics?.missing_history?.join(", ")}.
          </div>
        )}
        {perf?.available && (perf.unpriced?.length ?? 0) > 0 && (
          <div className="rounded-md border border-warn/30 bg-warn/10 p-3 text-xs text-warn">{fill(tx("No price for {n}; left out of the return."), { n: perf.unpriced!.join(", ") })}</div>
        )}
        <section className="rounded-xl bg-surface p-4">
          <div className="mb-2 flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-text-primary">{tx("Your book, time-weighted (start = 100)")}</h2>
              <p className="text-[11px] text-text-muted">
                {inFamily
                  ? tx("In EUR. Purchases and sales are money in or out, never return; the benchmark is rebased to the same start.")
                  : tx("DKB, Scalable and Trading 212 together, in EUR. Purchases and sales are money in or out, never return; the benchmark is rebased to the same start.")}
              </p>
            </div>
            <div className="flex rounded border border-line p-0.5">
              {[
                { label: tx("Linear"), value: false },
                { label: tx("Log"), value: true },
              ].map((opt) => (
                <button
                  key={opt.label}
                  onClick={() => setLogScale(opt.value)}
                  className="rounded px-2 py-0.5 text-[10px] uppercase transition-colors"
                  style={{
                    background: logScale === opt.value ? "rgb(var(--c-surface-2))" : undefined,
                    color: logScale === opt.value ? "rgb(var(--c-accent))" : "rgb(var(--c-text-muted))",
                  }}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
          {perf && !perf.available ? (
            <p className="py-8 text-center text-sm text-text-secondary">{perf.reason}</p>
          ) : (
            <LineChart
              ariaLabel={tx("Time-weighted unit value of the book against the benchmark and the simple three-asset mix")}
              className="h-72"
              series={[
                { name: tx("Your book"), data: unit },
                ...(bench.length ? [{ name: `${perf?.benchmark ?? "Benchmark"} (EUR)`, data: bench, color: "#94a3b8" }] : []),
                ...(mix.length ? [{ name: "Simple mix: SPY, AGG, GLD (EUR)", data: mix, color: "#d97706" }] : []),
                ...(ucits.length ? [{ name: tx("World, bonds, gold"), data: ucits, color: "#059669" }] : []),
                ...(calm.length ? [{ name: tx("Calmer version"), data: calm, color: "#7c3aed" }] : []),
              ]}
              yLog={logScale}
              yName={logScale ? tx("Unit value (log scale)") : tx("Unit value")}
              yFormat={(v) => formatNumber(v, { digits: 0 })}
            />
          )}
        </section>

        <div className="grid grid-cols-1 gap-3 xl:grid-cols-[1.4fr_1fr]">
          <section className="rounded-xl bg-surface p-4">
            <h2 className="mb-2 text-sm font-semibold text-text-primary">{tx("Drawdown from the previous high")}</h2>
            <AreaChart
              ariaLabel={tx("Drawdown of the book's unit value")}
              tone="danger"
              className="h-56"
              series={[{ name: "Drawdown", data: drawdown }]}
              yFormat={(v) => `${Math.round(v * 100)} %`}
            />
          </section>
          <section className="rounded-xl bg-surface p-4">
            <h2 className="mb-2 text-sm font-semibold text-text-primary">{tx("Allocation (EUR)")}</h2>
            <DonutChart
              ariaLabel={tx("Portfolio allocation")}
              className="h-56"
              slices={Object.entries(summary.data?.weights ?? {}).map(([name, value]) => ({ name, value: Number(value) }))}
            />
          </section>
        </div>

        <div className="rounded-md p-3 text-xs text-text-secondary bg-surface">
          {perf?.available
            ? fill(tx("{method} {days} days from the first position snapshot. Returns over less than a year are not annualised."), { method: perf.method ?? "", days: perf.days ?? 0 })
            : tx("The book's return starts with its first position snapshot, taken after every sync.")}
        </div>
      </div>
    </div>
  );
}
