import { Link } from "react-router-dom";
import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, CalendarCheck, Inbox, PieChart } from "lucide-react";
import { AttentionList } from "../components/composed/AttentionList";
import { CrashGuardBanner } from "../components/composed/CrashGuardBanner";
import { PageHeader } from "../components/composed/PageHeader";
import { DkbSyncButton } from "../components/portfolio/DkbSyncButton";
import { ScalableSyncButton } from "../components/portfolio/ScalableSync";
import { Trading212SyncButton } from "../components/portfolio/Trading212Sync";
import { Badge } from "../components/ui/badge";
import { Button } from "../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../components/ui/card";
import { LineChart } from "../components/charts/LineChart";
import { DeltaText } from "../components/composed/DeltaText";
import { Progress } from "../components/ui/progress";
import { ToggleGroup, ToggleGroupItem } from "../components/ui/toggle-group";
import { type PortfolioRange, usePortfolioHistory } from "../hooks/usePortfolioHistory";
import { CHART_RANGES } from "../lib/chartRange";
import { Skeleton } from "../components/ui/skeleton";
import { useNotifications, usePendingRecommendations } from "../hooks/useDecideItems";
import { api, getMonthlyPlan, getSettings, type WealthSummary } from "../lib/api";
import { formatCurrency, formatDate, formatMonth, formatSignedDelta } from "../lib/format";
import { timeAgo } from "../lib/relativeTime";
import { useAttention } from "./settings/lib/schema";
import { useBookPerformance } from "./quantlab/hooks/useBookPerformance";
import type { BookXray } from "./portfolio/components/risk/XrayCard";
import { useDividendCalendar } from "./portfolio/components/DividendCard";
import { useTradeJournal } from "./portfolio/components/TradeJournalCard";
import { SpotlightCard } from "./home/SpotlightCard";
import { fill, useTx } from "../lib/pageText";
import { useUiStore } from "../lib/store";

const NEEDS_YOU_SHOWN = 5;
const DKB_STALE_HOURS = 24;
// Same default as the worker's Scalable sync job (scalable_sync_hours).
const DEFAULT_SCALABLE_SYNC_HOURS = 6;

/** Old, or never synced. A broker with a failing sync shows up as a problem and is handled by the caller. */
function isStale(lastSynced: string | null, maxHours: number): boolean {
  if (!lastSynced) return true;
  const synced = new Date(lastSynced).getTime();
  return Number.isNaN(synced) || Date.now() - synced > maxHours * 3600_000;
}

function InlineError({ message, onRetry }: { message: string; onRetry: () => void }) {
  const tx = useTx();
  return (
    <div role="alert" className="flex items-center justify-between gap-3 rounded-lg border border-danger/30 bg-danger/10 p-3 text-sm text-danger">
      <span>{message}</span>
      <Button type="button" variant="outline" size="sm" className="h-10 shrink-0" onClick={onRetry}>{tx("Retry")}</Button>
    </div>
  );
}

/** The combined book, one row per broker (and hand-entered holdings), with each one's last sync. */
function BrokerSplit({ wealth, syncNeeded }: { wealth: WealthSummary; syncNeeded: Record<string, boolean> }) {
  const tx = useTx();
  const rows = wealth.by_broker ?? [];
  if (rows.length === 0) return null;
  const total = wealth.total_value || 1;
  return (
    <ul aria-label={tx("Where the book is held")} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      {rows.map((row) => {
        const share = Math.round((100 * row.total) / total);
        return (
          <li key={row.source} className="rounded-xl bg-surface-2 p-4">
            <div className="flex items-baseline justify-between gap-2">
              <span className="min-w-0 truncate text-sm font-medium text-text-primary">{row.label}</span>
              <span className="text-xs tabular-nums text-text-muted">{share} %</span>
            </div>
            <div className="mt-1 text-xl font-semibold tabular-nums text-text-primary">
              {formatCurrency(row.total, { currency: wealth.currency })}
            </div>
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-surface-3" aria-hidden="true">
              <div className="h-full rounded-full bg-accent" style={{ width: `${Math.min(100, share)}%` }} />
            </div>
            <p className="mt-2 text-xs text-text-muted">
              {formatCurrency(row.securities, { currency: wealth.currency })} {tx("securities")} ·{" "}
              {formatCurrency(row.cash, { currency: wealth.currency })} {tx("cash")}
            </p>
            {row.source !== "manual" && (
              <p className="mt-0.5 text-xs text-text-secondary">
                {row.last_synced ? fill(tx("synced {when}"), { when: timeAgo(row.last_synced) }) : tx("never synced")}
              </p>
            )}
            {syncNeeded[row.source] && (
              <div className="flex w-full min-w-0 pt-2">
                {row.source === "dkb" ? (
                  <DkbSyncButton showState showTestPid={false} />
                ) : row.source === "trading212" ? (
                  <Trading212SyncButton />
                ) : (
                  <ScalableSyncButton />
                )}
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function StatusStrip() {
  const tx = useTx();
  const wealth = useQuery({ queryKey: ["wealth"], queryFn: () => api<WealthSummary>("/api/portfolio/wealth") });
  const settings = useQuery({ queryKey: ["settings"], queryFn: getSettings });
  const attention = useAttention();
  const [range, setRange] = useState<PortfolioRange>("1M");
  const history = usePortfolioHistory(range);
  const points = Array.isArray(history.data) ? history.data : [];
  const hasHistory = useRef(false);
  if (points.length > 1 || history.isError) hasHistory.current = true;
  const change = points.length > 1 ? points[points.length - 1].total_value - points[0].total_value : null;

  const syncHours = Number(settings.data?.settings?.scalable_sync_hours) || DEFAULT_SCALABLE_SYNC_HOURS;
  // A sync button appears only when that broker is stale or its sync failed.
  // A review of positions also entered by hand is no failed sync: syncing again would not settle it.
  const failed = (source: string) =>
    (attention.data?.items ?? []).some(
      (i) => i.severity !== "info" && i.id.toLowerCase().includes(source) && !i.id.endsWith("-review"),
    );
  const syncNeeded: Record<string, boolean> = {};
  for (const row of wealth.data?.by_broker ?? []) {
    if (row.source === "dkb") syncNeeded.dkb = isStale(row.last_synced, DKB_STALE_HOURS) || failed("dkb");
    if (row.source === "scalable") syncNeeded.scalable = isStale(row.last_synced, 2 * syncHours) || failed("scalable");
    if (row.source === "trading212") {
      const t212Hours = Number(settings.data?.settings?.trading212_sync_hours) || DEFAULT_SCALABLE_SYNC_HOURS;
      syncNeeded.trading212 = isStale(row.last_synced, 2 * t212Hours) || failed("trading212");
    }
  }

  return (
    <section aria-label={tx("Status")} className="space-y-6 rounded-2xl bg-surface p-6">
      {wealth.isError ? (
        <InlineError message={tx("Could not load your portfolio value.")} onRetry={() => wealth.refetch()} />
      ) : (
        <div className="min-w-0 space-y-1">
          <div className="text-sm text-text-secondary">{tx("Total value")}</div>
          <div className="flex min-h-12 flex-wrap items-baseline gap-x-4 gap-y-1">
            <span className="font-display text-4xl font-semibold tabular-nums tracking-tight text-text-primary sm:text-5xl">
              {wealth.isLoading ? <Skeleton className="h-12 w-48" /> : formatCurrency(wealth.data?.total_value, { currency: wealth.data?.currency ?? "EUR" })}
            </span>
            {change !== null && (
              <DeltaText
                delta={formatSignedDelta(change, "currency", { currency: wealth.data?.currency ?? "EUR" })}
                className="text-base font-medium"
              />
            )}
            {change !== null && <span className="text-sm text-text-muted">{fill(tx("over {range}"), { range: CHART_RANGES.find((item) => item.key === range)?.label ?? range })}</span>}
          </div>
        </div>
      )}
      {(hasHistory.current || history.isError || points.length > 1) && (
        <div className="space-y-2">
          <ToggleGroup type="single" value={range} className="max-w-full flex-wrap justify-start" onValueChange={(value) => value && setRange(value as PortfolioRange)}>
            {CHART_RANGES.map((item) => <ToggleGroupItem key={item.key} value={item.key} size="sm">{item.label}</ToggleGroupItem>)}
          </ToggleGroup>
          {history.isError ? (
            <InlineError message={tx("Could not load your value history.")} onRetry={() => history.refetch()} />
          ) : history.isLoading ? (
            <Skeleton className="h-[220px] w-full" />
          ) : (
            <LineChart
              height={220}
              ariaLabel={tx("Portfolio value over time")}
              series={[{ name: tx("Portfolio value"), data: points.map((item) => [item.date, item.total_value]), color: "#38a8ff" }]}
              yFormat={(value) => formatCurrency(value, wealth.data?.currency ?? "EUR", { compact: true })}
              tooltipFormat={(value) => formatCurrency(value, wealth.data?.currency ?? "EUR")}
              area
            />
          )}
        </div>
      )}
      {!hasHistory.current && !history.isError && history.isLoading && <Skeleton className="h-[260px] w-full" />}
      {wealth.data && <BrokerSplit wealth={wealth.data} syncNeeded={syncNeeded} />}
    </section>
  );
}

/** Only real (non-info) problems; renders nothing while loading or when there are none. */
function NeedsYou() {
  const tx = useTx();
  const attention = useAttention();
  const problems = (attention.data?.items ?? []).filter((item) => item.severity !== "info");
  const shown = problems.slice(0, NEEDS_YOU_SHOWN);

  if (attention.isLoading) return null;
  if (!attention.isError && problems.length === 0) return null;
  return (
    <section aria-labelledby="home-needs-you" className="space-y-3">
      <h2 id="home-needs-you" className="font-display text-lg font-semibold text-text-primary">{tx("Needs you")}</h2>
      {attention.isError ? (
        <InlineError message={tx("Could not load the list.")} onRetry={() => attention.refetch()} />
      ) : (
        <>
          <AttentionList items={shown} />
          {problems.length > shown.length && (
            <Link to="/settings" className="tap-target inline-flex items-center gap-1 text-sm font-medium text-accent hover:underline">
              {fill(tx("{n} more in the Control Center"), { n: problems.length - shown.length })} <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          )}
        </>
      )}
    </section>
  );
}

/** A card only when a decision is waiting; research-only ideas get one muted line. */
function DecideTeaser() {
  const tx = useTx();
  const pending = usePendingRecommendations();
  const notifications = useNotifications();
  const waiting = pending.data?.total ?? 0;
  const research = pending.data?.research_count ?? 0;
  const unread = notifications.data?.unread_count ?? 0;
  const tickers = (pending.data?.items ?? []).map((item) => item.ticker).filter(Boolean).slice(0, 4);

  if (waiting === 0) {
    if (research === 0) return null;
    return (
      <p className="text-sm text-text-muted">
        {fill(tx(research === 1
          ? "No decision waiting. {n} idea is in Discover as research, none has passed the evidence test yet."
          : "No decision waiting. {n} ideas are in Discover as research, none has passed the evidence test yet."), { n: research })}
      </p>
    );
  }

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
        <CardTitle as="h2" className="flex items-center gap-2 text-[1rem]"><Inbox className="h-4 w-4" aria-hidden="true" /> {tx("Decide")}</CardTitle>
        <Badge variant="danger">{waiting}</Badge>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm text-text-secondary">
          {fill(tx(waiting === 1 ? "{n} recommendation to decide" : "{n} recommendations to decide"), { n: waiting })}
          {unread > 0 ? `, ${fill(tx(unread === 1 ? "{n} unread alert" : "{n} unread alerts"), { n: unread })}` : ""}.
        </p>
        {tickers.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {tickers.map((ticker) => <Badge key={ticker} variant="outline" className="font-mono">{ticker}</Badge>)}
          </div>
        )}
        <Button asChild className="h-11 w-full sm:w-auto">
          <Link to="/decide">{tx("Review")} <ArrowRight className="ml-1.5 h-4 w-4" aria-hidden="true" /></Link>
        </Button>
      </CardContent>
    </Card>
  );
}

const wholeEur = (value: number) => `${Math.round(value).toLocaleString("de-DE")} €`;

function ThisMonthCard() {
  const tx = useTx();
  const lang = useUiStore((s) => s.lang);
  const plan = useQuery({ queryKey: ["plan", "month"], queryFn: getMonthlyPlan });
  const data = plan.data;
  const needed = data?.savings_plans?.core_needed_eur ?? 0;
  const running = data?.savings_plans?.by_sleeve?.core ?? 0;
  const showCoverage = needed > 0 && running > 0 && running < needed - 0.5;

  return (
    <Card className={data?.no_change ? "border-success/40" : undefined}>
      <CardHeader className="flex-row items-center justify-between gap-2 space-y-0 pb-3">
        <CardTitle as="h2" className="flex items-center gap-2 text-[1rem]">
          <CalendarCheck className="h-4 w-4" aria-hidden="true" /> {tx("This month")}
          {data?.month && <span className="text-sm font-normal text-text-secondary">{formatMonth(data.month, { locale: lang === "de" ? "de-DE" : "en-GB" })}</span>}
        </CardTitle>
        {data && (data.no_change || !data.never_sells) && (
          <div className="flex flex-wrap items-center gap-2">
            {data.no_change && <Badge variant="success">{tx("No change")}</Badge>}
            {!data.never_sells && <Badge variant="warning">{tx("Rebalance")}</Badge>}
          </div>
        )}
      </CardHeader>
      <CardContent className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between md:gap-8">
        <div className="min-w-0 max-w-2xl space-y-3 md:flex-1">
          {plan.isLoading ? (
            <Skeleton className="h-16 w-full" />
          ) : plan.isError || !data ? (
            <InlineError message={tx("Could not load this month's plan.")} onRetry={() => plan.refetch()} />
          ) : (
            <>
              <p className="text-lg font-medium leading-snug text-text-primary">{planHeadline(data, lang)}</p>
              {showCoverage && (
                <div className="space-y-1.5">
                  <Progress
                    value={running}
                    max={needed}
                    className="bg-border"
                    aria-label={tx("Core savings plans compared with the monthly target")}
                  />
                  <p className="text-sm text-text-secondary">
                    {fill(tx("{running} of {needed} a month runs today"), { running: wholeEur(running), needed: wholeEur(needed) })}
                  </p>
                </div>
              )}
            </>
          )}
        </div>
        <Button asChild className="h-11 w-full shrink-0 md:w-auto">
          <Link to="/plan">{tx("Open the plan")} <ArrowRight className="ml-1.5 h-4 w-4" aria-hidden="true" /></Link>
        </Button>
      </CardContent>
    </Card>
  );
}

const planHeadline = (plan: { headline: string; headline_de?: string | null }, lang: "en" | "de") =>
  lang === "de" ? (plan.headline_de ?? plan.headline) : plan.headline;

const pct2 = (v: number) => `${v >= 0 ? "+" : "−"}${Math.abs(v * 100).toFixed(2).replace(".", ",")} %`;

/** Day-over-day move of the book's unit value (flows removed) against the benchmark, from the last two series points. */
function dayMove(series: Array<{ unit_value: number; benchmark: number | null }> | undefined) {
  if (!series || series.length < 2) return null;
  const [a, b] = series.slice(-2);
  if (!(a.unit_value > 0)) return null;
  const book = b.unit_value / a.unit_value - 1;
  const bench = a.benchmark && b.benchmark && a.benchmark > 0 ? b.benchmark / a.benchmark - 1 : null;
  return { book, bench };
}

/** The largest currency and sector in the X-ray, as one short phrase; empty when the X-ray has nothing classified. */
function topExposure(x: BookXray | undefined, tx: (en: string) => string): string | null {
  if (!x?.available) return null;
  const top = (v: BookXray["currency_view"]) => v?.rows.find((r) => r.name !== "Not classified" && r.name !== "Other");
  const cur = top(x.currency_view);
  const sec = top(x.sector_view);
  const parts = [cur && `${tx(cur.name)} ${Math.round(cur.weight * 100)} %`, sec && `${tx(sec.name)} ${Math.round(sec.weight * 100)} %`].filter(Boolean);
  return parts.length ? parts.join(", ") : null;
}

/** The two-second answer: how the book did since the last close against MSCI World, and the one thing to do next. */
function TodayBrief() {
  const tx = useTx();
  const lang = useUiStore((s) => s.lang);
  const perf = useBookPerformance();
  const attention = useAttention();
  const pending = usePendingRecommendations();
  const plan = useQuery({ queryKey: ["plan", "month"], queryFn: getMonthlyPlan });
  const xray = useQuery({ queryKey: ["portfolio", "xray"], queryFn: () => api<BookXray>("/api/portfolio/xray"), staleTime: 3600_000 });
  const exposure = topExposure(xray.data, tx);
  const dividends = useDividendCalendar();
  const journal = useTradeJournal();
  const nextDividend = dividends.data?.next ?? null;
  const unnoted = journal.data?.pending ?? 0;
  const avoided = (plan.data?.sleeves ?? []).reduce((sum, s) => sum + (s.avoided_sale_eur ?? 0), 0);
  const move = dayMove(perf.data?.available ? perf.data.series : undefined);
  const problems = (attention.data?.items ?? []).filter((i) => i.severity !== "info");
  const waiting = pending.data?.total ?? 0;

  let next: { text: string; to: string } | null = null;
  if (problems.length > 0) next = { text: `${tx("Fix")}: ${problems[0].title}`, to: problems[0].href || "/settings" };
  else if (waiting > 0) next = { text: fill(tx(waiting === 1 ? "{n} recommendation to decide" : "{n} recommendations to decide"), { n: waiting }), to: "/decide" };
  else if (plan.data && !plan.data.no_change) next = { text: planHeadline(plan.data, lang), to: "/plan" };
  else if (unnoted > 0) next = { text: fill(tx(unnoted === 1 ? "{n} recent trade without a note: write the why" : "{n} recent trades without a note: write the why"), { n: unnoted }), to: "/portfolio/activity" };
  const settled = !attention.isLoading && !pending.isLoading && !plan.isLoading;
  if (!move && !next && !settled) return null;

  return (
    <section aria-label={tx("Today")} className="flex flex-col gap-3 rounded-2xl bg-surface p-5 md:flex-row md:items-center md:justify-between">
      <div className="min-w-0">
        <div className="text-sm text-text-secondary">{tx("Since the last close")}</div>
        {move ? (
          <div className="flex flex-wrap items-baseline gap-x-3 text-lg font-semibold tabular-nums text-text-primary">
            <span>{pct2(move.book)}</span>
            {move.bench !== null && (
              <span className="text-sm font-normal text-text-secondary">
                {fill(tx(move.book - move.bench >= 0 ? "MSCI World {bench}, you ahead by {points} points" : "MSCI World {bench}, you behind by {points} points"), {
                  bench: pct2(move.bench),
                  points: Math.abs((move.book - move.bench) * 100).toFixed(2).replace(".", ","),
                })}
              </span>
            )}
          </div>
        ) : (
          <div className="text-sm text-text-muted">{tx("No day move yet: the book needs two priced days.")}</div>
        )}
      </div>
      <div className="min-w-0 md:text-right">
        <div className="text-sm text-text-secondary">{tx("Next")}</div>
        {next ? (
          <Link to={next.to} className="inline-flex items-center gap-1 text-base font-medium text-accent hover:underline">
            {next.text} <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Link>
        ) : (
          <div className="text-base font-medium text-text-primary">{tx("Nothing to do today.")}</div>
        )}
        {avoided >= 1 && (
          <div className="text-xs text-text-secondary">{fill(tx("This month's money avoids selling {amount}."), { amount: formatCurrency(avoided, "EUR") })}</div>
        )}
        {nextDividend && nextDividend.amount_eur !== null && (
          <Link to="/portfolio/activity" className="block py-1 text-xs text-text-secondary hover:text-accent hover:underline">
            {fill(tx("Next dividend: {ticker} about {amount}, ex {date}"), {
              ticker: nextDividend.ticker,
              amount: formatCurrency(nextDividend.amount_eur, "EUR"),
              date: formatDate(nextDividend.ex_date),
            })}
          </Link>
        )}
        {exposure && (
          <Link to="/portfolio/risk" className="block py-1 text-xs text-text-secondary hover:text-accent hover:underline">
            {tx("Biggest exposures")}: {exposure}
          </Link>
        )}
      </div>
    </section>
  );
}

/**
 * Home: a calm glance. What your money is worth, whether the data is fresh,
 * what to do this month. Problems and decisions appear only when there are some.
 * The detailed overview stays at /dashboard.
 */
export function HomePage() {
  const tx = useTx();
  return (
    <div className="space-y-6">
      <PageHeader
        title={tx("Home")}
        subtitle={tx("Your money at a glance.")}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button asChild variant="outline" size="sm" className="h-10 sm:h-8">
              <Link to="/dashboard"><PieChart className="mr-2 h-4 w-4" aria-hidden="true" /> {tx("Detailed overview")}</Link>
            </Button>
          </div>
        }
      />
      <TodayBrief />
      <StatusStrip />
      <CrashGuardBanner />
      <ThisMonthCard />
      <NeedsYou />
      <DecideTeaser />
      <SpotlightCard />
    </div>
  );
}
