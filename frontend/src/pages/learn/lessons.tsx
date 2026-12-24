import { useMemo, useState } from "react";
import { formatPercentPoints } from "../../lib/format";
import { useBookPerformance } from "../quantlab/hooks/useBookPerformance";
import { Guess, type StationProps } from "./stations";
import { Lesson } from "./Lesson";
import { annualisedReturn, annualisedVolatility, arithmeticAnnual, dailyReturns, ols, tradingDays } from "./lessonMath";
import { APP_LOCALE, formatNumber } from "../../lib/format";
import { fill, useTx } from "../../lib/pageText";
import { rich } from "./rich";

export const pct = (v: number, digits = 1) => formatPercentPoints(v * 100, { digits });

/** The reader's own series: daily returns of the real book, and of the benchmark on the same days. */
export function useOwnSeries() {
  const perf = useBookPerformance();
  return useMemo(() => {
    const series = tradingDays(perf.data?.available ? perf.data.series : []);
    const book: number[] = [];
    const bench: number[] = [];
    for (let i = 1; i < series.length; i++) {
      const a = series[i - 1];
      const b = series[i];
      if (a.unit_value > 0 && a.benchmark && b.benchmark) {
        book.push(b.unit_value / a.unit_value - 1);
        bench.push(b.benchmark / a.benchmark - 1);
      }
    }
    return { book, bench, loading: perf.isLoading, days: book.length };
  }, [perf.data, perf.isLoading]);
}

export function NoData({ loading, days, need }: { loading: boolean; days: number; need: number }) {
  const tx = useTx();
  return (
    <p className="text-sm text-text-muted" data-testid="lesson-empty">
      {loading ? tx("Loading your book.") : fill(tx("Your book has {days} priced days; this lesson needs {need}. Skipped for now."), { days, need })}
    </p>
  );
}

/** 1. Returns and annualising. */
export function ReturnsLesson(p: StationProps) {
  const tx = useTx();
  const { book, loading, days } = useOwnSeries();
  const [dropBest, setDropBest] = useState(0);
  const kept = useMemo(() => [...book].sort((a, b) => a - b).slice(0, Math.max(0, book.length - dropBest)), [book, dropBest]);
  const guess = p.state.answers["lesson-returns"];
  return (
    <Lesson
      id="returns" title={tx("1. Returns and annualising")}
      misconception={tx("average daily return times 252 is your yearly return.")}
      idea={tx("Returns multiply, they do not add: +10 % then -10 % leaves you 1 % down. A yearly figure is the daily growth rate compounded for 252 trading days.")}
      formula={tx("annualised = (Π (1 + rₜ))^(252 / N) − 1")}
      tex={tx(String.raw`\text{annualised} = \Big(\prod_{t=1}^{N} (1 + r_t)\Big)^{252/N} - 1`)}
      symbols={[["rₜ", tx("return on day t")], ["N", tx("number of days in the sample")], ["252", tx("trading days in a year")], ["Π", tx("the product of all the terms")]]}
      sourceName="annualised_return"
      quiz={{
        question: tx("Two years: +50 % then -50 %. What happened to your money?"),
        options: [tx("Nothing, the average is 0 %"), tx("You lost 25 %"), tx("You gained 25 %")],
        correct: 1,
        explanation: tx("1.5 × 0.5 = 0.75. The average of the returns is 0 %, the compounded result is -25 %."),
      }}
    >
      {days < 20 ? <NoData loading={loading} days={days} need={20} /> : (
        <>
          <Guess id="lesson-returns" {...p} min={-20} max={40} step={1} unit={tx(" % a year")} label={tx("Guess your book's annualised return")} />
          {guess != null ? (
            <div className="space-y-2 text-sm text-text-primary" role="status">
              <p>{rich(tx("Compounded: {value} a year. Average-times-252 shortcut: {shortcut}. You guessed {guess} %."), { value: <strong>{pct(annualisedReturn(book))}</strong>, shortcut: pct(arithmeticAnnual(book)), guess })}</p>
              <label className="block text-xs text-text-secondary">
                {fill(tx("Remove your {n} best days"), { n: dropBest })}
                <input type="range" min={0} max={Math.min(10, Math.floor(days / 4))} value={dropBest} onChange={(e) => setDropBest(Number(e.target.value))}
                  className="mt-1 w-full accent-[rgb(var(--c-accent))]" aria-label={tx("Best days removed")} />
              </label>
              <p>{rich(tx("Without them: {value} a year. A few days carry much of any record."), { value: <strong>{pct(annualisedReturn(kept))}</strong> })}</p>
            </div>
          ) : null}
        </>
      )}
    </Lesson>
  );
}

/** 2. Variance and the square root of 252. */
export function VolatilityLesson(p: StationProps) {
  const tx = useTx();
  const { book, loading, days } = useOwnSeries();
  const [span, setSpan] = useState(5);
  const guess = p.state.answers["lesson-vol"];
  const spanned = useMemo(() => {
    const out: number[] = [];
    for (let i = 0; i + span <= book.length; i += span) out.push(book.slice(i, i + span).reduce((a, r) => a * (1 + r), 1) - 1);
    return out;
  }, [book, span]);
  const daily = annualisedVolatility(book, 1);
  return (
    <Lesson
      id="vol" title={tx("2. Variance and the square root of 252")}
      misconception={tx("yearly volatility is daily volatility times 252.")}
      idea={tx("Independent days add up their variances, not their sizes. So the spread of k days is the daily spread times √k, and a year (252 days) is √252 ≈ 15.9 times the daily spread.")}
      formula={tx("σ_year = σ_day × √252")}
      tex={tx(String.raw`\sigma_{\text{year}} = \sigma_{\text{day}} \cdot \sqrt{252}`)}
      symbols={[["σ_day", tx("sample standard deviation of daily returns (N − 1 in the denominator)")], ["√252", tx("square root of the trading days in a year")]]}
      sourceName="annualised_volatility"
      quiz={{
        question: tx("Daily volatility is 1 %. Roughly what is the yearly volatility?"),
        options: ["252 %", tx("About 16 %"), tx("About 4 %")],
        correct: 1,
        explanation: tx("1 % × √252 ≈ 15.9 %. Multiplying by 252 would assume every day moves the same way."),
      }}
    >
      {days < 30 ? <NoData loading={loading} days={days} need={30} /> : (
        <>
          <Guess id="lesson-vol" {...p} min={0} max={60} step={1} unit={tx(" % a year")} label={tx("Guess your book's yearly volatility")} />
          {guess != null ? (
            <div className="space-y-2 text-sm text-text-primary" role="status">
              <p>{rich(tx("Daily spread {daily}; × √252 gives {value} a year. You guessed {guess} %."), { daily: pct(daily), value: <strong>{pct(annualisedVolatility(book))}</strong>, guess })}</p>
              <label className="block text-xs text-text-secondary">
                {fill(tx("Look at {n}-day blocks instead"), { n: span })}
                <input type="range" min={1} max={21} value={span} onChange={(e) => setSpan(Number(e.target.value))}
                  className="mt-1 w-full accent-[rgb(var(--c-accent))]" aria-label={tx("Block length in days")} />
              </label>
              <p>
                {fill(tx("Measured on {n}-day blocks: {blocks}. The √ rule predicts {rule}. They agree when days are roughly independent; a gap shows days that follow each other."), { n: span, blocks: pct(annualisedVolatility(spanned, 252 / span)), rule: pct(annualisedVolatility(book)) })}
              </p>
            </div>
          ) : null}
        </>
      )}
    </Lesson>
  );
}

/** 3. OLS beta, alpha and R². */
export function BetaLesson(p: StationProps) {
  const tx = useTx();
  const { book, bench, loading, days } = useOwnSeries();
  const [window, setWindow] = useState(0);
  const n = window === 0 ? days : Math.min(window, days);
  const fit = useMemo(() => ols(book.slice(-n), bench.slice(-n)), [book, bench, n]);
  const guess = p.state.answers["lesson-beta"];
  return (
    <Lesson
      id="beta" title={tx("3. Beta, alpha and R²")}
      misconception={tx("a positive alpha number means skill.")}
      idea={tx("Regress your daily return on the benchmark's: the slope is how much of the market's move you took (beta), the intercept is what is left over (alpha). R² says how much of your ups and downs the market explains.")}
      formula="rₚ = α + β · r_b + ε"
      tex={tx(String.raw`r_{p,t} = \alpha + \beta \, r_{b,t} + \varepsilon_t`)}
      symbols={[["rₚ", tx("your daily return")], ["r_b", tx("the benchmark's daily return")], ["β", tx("slope: sensitivity to the benchmark")], ["α", tx("intercept: return not explained by the benchmark, per day")], ["ε", tx("the part neither explains")]]}
      sourceName="beta"
      quiz={{
        question: tx("Your alpha is +2 % a year with a standard error of 3 %. What can you say?"),
        options: [tx("You beat the market"), tx("It is well within noise"), tx("The market is wrong")],
        correct: 1,
        explanation: tx("An estimate smaller than its own standard error cannot be told from zero. Alpha needs years of data to stand out."),
      }}
    >
      {days < 30 ? <NoData loading={loading} days={days} need={30} /> : (
        <>
          <Guess id="lesson-beta" {...p} min={0} max={2} step={0.1} unit={tx(" beta")} label={tx("Guess your book's beta to the benchmark")} />
          {guess != null && fit ? (
            <div className="space-y-2 text-sm text-text-primary" role="status">
              <p>
                {rich(tx("β = {beta} (± {se}), R² = {r2}, α = {alpha} a year over {n} days. You guessed {guess}."), {
                  beta: <strong>{formatNumber(fit.beta, { digits: 2 })}</strong>, se: formatNumber(fit.seBeta, { digits: 2 }),
                  r2: formatNumber(fit.r2, { digits: 2 }), alpha: pct(fit.alpha * 252), n: fit.n, guess: guess.toLocaleString(APP_LOCALE),
                })}
              </p>
              <label className="block text-xs text-text-secondary">
                {window === 0 ? tx("Use all days") : fill(tx("Use the last {n} days"), { n: window })}
                <input type="range" min={0} max={Math.min(days, 500)} step={10} value={window} onChange={(e) => setWindow(Number(e.target.value))}
                  className="mt-1 w-full accent-[rgb(var(--c-accent))]" aria-label={tx("Window length in days")} />
              </label>
              <p className="text-xs text-text-secondary">{tx("Shorten the window and watch alpha jump around while beta barely moves: beta is well measured, alpha is not.")}</p>
            </div>
          ) : null}
        </>
      )}
    </Lesson>
  );
}
