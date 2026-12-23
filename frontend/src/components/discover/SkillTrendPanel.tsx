import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { LineChart } from "../charts/LineChart";
import { Card, CardContent, CardHeader, CardTitle } from "../ui/card";
import { Skeleton } from "../ui/skeleton";
import { formatDate, formatNumber, formatPercent } from "../../lib/format";
import { getSkillSummary, getSkillTrend, type DiscoverySkillSnapshot, type DiscoverySkillSummary } from "../../lib/api";
import { hitRateSample, icSample, TOO_EARLY, type WindowInfo } from "../../lib/sampleSize";
import { useTx, fill, trNow } from "../../lib/pageText";

function buildTimeSeries(
  data: DiscoverySkillSnapshot[],
  accessor: (s: DiscoverySkillSnapshot) => number | null,
): [number, number][] {
  return data
    .filter((s) => s.snapshot_at && accessor(s) !== null)
    .map((s) => [new Date(s.snapshot_at!).getTime(), accessor(s) as number] as [number, number])
    .sort((a, b) => a[0] - b[0]);
}

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="min-w-0">
      <p className="text-xs text-text-secondary">{label}</p>
      <p className="font-display text-lg font-semibold tabular-nums text-text-primary">{value}</p>
      {note && <p className="text-xs text-text-muted">{note}</p>}
    </div>
  );
}

/** The headline numbers: judged per date and against the passive core. */
function SkillSummaryRow({ summary }: { summary: DiscoverySkillSummary }) {
  const tx = useTx();
  // Below the minimum sample a number reads as information and is noise.
  // Predictions are judged over about a month, so weekly dates overlap: the
  // backend also counts independent months and clusters the interval.
  const win: WindowInfo | undefined =
    summary.independent_windows != null && summary.min_independent_windows != null
      ? {
          windows: summary.independent_windows,
          min: summary.min_independent_windows,
          ciHalfWidth: summary.hit_rate_ci_half_width,
        }
      : undefined;
  const hits = hitRateSample(summary.resolved, win);
  const ics = icSample(summary.ic_dates, win);
  // Below the minimum the number is still shown, marked preliminary, with how far the record is
  // (a bare "Too early" told nothing and hid the data).
  const ic =
    summary.mean_rank_ic == null
      ? ics.enough ? "—" : trNow(TOO_EARLY)
      : `${formatNumber(summary.mean_rank_ic, { digits: 3 })}${ics.enough && summary.ic_t_stat != null ? ` (t ${formatNumber(summary.ic_t_stat, { digits: 1 })})` : ""}${ics.enough ? "" : " · preliminary"}`;
  const pre = (v: string) => (hits.enough ? v : `${v} · preliminary`);
  return (
    <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
      <Stat
        label={fill(tx("Beat {benchmark}"), { benchmark: summary.benchmark })}
        value={summary.hit_rate == null ? (hits.enough ? "—" : trNow(TOO_EARLY)) : pre(formatPercent(summary.hit_rate, { decimals: 0 }))}
        note={hits.note}
      />
      <Stat
        label={fill(tx("Average vs {benchmark}"), { benchmark: summary.benchmark })}
        value={summary.mean_excess_return == null ? (hits.enough ? "—" : trNow(TOO_EARLY)) : pre(formatPercent(summary.mean_excess_return, { decimals: 1 }))}
        note={tx("per prediction, in EUR")}
      />
      <Stat
        label={tx("Rank IC")}
        value={ic}
        note={`${ics.note}${ics.enough ? ` ${fill(tx("with ≥ {n} names"), { n: summary.min_ic_names })}` : ""}`}
      />
      <Stat
        label={tx("Pending")}
        value={String(summary.pending)}
        note={summary.next_resolve_at ? fill(tx("next resolves {next_resolve_at}"), { next_resolve_at: formatDate(summary.next_resolve_at) }) : undefined}
      />
    </div>
  );
}

function OpenCalls({ summary }: { summary: DiscoverySkillSummary }) {
  const tx = useTx();
  const calls = summary.open_calls ?? [];
  if (calls.length === 0) return null;
  return (
    <div className="space-y-2">
      <p className="text-xs font-medium text-text-secondary uppercase tracking-wide">{fill(tx("Open calls · {pending} waiting"), { pending: summary.pending })}</p>
      <div className="divide-y divide-border rounded-md border border-border">
        {calls.map((c) => (
          <div key={`${c.symbol}-${c.predicted_at}`} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
            <Link to={`/research/stocks/${encodeURIComponent(c.symbol)}`} className="tap-target font-medium text-text-primary hover:underline">
              {c.symbol}
            </Link>
            <span className="text-xs text-text-muted">resolves {formatDate(c.resolve_at)}</span>
            <span className={`tabular-nums ${c.move == null ? "text-text-muted" : c.move >= 0 ? "text-success" : "text-danger"}`}>
              {c.move == null ? "—" : formatPercent(c.move, { decimals: 1 })}
            </span>
          </div>
        ))}
      </div>
      <p className="text-xs text-text-muted">{fill(tx("Price move since the call, in the listing's currency. The score is judged against {benchmark} in EUR when the month ends."), { benchmark: summary.benchmark })}</p>
    </div>
  );
}

function LoadingSkeleton() {
  return (
    <Card className="p-6 space-y-4">
      <Skeleton className="h-5 w-36" />
      <Skeleton className="h-[200px] w-full rounded-md" />
      <Skeleton className="h-[200px] w-full rounded-md" />
    </Card>
  );
}

export function SkillTrendPanel() {
  const tx = useTx();
  const { data, isLoading, error } = useQuery({
    queryKey: ["discover-skill-trend"],
    queryFn: getSkillTrend,
  });
  const { data: summary } = useQuery({
    queryKey: ["discover-skill-summary"],
    queryFn: getSkillSummary,
  });

  if (isLoading) return <LoadingSkeleton />;

  if (error) {
    return (
      <Card className="p-6">
        <p className="text-sm text-danger">{tx("Failed to load prediction skill data.")}</p>
      </Card>
    );
  }

  const snapshots = data ?? [];

  if (snapshots.length === 0) {
    return (
      <Card className="p-6 space-y-5">
        <CardHeader className="p-0">
          <CardTitle as="h2" className="text-sm font-semibold">{tx("Prediction Skill")}</CardTitle>
        </CardHeader>
        <CardContent className="p-0 space-y-5">
          {summary && summary.pending + summary.resolved > 0 ? (
            <>
              <SkillSummaryRow summary={summary} />
              <OpenCalls summary={summary} />
            </>
          ) : (
            <p className="text-sm text-text-muted">{tx("No calls yet. Run a discovery funnel; each shortlist pick is scored a month later.")}</p>
          )}
        </CardContent>
      </Card>
    );
  }

  const icData = buildTimeSeries(snapshots, (s) => s.rank_ic);
  const hitData = buildTimeSeries(snapshots, (s) => s.hit_rate);

  const icTimes = icData.map((d) => d[0]);
  const hitTimes = hitData.map((d) => d[0]);
  const allTimes = [...icTimes, ...hitTimes].sort((a, b) => a - b);

  const icRefLine =
    icData.length >= 2
      ? { name: "Zero baseline", data: [[allTimes[0], 0], [allTimes[allTimes.length - 1], 0]] as [number, number][], color: "#6b7280" }
      : null;

  const hitRefLine =
    hitData.length >= 2
      ? { name: "Chance baseline", data: [[allTimes[0], 0.5], [allTimes[allTimes.length - 1], 0.5]] as [number, number][], color: "#6b7280" }
      : null;

  return (
    <Card className="p-6 space-y-6">
      <CardHeader className="p-0">
        <CardTitle as="h2" className="text-sm font-semibold">{tx("Prediction Skill")}</CardTitle>
      </CardHeader>
      <CardContent className="p-0 space-y-5">
        {summary && <SkillSummaryRow summary={summary} />}
        {summary && <OpenCalls summary={summary} />}
        <div className="space-y-2">
          <p className="text-xs font-medium text-text-secondary uppercase tracking-wide">{tx("Rank IC per prediction date")}</p>
          <LineChart
            series={[
              { name: "Rank IC", data: icData, color: "#38a8ff" },
              ...(icRefLine ? [icRefLine] : []),
            ]}
            xType="time"
            yFormat={(v: number) => formatNumber(v, { digits: 2 })}
            area
            height={220}
            ariaLabel={tx("Rank IC over time")}
          />
        </div>
        <div className="space-y-2">
          <p className="text-xs font-medium text-text-secondary uppercase tracking-wide">
            {tx("Hit rate: beat")}{" "}{summary?.benchmark ?? tx("the benchmark")}
          </p>
          <LineChart
            series={[
              { name: "Hit Rate", data: hitData, color: "#3b82f6" },
              ...(hitRefLine ? [hitRefLine] : []),
            ]}
            xType="time"
            yFormat={(v: number) => formatPercent(v, { digits: 0 })}
            tooltipFormat={(v: number) => formatPercent(v, { digits: 1 })}
            area
            height={220}
            ariaLabel={tx("Share of predictions that beat the benchmark over time")}
          />
        </div>
      </CardContent>
    </Card>
  );
}
