import { formatCurrency, formatNumber, formatPercent } from "../../../lib/format";
import { useState } from "react";
import { Activity, TrendingUp, BarChart3, AlertTriangle, Newspaper } from "lucide-react";
import { useMarketSentiment } from "../hooks/useMarketSentiment";
import { useMarketMacro } from "../hooks/useMarketMacro";
import { useMarketAnalyst } from "../hooks/useMarketAnalyst";
import { useTx, fill } from "../../../lib/pageText";
import { useInFamily } from "../../../lib/useInFamily";

interface SentimentArticleItem {
  sentiment?: string;
  sentiment_label?: string;
  title?: string;
  headline?: string;
  [key: string]: unknown;
}

interface MacroIndicatorItem {
  name?: string;
  indicator?: string;
  value?: number | string;
  date?: string;
}

/** One consensus per share, as Yahoo and Finnhub give it; prices are in the listing's currency. */
interface AnalystConsensus {
  target_low?: number | null;
  target_mean?: number | null;
  target_median?: number | null;
  target_high?: number | null;
  current_price?: number | null;
  recommendation?: string | null;
  number_analysts?: number | null;
  currency?: string | null;
}

export function MarketIntelligenceView() {
  const tx = useTx();
  const inFamily = useInFamily();
  const [ticker, setTicker] = useState("AAPL");
  // Looked up on Enter or on leaving the field: a lookup per letter would spend the providers' free calls.
  const [typed, setTyped] = useState("AAPL");
  const lookUp = () => {
    const next = typed.trim().toUpperCase();
    if (next) setTicker(next);
  };

  const sentiment = useMarketSentiment(ticker);
  const macro = useMarketMacro();
  const analyst = useMarketAnalyst(ticker);

  const sentimentData = sentiment.data;
  const macroData = macro.data;
  const analystData = analyst.data;
  const consensus: AnalystConsensus = analystData?.available ? analystData.estimates ?? {} : {};
  const hasConsensus = consensus.recommendation != null || consensus.target_mean != null || consensus.target_median != null;
  const price = (value?: number | null) => (consensus.currency ? formatCurrency(value, consensus.currency) : formatNumber(value));
  const ratings: Record<string, string> = {
    strong_buy: tx("Strong buy"), buy: tx("Buy"), hold: tx("Hold"), underperform: tx("Underperform"), sell: tx("Sell::rating"), strong_sell: tx("Strong sell"),
  };
  const rating = consensus.recommendation ? ratings[consensus.recommendation] ?? consensus.recommendation.replace(/_/g, " ") : "—";

  return (
    <div className="space-y-4">
      {/* Ticker input */}
      <div className="flex items-center gap-3">
        <label htmlFor="market-intel-ticker" className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
          {tx("Ticker")}
        </label>
        <input
          id="market-intel-ticker"
          value={typed}
          onChange={(e) => setTyped(e.target.value.toUpperCase())}
          onBlur={lookUp}
          onKeyDown={(e) => e.key === "Enter" && lookUp()}
          className="w-24 rounded-md border border-line bg-surface px-2 py-1 text-xs font-mono uppercase text-text-text-primary"
          style={{ fontFamily: '"JetBrains Mono", ui-monospace, monospace' }}
          placeholder="AAPL"
        />
      </div>

      {/* Section 1: Sentiment */}
      <div className="rounded-lg border border-line bg-surface p-4">
        <div className="flex items-center gap-2 mb-3">
          <Newspaper className="h-4 w-4 text-accent" />
          <h3 className="text-sm font-semibold text-text-primary">{tx("News Sentiment")}</h3>
          {!inFamily && sentimentData?.provider && (
            <span className="ml-auto text-[10px] text-muted-foreground">
              {fill(tx("via {n}"), { n: sentimentData.provider })}
            </span>
          )}
        </div>
        {sentiment.isLoading && (
          <p className="text-xs text-muted-foreground">{tx("Loading sentiment data…")}</p>
        )}
        {sentiment.isError && (
          <p className="text-xs text-warn">{tx("Sentiment data unavailable.")}</p>
        )}
        {sentimentData && (
          <div className="space-y-3">
            {/* Sentiment score bar */}
            <div className="flex items-center gap-3">
              <div className="flex-1 h-2 rounded-full bg-muted overflow-hidden">
                <div
                  className="h-full rounded-full transition-all"
                  style={{
                    width: `${Math.abs(sentimentData.summary?.score ?? 0) * 100}%`,
                    background: (sentimentData.summary?.score ?? 0) >= 0
                      ? "rgb(var(--c-success))"
                      : "rgb(var(--c-danger))",
                  }}
                />
              </div>
              <span className="text-xs font-mono text-muted-foreground w-12 text-right">
                {(sentimentData.summary?.score ?? 0) >= 0 ? "+" : ""}
                {formatPercent(sentimentData.summary?.score ?? 0, { digits: 1 })}
              </span>
            </div>

            {/* Counts */}
            <div className="grid grid-cols-4 gap-2 text-center">
              <div className="rounded bg-success/10 p-2">
                <div className="text-lg font-semibold text-success">
                  {sentimentData.summary?.positive ?? 0}
                </div>
                <div className="text-[10px] text-muted-foreground uppercase">{tx("Positive")}</div>
              </div>
              <div className="rounded bg-surface-2 p-2">
                <div className="text-lg font-semibold text-text-secondary">
                  {sentimentData.summary?.neutral ?? 0}
                </div>
                <div className="text-[10px] text-muted-foreground uppercase">Neutral</div>
              </div>
              <div className="rounded bg-danger/10 p-2">
                <div className="text-lg font-semibold text-danger">
                  {sentimentData.summary?.negative ?? 0}
                </div>
                <div className="text-[10px] text-muted-foreground uppercase">{tx("Negative")}</div>
              </div>
              {/* Distinct from "Neutral" — these articles simply haven't been
                  scored by FinBERT yet (e.g. sentiment_label is NULL). */}
              <div
                className="rounded p-2"
                style={{
                  backgroundImage:
                    "repeating-linear-gradient(45deg, rgba(148,163,184,0.14), rgba(148,163,184,0.14) 3px, transparent 3px, transparent 6px)",
                }}
                title={tx("Not yet scored by FinBERT")}
              >
                <div className="text-lg font-semibold text-muted-foreground">
                  {sentimentData.summary?.unscored ?? 0}
                </div>
                <div className="text-[10px] text-muted-foreground uppercase">{tx("Unscored")}</div>
              </div>
            </div>

            {/* Recent headlines */}
            {sentimentData.articles?.length > 0 && (
              <div className="space-y-1 max-h-48 overflow-y-auto">
                {sentimentData.articles.slice(0, 8).map((article: SentimentArticleItem, i: number) => (
                  <div key={i} className="flex items-start gap-2 text-xs text-muted-foreground py-1 border-b border-line/50 last:border-0">
                    <span className="shrink-0 mt-0.5">
                      {(() => {
                        const raw = article.sentiment ?? article.sentiment_label;
                        // null/undefined = FinBERT hasn't scored this article
                        // yet — render distinctly from a genuine "neutral"
                        // verdict so a dead scoring pipeline is visible in
                        // the UI rather than looking identical to "neutral".
                        if (raw == null) {
                          return <span className="text-text-muted/50" title={tx("Not yet scored")}>○</span>;
                        }
                        const label = String(raw).toLowerCase();
                        if (label.includes("pos") || label.includes("bull")) return <span className="text-success">●</span>;
                        if (label.includes("neg") || label.includes("bear")) return <span className="text-danger">●</span>;
                        return <span className="text-text-muted" title="Neutral">●</span>;
                      })()}
                    </span>
                    <span className="line-clamp-2">{article.title || article.headline || JSON.stringify(article).slice(0, 120)}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Section 2: Macro Indicators */}
      <div className="rounded-lg border border-line bg-surface p-4">
        <div className="flex items-center gap-2 mb-3">
          <Activity className="h-4 w-4 text-accent" />
          <h3 className="text-sm font-semibold text-text-primary">{tx("Macro Indicators")}</h3>
          {!inFamily && macroData?.provider && (
            <span className="ml-auto text-[10px] text-muted-foreground">
              {fill(tx("via {n}"), { n: macroData.provider })}
            </span>
          )}
        </div>
        {macro.isLoading && (
          <p className="text-xs text-muted-foreground">{tx("Loading macro data…")}</p>
        )}
        {macro.isError && (
          <p className="text-xs text-warn">{tx("Macro data unavailable.")}</p>
        )}
        {macroData && (
          <div className="space-y-2">
            {macroData.indicators?.length === 0 && (
              <p className="text-xs text-muted-foreground">{tx("No macro indicators available.")}</p>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
              {(Array.isArray(macroData.indicators) ? macroData.indicators : []).map((ind: MacroIndicatorItem, i: number) => (
                <div key={i} className="rounded bg-muted/50 p-2">
                  <div className="text-[10px] text-muted-foreground uppercase truncate">
                    {ind.name ?? ind.indicator ?? tx("Unknown")}
                  </div>
                  <div className="text-sm font-semibold font-mono text-text-primary">
                    {ind.value != null ? formatNumber(Number(ind.value), { digits: 2, minDigits: 0 }) : "—"}
                  </div>
                  {ind.date && (
                    <div className="text-[10px] text-muted-foreground">{ind.date}</div>
                  )}
                </div>
              ))}
            </div>
            {!inFamily && macroData.warnings?.length > 0 && (
              <div className="flex items-start gap-1.5 mt-2">
                <AlertTriangle className="h-3 w-3 text-warn mt-0.5 shrink-0" />
                <p className="text-[10px] text-warn">
                  {macroData.warnings[0]}
                </p>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Section 3: Analyst Estimates */}
      <div className="rounded-lg border border-line bg-surface p-4">
        <div className="flex items-center gap-2 mb-3">
          <BarChart3 className="h-4 w-4 text-accent" />
          <h3 className="text-sm font-semibold text-text-primary">{tx("Analyst Estimates")}</h3>
          {!inFamily && analystData?.provider && (
            <span className="ml-auto text-[10px] text-muted-foreground">
              {fill(tx("via {n}"), { n: analystData.provider })}
            </span>
          )}
        </div>
        {analyst.isLoading && (
          <p className="text-xs text-muted-foreground">{tx("Loading analyst estimates…")}</p>
        )}
        {analyst.isError && (
          <p className="text-xs text-warn">{tx("Analyst estimates unavailable.")}</p>
        )}
        {analystData && !hasConsensus && (
          <p className="text-xs text-muted-foreground">{fill(tx("No analyst estimates available for {ticker}."), { ticker })}</p>
        )}
        {hasConsensus && (
          <div className="grid grid-cols-2 gap-2 text-center sm:grid-cols-5">
            {[
              { label: tx("Recommendation"), value: rating },
              { label: tx("Price now"), value: price(consensus.current_price) },
              { label: tx("Lowest target"), value: price(consensus.target_low) },
              { label: tx("Average target"), value: price(consensus.target_mean ?? consensus.target_median) },
              { label: tx("Highest target"), value: price(consensus.target_high) },
            ].map((cell) => (
              <div key={cell.label} className="rounded bg-muted/50 p-2">
                <div className="text-sm font-semibold text-text-primary">{cell.value}</div>
                <div className="text-[10px] uppercase text-muted-foreground">{cell.label}</div>
              </div>
            ))}
            {consensus.number_analysts ? (
              <p className="col-span-full text-left text-[10px] text-muted-foreground">
                {fill(tx("From {n} analysts."), { n: consensus.number_analysts })}
              </p>
            ) : null}
          </div>
        )}
      </div>
    </div>
  );
}
