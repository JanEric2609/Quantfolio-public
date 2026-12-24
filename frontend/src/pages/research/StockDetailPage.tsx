import { useTx, fill } from "../../lib/pageText";
import { useParams, useNavigate } from "react-router-dom";
import { useQuery, useMutation } from "@tanstack/react-query";
import {
  ArrowLeft, TrendingUp, Minus,
  RefreshCw, Clock, Newspaper, Target,
  AlertTriangle, CheckCircle2, XCircle, PieChart,
} from "lucide-react";
import { api, type StockContext, type MultiHorizonVerdict, type ResearchReportResponse, type VerdictsResponse, type PiotroskiResponse, type SentimentResponse, type EtfProfile, type TrackingStats } from "../../lib/api";
import { useRef, useState } from "react";
import { mergeHeadlines } from "./mergeHeadlines";
import { CHART_RANGES, sliceChartRange, type ChartRangeKey } from "./chartRange";
import { PageHeader } from "../../components/composed/PageHeader";
import { InBookChip } from "../../components/portfolio/InBookChip";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { Button } from "../../components/ui/button";
import { Badge } from "../../components/ui/badge";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "../../components/ui/tabs";
import { EChart } from "../../components/charts/EChart";
import type { EChartsOption } from "echarts";
import ReactMarkdown from "react-markdown";
import { toast } from "sonner";
import { InfoTooltip } from "../../components/ui/InfoTooltip";
import { formatCompact, formatNumber, formatPercent, formatPercentPoints, formatSignedDelta } from "../../lib/format";
import { DeltaText } from "../../components/composed/DeltaText";
import { formatSignalValue } from "../../lib/strengthScore";
import { FundamentalsGrid } from "./components/FundamentalsGrid";
import { token } from "../../lib/theme/tokens";

/* ---------- helpers ---------- */

function formatPrice(v: number | undefined | null): string {
  return formatNumber(v, { digits: 2 });
}

function timeAgo(iso: string): string {
  const ts = new Date(iso).getTime();
  if (Number.isNaN(ts)) return "—";
  const diff = Date.now() - ts;
  if (diff < 0) return "just now";
  const mins = Math.floor(diff / 60_000);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

function verdictIcon(v: string) {
  if (v === "BUY") return <CheckCircle2 size={14} className="text-success" />;
  if (v === "SELL") return <XCircle size={14} className="text-danger" />;
  return <Minus size={14} className="text-warn" />;
}

function verdictColor(v: string) {
  if (v === "BUY") return "bg-success/15 text-success border-success/30";
  if (v === "SELL") return "bg-danger/15 text-danger border-danger/30";
  return "bg-warn/15 text-warn border-warn/30";
}

/* ---------- candlestick chart ---------- */

function buildLineOption(data: { date: string; close: number }[]): EChartsOption {
  const up = data.length < 2 || data[data.length - 1]!.close >= data[0]!.close;
  const color = token(up ? "success" : "danger");
  return {
    tooltip: { trigger: "axis" },
    grid: { left: 8, right: 8, top: 8, bottom: 24, containLabel: true },
    xAxis: { type: "category", data: data.map((d) => d.date), boundaryGap: false, axisLabel: { color: token("text-muted") } },
    yAxis: { type: "value", scale: true, splitLine: { lineStyle: { color: token("border") } }, axisLabel: { color: token("text-muted") } },
    series: [{ type: "line", data: data.map((d) => d.close), showSymbol: false, lineStyle: { color, width: 2 }, areaStyle: { color, opacity: 0.08 } }],
  };
}

function SentimentBadge({ label, score }: { label?: string; score?: number | null }) {
  if (!label) return null;
  const color =
    label === "positive"
      ? "bg-success/15 text-success border-success/30"
      : label === "negative"
        ? "bg-danger/15 text-danger border-danger/30"
        : "bg-surface-2 text-text-secondary border-border";
  return (
    <Badge variant="outline" className={`text-[10px] ${color}`}>
      {label}{score != null ? ` ${formatNumber(score, { digits: 2 })}` : ""}
    </Badge>
  );
}

function buildBarChartOption(data: { label: string; value: number }[]): import("echarts").EChartsOption {
  const sorted = [...data].sort((a, b) => b.value - a.value);
  return {
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    grid: { left: 80, right: 24, top: 24, bottom: 24 },
    xAxis: { type: "value", axisLine: { lineStyle: { color: token("border") } }, axisLabel: { color: token("text-secondary"), formatter: "{value}%" }, splitLine: { lineStyle: { color: "#1a1a1a" } } },
    yAxis: { type: "category", data: sorted.map((d) => d.label), axisLine: { lineStyle: { color: token("border") } }, axisLabel: { color: token("text-secondary") }, splitLine: { show: false } },
    series: [{
      type: "bar",
      data: sorted.map((d) => ({ value: Math.round(d.value * 1000) / 10, itemStyle: { color: "#3b82f6" } })),
      label: { show: true, position: "right", color: token("text-secondary"), formatter: "{c}%" },
    }],
  };
}

function buildPieChartOption(data: { name: string; value: number }[]): import("echarts").EChartsOption {
  return {
    tooltip: { trigger: "item", formatter: "{b}: {d}%" },
    series: [{
      type: "pie",
      radius: ["40%", "70%"],
      data: data.map((d) => ({ name: d.name, value: Math.round(d.value * 1000) / 10 })),
      label: { color: token("text-secondary") },
      itemStyle: { borderRadius: 4, borderColor: "#0a0a0a", borderWidth: 2 },
    }],
  };
}

/* ---------- main page ---------- */

export function StockDetailPage() {
  const tx = useTx();
  const { ticker } = useParams<{ ticker: string }>();
  const navigate = useNavigate();
  const tk = ticker?.toUpperCase() ?? "";
  const [indexTicker, setIndexTicker] = useState("");
  // The comparison runs on submit only: keyed on the raw input it fetched three
  // years of history from three providers per keystroke (audit 2026-11-15, 2.9).
  const [comparedIndex, setComparedIndex] = useState("");
  const [chartRange, setChartRange] = useState<ChartRangeKey>("1Y");
  // Headlines beyond the ten the page opens with, fetched on request (GET /api/news/ticker/{ticker}).
  type NewsRow = NonNullable<StockContext["news"]>[number];
  // Kept with the ticker they belong to, so opening another stock starts clean.
  const [older, setOlder] = useState<{ tk: string; rows: NewsRow[]; done: boolean }>({ tk, rows: [], done: false });
  const olderNews = older.tk === tk ? older.rows : [];
  const noMoreNews = older.tk === tk && older.done;
  const currentTk = useRef(tk);
  currentTk.current = tk;
  const loadOlderNews = useMutation({
    mutationFn: (forTk: string) =>
      api<NewsRow[]>(`/api/news/ticker/${encodeURIComponent(forTk)}?limit=20&offset=${firstNews.length + olderNews.length}`),
    onSuccess: (rows, forTk) => {
      if (forTk !== currentTk.current) return; // a late answer for the stock you left
      setOlder((prev) => ({ tk: forTk, rows: [...(prev.tk === forTk ? prev.rows : []), ...rows], done: rows.length < 20 }));
    },
    onError: (e: Error) => toast.error(e.message),
  });

  // Fetch stock context
  const ctx = useQuery<StockContext>({
    queryKey: ["stock-context", tk],
    queryFn: () => api<StockContext>(`/api/research/stock/${encodeURIComponent(tk)}?include=report,chart,news,fundamentals&chart_days=3660`),
    enabled: !!tk,
    staleTime: 5 * 60_000,
  });

  // A company with earnings figures and no fund fields is not a fund: skip the probe that would 404.
  const f = ctx.data?.fundamentals;
  const looksLikeCompany = f != null && (typeof f.pe_ratio === "number" || typeof f.roe === "number") && f.ter == null && f.aum == null;
  const etfProfile = useQuery<EtfProfile>({
    queryKey: ["etf-profile", tk],
    queryFn: () => api<EtfProfile>(`/api/etf/${encodeURIComponent(tk)}/profile`),
    enabled: !!tk && !ctx.isLoading && !looksLikeCompany,
    staleTime: 60 * 60_000,
    retry: false,
  });

  const tracking = useQuery<TrackingStats>({
    queryKey: ["etf-tracking", tk, comparedIndex],
    queryFn: () => api<TrackingStats>(`/api/etf/tracking?ticker=${encodeURIComponent(tk)}&index=${encodeURIComponent(comparedIndex)}`),
    enabled: !!tk && !!comparedIndex,
    staleTime: 60 * 60_000,
    retry: false,
  });

  // Fetch multi-horizon verdicts
  const verdictsQ = useQuery<VerdictsResponse>({
    queryKey: ["stock-verdicts", tk],
    queryFn: () => api<VerdictsResponse>(`/api/research/stock/${encodeURIComponent(tk)}/verdicts`),
    enabled: !!tk,
    staleTime: 30 * 60_000,
  });

  // Generate / refresh report
  const reportMut = useMutation<ResearchReportResponse>({
    mutationFn: () =>
      api<ResearchReportResponse>(`/api/research/stock/${encodeURIComponent(tk)}/report`, { method: "POST" }),
    onSuccess: (r) => {
      if (r.error === "not_found") toast.error(tx("Not found: no provider has data for this ticker."));
      else if (r.error) toast.error(r.summary || tx("The report could not be written."));
      ctx.refetch();
    },
    onError: (e: Error) => toast.error(e.message),
  });

  // Risk profile
  type RiskProfileResponse = { risk_profile: string };
  const riskProfile = useQuery<RiskProfileResponse>({
    queryKey: ["risk-profile"],
    queryFn: () => api<RiskProfileResponse>("/api/research/risk-profile"),
  });
  const updateProfile = useMutation<RiskProfileResponse, Error, string>({
    mutationFn: (profile: string) =>
      api<RiskProfileResponse>("/api/research/risk-profile", { method: "PUT", body: JSON.stringify({ risk_profile: profile }) }),
    onSuccess: () => {
      riskProfile.refetch();
      toast.success(tx("Risk profile updated"));
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const data = ctx.data;
  const quote = data?.quote;
  const price = quote?.price as number | undefined;
  const firstNews = data?.news ?? [];
  // The stored list and the page's first ten can overlap: show each headline once.
  const newsItems = mergeHeadlines(firstNews, olderNews);
  const fundamentals = data?.fundamentals as Record<string, unknown> | undefined;
  const report = data?.report;
  // Change against the last completed session's close, so it describes the quote shown beside it.
  const hist = data?.price_history ?? [];
  const prevBar = hist.length >= 2 && data?.price_basis?.last_session_in_progress ? hist[hist.length - 2] : hist[hist.length - 1];
  const dayChange = price != null && prevBar && prevBar.close > 0 ? price / prevBar.close - 1 : null;
  const chartData = sliceChartRange(data?.price_history ?? [], chartRange);
  const verdicts = verdictsQ.data?.verdicts ?? [];

  const riskProfileVal = riskProfile.data?.risk_profile ?? "moderate";
  const riskProfileColors: Record<string, string> = {
    conservative: "bg-info/15 text-info border-info/30",
    moderate: "bg-warn/15 text-warn border-warn/30",
    aggressive: "bg-danger/15 text-danger border-danger/30",
  };

  // Piotroski F-Score
  const piotroski = useQuery<PiotroskiResponse>({
    queryKey: ["piotroski", tk],
    queryFn: () => api<PiotroskiResponse>(`/api/research/stock/${encodeURIComponent(tk)}/piotroski`),
    enabled: !!tk,
    staleTime: 60 * 60_000,
  });
  const pScore = piotroski.data?.score;
  const pSignals = piotroski.data?.signals ?? [];
  const pTotal = piotroski.data?.max ?? 9;
  // Judged as a share of the criteria that apply: a company where ROE and
  // debt/equity are not meaningful is scored out of fewer than 9.
  const pShare = pScore == null || pTotal === 0 ? null : pScore / pTotal;
  const pColor = pShare == null ? "text-text-muted" : pShare >= 7 / 9 ? "text-success" : pShare >= 4 / 9 ? "text-warn" : "text-danger";

  // Sentiment aggregation
  const sentiment = useQuery<SentimentResponse>({
    queryKey: ["sentiment", tk],
    queryFn: () => api<SentimentResponse>(`/api/research/stock/${encodeURIComponent(tk)}/sentiment`),
    enabled: !!tk,
    staleTime: 15 * 60_000,
  });
  const sentData = sentiment.data;
  const isEtf = etfProfile.data != null;
  const profile = etfProfile.data;

  return (
    <div className="space-y-5">
      <PageHeader
        title={tk}
        subtitle={fundamentals?.name ? String(fundamentals.name) : quote?.name ? String(quote.name) : undefined}
        breadcrumb={[
          { label: tx("Watchlist"), href: "/discover?tab=watchlist" },
          { label: tk },
        ]}
        actions={
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" onClick={() => navigate(-1)}>
              <ArrowLeft size={14} className="mr-1" /> {tx("Back")}
            </Button>
            <Button
              variant="accent"
              size="sm"
              onClick={() => reportMut.mutate()}
              disabled={reportMut.isPending}
            >
              <RefreshCw size={14} className={`mr-1 ${reportMut.isPending ? "animate-spin" : ""}`} />
              {report?.cached ? tx("Refresh report") : tx("Generate report")}
            </Button>
          </div>
        }
      />

      {/* Price hero */}
      <div className="flex items-end gap-4 flex-wrap">
        {ctx.isLoading ? (
          <div className="animate-pulse h-8 w-48 bg-surface-3 rounded" />
        ) : (
          <div>
            <span className="text-4xl font-display font-bold">{formatPrice(price)}</span>
            {dayChange != null && (
              <span className="ml-3 text-base font-semibold" data-testid="day-change">
                <DeltaText delta={formatSignedDelta(dayChange, "percent", { digits: 2 })} />
              </span>
            )}
          </div>
        )}
        {typeof quote?.currency === "string" && <span className="text-sm text-text-muted mb-1">{quote.currency}</span>}
        <span className="mb-1"><InBookChip ticker={tk} /></span>
        {!ctx.isLoading && price != null && (
          <span className="text-xs text-text-muted mb-1" data-testid="price-time">
            {quote?.as_of ? fill(tx("Quote {n}"), { n: timeAgo(String(quote.as_of)) }) : tx("Quote")}
            {data?.price_basis?.last_session_in_progress ? tx(" · today's session is still in progress") : ""}
          </span>
        )}
        {data?.report?.generated_at && (
          <span className="text-xs text-text-muted mb-1 flex items-center gap-1">
            <Clock size={12} />{" "}{tx("Report")}{" "}{timeAgo(data.report.generated_at)}
            {data.report.cached && <Badge variant="outline" className="text-[10px] ml-1">{tx("cached")}</Badge>}
          </span>
        )}
      </div>

      {/* Price chart, always visible */}
      <div data-testid="price-chart">
          <Card>
  <CardContent className="pt-6">
    <div className="flex flex-wrap gap-1 mb-3" role="group" aria-label={tx("Chart range")}>
      {CHART_RANGES.map((r) => (
        <Button
          key={r.key}
          size="sm"
          variant={chartRange === r.key ? "default" : "outline"}
          aria-pressed={chartRange === r.key}
          onClick={() => setChartRange(r.key)}
        >
          {r.label}
        </Button>
      ))}
    </div>
    {chartData.length > 0 ? (
      <EChart
        option={buildLineOption(chartData)}
        height={320}
        ariaLabel={fill(tx("Price chart for {tk}"), { tk })}
      />
    ) : (
      <div className="h-[320px] flex items-center justify-center text-text-muted text-sm">
        {ctx.isLoading ? tx("Loading price history…") : tx("No price data available")}
      </div>
    )}
  </CardContent>
</Card>
      </div>

      <Tabs defaultValue="verdicts">
        {/* Scrolls sideways on a phone; the fade at the right edge says there is more. */}
        <div className="relative max-w-full">
        <div className="overflow-x-auto overscroll-x-contain [scrollbar-width:none] [&::-webkit-scrollbar]:hidden [mask-image:linear-gradient(to_right,black_calc(100%-24px),transparent)] sm:[mask-image:none]">
        <TabsList className="w-max">
          <TabsTrigger value="verdicts"><Target size={14} className="mr-1" /> {tx("Outlook")}</TabsTrigger>
          <TabsTrigger value="report" className="gap-1"><CheckCircle2 size={14} /> {tx("Report")}<InfoTooltip text={tx("AI-generated research report analyzing the stock's fundamentals, technicals, and risk factors.")} side="bottom" /></TabsTrigger>
          <TabsTrigger value="news"><Newspaper size={14} className="mr-1" /> {tx("News")}</TabsTrigger>
          <TabsTrigger value="fundamentals"><Target size={14} className="mr-1" /> {tx("Fundamentals")}</TabsTrigger>
          {isEtf && <TabsTrigger value="etf"><PieChart size={14} className="mr-1" /> {tx("ETF")}</TabsTrigger>}
        </TabsList>
        </div>
        </div>

        <TabsContent value="verdicts" className="space-y-4">
        {riskProfile.data && (
          <div className="flex items-center gap-1.5 mb-1">
            <span className="text-[11px] text-text-muted inline-flex items-center gap-1">{tx("Risk:")} <InfoTooltip text={tx("Sets the risk tolerance used for AI analysis. Conservative = capital preservation, Aggressive = growth focus.")} side="right" /></span>
            {(["conservative", "moderate", "aggressive"] as const).map((p) => (
              <button
                key={p}
                onClick={() => updateProfile.mutate(p)}
                disabled={updateProfile.isPending || riskProfileVal === p}
                className={`text-[10px] px-2 py-0.5 rounded-full border cursor-pointer transition-opacity ${
                  riskProfileVal === p
                    ? riskProfileColors[p]
                    : "border-border text-text-muted hover:text-text-primary opacity-60 hover:opacity-100"
                }`}
              >
                {p}
              </button>
            ))}
          </div>
        )}
      {/* Multi-Horizon Verdicts */}
      {(
        <Card>
          <CardHeader>
            <CardTitle className="text-sm flex items-center gap-2">
              <Target size={14} /> <span className="inline-flex items-center gap-1.5">{tx("Multi-Horizon Verdicts")} <InfoTooltip text={tx("Language-model opinions on price direction up to one year ahead. Not backtested, not calibrated, not financial advice. The model states no confidence.")} side="right" /></span>
            </CardTitle>
          </CardHeader>
          <CardContent>
            {verdictsQ.isLoading ? (
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                {[1, 2, 3].map((i) => (
                  <div key={i} className="rounded-md border border-border bg-surface-2 p-3 animate-pulse">
                    <div className="h-3 bg-surface-3 rounded w-1/2 mx-auto mb-2" />
                    <div className="h-5 bg-surface-3 rounded w-1/3 mx-auto mb-1" />
                    <div className="h-3 bg-surface-3 rounded w-1/4 mx-auto" />
                  </div>
                ))}
              </div>
            ) : verdicts.length === 0 ? (
              <div className="text-sm text-text-muted flex items-center gap-3">
                <span>{verdictsQ.data?.error === "not_found" ? tx("Not found: no provider has data for this ticker.") : (verdictsQ.data?.error ?? tx("No verdicts available."))}</span>
                <Button size="sm" variant="outline" onClick={() => verdictsQ.refetch()}>{tx("Try again")}</Button>
              </div>
            ) : (
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-3 gap-3">
                {verdicts.map((v) => (
                  <div key={v.horizon} className="rounded-md border border-border bg-surface-2 p-3 text-center space-y-1">
                    <div className="text-[11px] uppercase tracking-wider text-text-muted">{v.horizon}</div>
                    <div className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs font-semibold border ${verdictColor(v.verdict)}`}>
                      {verdictIcon(v.verdict)} {v.verdict}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}

        </TabsContent>

        {/* Report tab */}
        <TabsContent value="report">
          <Card>
            <CardContent className="pt-6">
              {reportMut.isPending ? (
                <div className="space-y-3">
                  <div className="h-4 bg-surface-2 rounded animate-pulse w-1/3" />
                  <div className="h-3 bg-surface-2 rounded animate-pulse w-full" />
                  <div className="h-3 bg-surface-2 rounded animate-pulse w-5/6" />
                  <div className="h-3 bg-surface-2 rounded animate-pulse w-2/3" />
                  <p className="text-xs text-text-muted pt-2">{tx("Generating AI report… this may take a minute.")}</p>
                </div>
              ) : report?.text ? (
                <article className="prose prose-invert prose-sm max-w-none">
                  <ReactMarkdown>{report.text}</ReactMarkdown>
                </article>
              ) : (
                <div className="text-center py-12">
                  <AlertTriangle size={32} className="mx-auto text-text-muted mb-3" />
                  <p className="text-sm text-text-muted mb-4">{tx("No report generated yet.")}</p>
                  <Button variant="accent" onClick={() => reportMut.mutate()} disabled={reportMut.isPending}>
                    {tx("Generate report")}
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* News tab */}
        <TabsContent value="news">
          <div className="space-y-4">
            {/* Sentiment aggregation bar */}
            {(sentiment.isLoading || (sentData && sentData.total > 0)) && (
              <Card>
                <CardHeader>
                  <CardTitle className="text-sm flex items-center gap-2">
                    <Newspaper size={14} /> <span className="inline-flex items-center gap-1.5">{tx("Sentiment")} <InfoTooltip text={tx("Net tone of the headlines of the last 21 days: positive minus negative articles, as a share of those FinBERT scored. It reads headlines only, not social media or analyst reports.")} side="right" /></span>
                    {sentData && sentData.total > 0 && (
                      <span className="text-[10px] text-text-muted font-normal">{fill(tx("({n} scored of {total} stored articles, 21d)"), { n: sentData.scored ?? sentData.total, total: sentData.total })}</span>
                    )}
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  {sentiment.isLoading ? (
                    <div className="animate-pulse h-24 w-full bg-surface-3 rounded" />
                  ) : sentData ? (
                    <div className="space-y-3">
                    {/* Overall badge */}
                    <div className="flex items-center gap-3">
                      <span className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-sm font-semibold border ${
                        sentData.overall === "positive"
                          ? "bg-success/15 text-success border-success/30"
                          : sentData.overall === "negative"
                            ? "bg-danger/15 text-danger border-danger/30"
                            : "bg-surface-2 text-text-secondary border-border"
                      }`}>
                        {sentData.overall === "positive" ? "▲" : sentData.overall === "negative" ? "▼" : "●"} {sentData.overall}
                      </span>
                      <span className="text-xs text-text-muted" data-testid="net-tone">
                        {sentData.net_tone == null
                          ? tx("not enough scored news (needs at least 3 articles)")
                          : fill(tx("net tone {n}{net_tone} from {scored} scored articles"), { n: sentData.net_tone > 0 ? "+" : "", net_tone: formatNumber(sentData.net_tone, { digits: 2 }), scored: String(sentData.scored) })}
                      </span>
                    </div>
                    {/* Stacked bar */}
                    <div className="h-3 rounded-full overflow-hidden flex bg-surface-2">
                      <div
                        className="h-full bg-success transition-all"
                        style={{ width: `${sentData.positive_pct * 100}%` }}
                        title={fill(tx("Positive: {positive_pct}"), { positive_pct: formatPercent(sentData.positive_pct, { digits: 1 }) })}
                      />
                      <div
                        className="h-full bg-surface-3 transition-all"
                        style={{ width: `${sentData.neutral_pct * 100}%` }}
                        title={`Neutral: ${formatPercent(sentData.neutral_pct, { digits: 1 })}`}
                      />
                      <div
                        className="h-full bg-danger transition-all"
                        style={{ width: `${sentData.negative_pct * 100}%` }}
                        title={fill(tx("Negative: {negative_pct}"), { negative_pct: formatPercent(sentData.negative_pct, { digits: 1 }) })}
                      />
                    </div>
                    <div className="flex items-center gap-4 text-[11px] text-text-muted">
                      <span><span className="inline-block w-2 h-2 rounded-full bg-success mr-1" />{fill(tx("{positive_pct} positive"), { positive_pct: formatPercent(sentData.positive_pct, { digits: 0 }) })}</span>
                      <span><span className="inline-block w-2 h-2 rounded-full bg-surface-3 mr-1" />{`${formatPercent(sentData.neutral_pct, { digits: 0 })} neutral`}</span>
                      <span><span className="inline-block w-2 h-2 rounded-full bg-danger mr-1" />{fill(tx("{negative_pct} negative"), { negative_pct: formatPercent(sentData.negative_pct, { digits: 0 }) })}</span>
                    </div>
                    </div>
                  ) : null}
                </CardContent>
              </Card>
            )}

            {/* Article list */}
            <Card>
              <CardContent className="pt-6">
                {newsItems.length === 0 ? (
                  <p className="text-sm text-text-muted text-center py-8">{tx("No recent news.")}</p>
                ) : (
                  <div className="space-y-3">
                    {newsItems.map((n, i) => (
                      <div key={i} className="rounded-md border border-border bg-surface-2 p-4">
                        <div className="flex items-start justify-between gap-3">
                          <div className="flex-1 min-w-0">
                            <div className="text-sm font-medium leading-snug">{n.title}</div>
                            <div className="text-xs text-text-muted mt-1">
                              {n.source} · {timeAgo(n.published_at)}
                            </div>
                          </div>
                          <SentimentBadge label={n.sentiment_label} score={n.sentiment_score} />
                        </div>
                      </div>
                    ))}
                    {!noMoreNews && (
                      <Button variant="outline" size="sm" onClick={() => loadOlderNews.mutate(tk)} disabled={loadOlderNews.isPending}>
                        {loadOlderNews.isPending ? tx("Loading…") : tx("Show older headlines")}
                      </Button>
                    )}
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        </TabsContent>

        {/* Fundamentals tab */}
        <TabsContent value="fundamentals">
          <div className="space-y-4">
            {/* Piotroski F-Score card */}
            <Card>
              <CardHeader>
                <CardTitle className="text-sm flex items-center gap-2">
                  <Target size={14} /> <span className="inline-flex items-center gap-1.5">{tx("Quality checks")} <InfoTooltip text={tx("Nine pass/fail checks on profitability, leverage, valuation and efficiency, from summary ratios. Not the full Piotroski F-score. A check without data is shown as not available and is not counted as failed.")} side="right" /></span>
                  <span className="text-[10px] text-text-muted font-normal">{tx("(Piotroski-inspired)")}</span>
                </CardTitle>
              </CardHeader>
              <CardContent>
                {piotroski.isLoading ? (
                  <div className="h-8 bg-surface-2 rounded animate-pulse w-1/4" />
                ) : pScore != null ? (
                  <div className="space-y-3">
                    <div className="flex items-baseline gap-3">
                      <span className={`text-3xl font-display font-bold ${pColor}`}>{pScore}</span>
                      <span className="text-sm text-text-muted">of {pTotal}{" "}{tx("checks passed")}{piotroski.data && piotroski.data.total > pTotal ? fill(tx(" ({n} not available)"), { n: piotroski.data.total - pTotal }) : ""}</span>
                      <span className={`text-sm font-medium ${pColor}`}>
                        {pShare != null && pShare >= 7 / 9 ? tx("Strong fundamentals") : pShare != null && pShare >= 4 / 9 ? tx("Mixed signals") : tx("Weak fundamentals")}
                      </span>
                    </div>
                    {([["Quality", pSignals.filter((s) => s.group !== "valuation")], ["Valuation", pSignals.filter((s) => s.group === "valuation")]] as const)
                      .filter(([, items]) => items.length > 0).map(([label, items]) => ({label, items})).map((group) => (
                      <div key={group.label} className="space-y-1">
                        <div className="text-[10px] uppercase tracking-wider text-text-muted">{group.label}</div>
                    <div className="grid grid-cols-3 sm:grid-cols-5 lg:grid-cols-9 gap-2">
                        {group.items.map((s) => (
                          <div
                            key={s.name}
                            title={s.note}
                            className={`rounded-md border p-2 text-center ${
                              s.pass == null
                                ? "border-border bg-surface-2"
                                : s.pass
                                  ? "border-success/30 bg-success/10"
                                  : "border-danger/30 bg-danger/10"
                            }`}
                          >
                            <div className="text-[10px] text-text-muted leading-tight">{s.name}</div>
                            <div className={`text-xs font-semibold mt-0.5 ${s.pass == null ? "text-text-muted" : s.pass ? "text-success" : "text-danger"}`}>
                              {s.pass == null ? "n/a" : s.pass ? "✓" : "✗"}
                            </div>
                            {s.value != null && (
                              <div className="text-[9px] text-text-muted mt-0.5">{formatSignalValue(s)}</div>
                            )}
                          </div>
                        ))}
                      </div>
                        </div>
                    ))}
                    {pSignals.some((s) => s.note) && (
                      <ul className="text-[10px] text-text-muted space-y-0.5">
                        {pSignals.filter((s) => s.note).map((s) => (
                          <li key={s.name}><span className="font-medium">{s.name}:</span> {s.note}</li>
                        ))}
                      </ul>
                    )}
                    <p className="text-[10px] text-text-muted italic">
                      {tx("Uses proxy metrics from available provider data. Strong at 7 of 9 criteria or the same share of those that apply; n/a = not meaningful or no data; left out, not counted as failed.")}
                    </p>
                  </div>
                ) : (
                  <p className="text-sm text-text-muted">{piotroski.data?.source === "unavailable" ? tx("Not found, or too little data to run the checks.") : tx("Too few checks have data to give a result.")}</p>
                )}
              </CardContent>
            </Card>

            {/* Raw fundamentals grid */}
            <Card>
              <CardContent className="pt-6">
                {fundamentals && Object.keys(fundamentals).length > 0 ? (
                  <FundamentalsGrid fundamentals={fundamentals} />
                ) : (
                  <p className="text-sm text-text-muted text-center py-8">{tx("No fundamental data available.")}</p>
                )}
              </CardContent>
            </Card>
          </div>
        </TabsContent>

        {/* ETF tab */}
        {isEtf && (
          <TabsContent value="etf">
            <div className="space-y-4">
              {/* Profile info */}
              <Card>
                <CardHeader>
                  <CardTitle className="text-sm flex items-center gap-2">
                    <PieChart size={14} /> {tx("ETF Profile")}
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  {etfProfile.isLoading ? (
                    <div className="animate-pulse h-24 w-full bg-surface-3 rounded" />
                  ) : profile ? (
                    <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
                      <div className="rounded-md border border-border bg-surface-2 p-3">
                        <div className="text-[11px] uppercase tracking-wider text-text-muted">{tx("TER")}</div>
                        <div className="text-sm font-semibold mt-1">{formatPercentPoints(profile.ter, { digits: 2 })}</div>
                      </div>
                      <div className="rounded-md border border-border bg-surface-2 p-3">
                        <div className="text-[11px] uppercase tracking-wider text-text-muted">{tx("Size")}</div>
                        <div className="text-sm font-semibold mt-1">{formatCompact(profile.size)}</div>
                      </div>
                      <div className="rounded-md border border-border bg-surface-2 p-3">
                        <div className="text-[11px] uppercase tracking-wider text-text-muted">{tx("Domicile")}</div>
                        <div className="text-sm font-semibold mt-1">{profile.domicile ?? "—"}</div>
                      </div>
                      <div className="rounded-md border border-border bg-surface-2 p-3">
                        <div className="text-[11px] uppercase tracking-wider text-text-muted">{tx("UCITS")}</div>
                        <div className="text-sm font-semibold mt-1">{profile.ucits ? tx("Yes") : tx("No")}</div>
                      </div>
                      <div className="rounded-md border border-border bg-surface-2 p-3">
                        <div className="text-[11px] uppercase tracking-wider text-text-muted">{tx("Replication")}</div>
                        <div className="text-sm font-semibold mt-1">{profile.replication ?? "—"}</div>
                      </div>
                    </div>
                  ) : (
                    <p className="text-sm text-text-muted text-center py-8">{tx("No ETF profile data available.")}</p>
                  )}
                </CardContent>
              </Card>

              {/* Top-10 holdings */}
              {profile && profile.top_holdings.length > 0 && (
                <Card>
                  <CardHeader>
                    <CardTitle className="text-sm">{tx("Top 10 Holdings")}</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <EChart
                      option={buildBarChartOption(profile.top_holdings.map((h) => ({ label: h.ticker, value: h.weight })))}
                      height={320}
                      ariaLabel={fill(tx("Top 10 holdings for {tk}"), { tk })}
                    />
                  </CardContent>
                </Card>
              )}

              {/* Sector & Region distribution */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                {profile && Object.keys(profile.sectors).length > 0 && (
                  <Card>
                    <CardHeader>
                      <CardTitle className="text-sm">{tx("Sector Breakdown")}</CardTitle>
                    </CardHeader>
                    <CardContent>
                      <EChart
                        option={buildPieChartOption(Object.entries(profile.sectors).map(([name, value]) => ({ name, value })))}
                        height={280}
                        ariaLabel={fill(tx("Sector breakdown for {tk}"), { tk })}
                      />
                    </CardContent>
                  </Card>
                )}
                {profile && Object.keys(profile.regions).length > 0 && (
                  <Card>
                    <CardHeader>
                      <CardTitle className="text-sm">{tx("Geographic Breakdown")}</CardTitle>
                    </CardHeader>
                    <CardContent>
                      <EChart
                        option={buildPieChartOption(Object.entries(profile.regions).map(([name, value]) => ({ name, value })))}
                        height={280}
                        ariaLabel={fill(tx("Geographic breakdown for {tk}"), { tk })}
                      />
                      {profile.regions_source && (
                        <p className="mt-2 text-xs text-text-muted">{fill(tx("Country weights of the {regions_source}"), { regions_source: profile.regions_source })}</p>
                      )}
                    </CardContent>
                  </Card>
                )}
              </div>

              {/* Tracking stats */}
              <Card>
                <CardHeader>
                  <CardTitle className="text-sm flex items-center gap-2">
                    <Target size={14} /> {tx("Tracking Stats")}
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <form
                    className="flex items-center gap-2 mb-4"
                    onSubmit={(e) => {
                      e.preventDefault();
                      const next = indexTicker.trim();
                      if (!next) return;
                      if (next === comparedIndex) void tracking.refetch();
                      else setComparedIndex(next);
                    }}
                  >
                    <input
                      type="text"
                      value={indexTicker}
                      onChange={(e) => setIndexTicker(e.target.value.toUpperCase())}
                      placeholder={tx("Index ticker (e.g. SPY)")}
                      aria-label={tx("Index ticker")}
                      className="bg-surface-2 border border-border rounded px-3 py-1.5 text-sm text-text-primary placeholder:text-text-muted focus:outline-none focus:ring-1 focus:ring-accent w-48"
                    />
                    <Button
                      type="submit"
                      variant="outline"
                      size="sm"
                      disabled={!indexTicker.trim() || tracking.isFetching}
                    >
                      <RefreshCw size={14} className={`mr-1 ${tracking.isFetching ? "animate-spin" : ""}`} />
                      {tx("Compare")}
                    </Button>
                  </form>
                  {tracking.data ? (
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                      <div className="rounded-md border border-border bg-surface-2 p-3">
                        <div className="text-[11px] uppercase tracking-wider text-text-muted">{tx("Tracking Error")}</div>
                        <div className="text-sm font-semibold mt-1">{tracking.data.tracking_error}%</div>
                      </div>
                      <div className="rounded-md border border-border bg-surface-2 p-3">
                        <div className="text-[11px] uppercase tracking-wider text-text-muted">{tx("Beta")}</div>
                        <div className="text-sm font-semibold mt-1">{tracking.data.beta}</div>
                      </div>
                      <div className="rounded-md border border-border bg-surface-2 p-3">
                        <div className="text-[11px] uppercase tracking-wider text-text-muted">R²</div>
                        <div className="text-sm font-semibold mt-1">{tracking.data.r_squared}</div>
                      </div>
                      <div className="rounded-md border border-border bg-surface-2 p-3">
                        <div className="text-[11px] uppercase tracking-wider text-text-muted">{tx("Return Diff")}</div>
                        <div className="text-sm font-semibold mt-1">{tracking.data.annualised_return_diff > 0 ? "+" : ""}{tracking.data.annualised_return_diff}%</div>
                      </div>
                    </div>
                  ) : tracking.isFetching ? (
                    <div className="animate-pulse h-16 w-full bg-surface-3 rounded" />
                  ) : (
                    <p className="text-sm text-text-muted">{tx("Enter an index ticker to calculate tracking statistics.")}</p>
                  )}
                </CardContent>
              </Card>
            </div>
          </TabsContent>
        )}
      </Tabs>
    </div>
  );
}
