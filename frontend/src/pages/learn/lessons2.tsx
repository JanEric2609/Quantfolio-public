import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { APP_LOCALE, formatCurrency, formatNumber } from "../../lib/format";
import { fill, useTx } from "../../lib/pageText";
import { rich } from "./rich";
import { Guess, type StationProps } from "./stations";
import { Lesson } from "./Lesson";
import { NoData, pct, useOwnSeries } from "./lessons";
import { bestOfK, bootstrapFan, eProcess, neweyWestT, sampleCov, sampleStd, shrinkToDiagonal, walkForward } from "./lessonMath";

const SLIDER = "mt-1 w-full accent-[rgb(var(--c-accent))]";

/** Your book's daily return minus the benchmark's, the series every test below looks at. */
function useExcess() {
  const s = useOwnSeries();
  const excess = useMemo(() => s.book.map((r, i) => r - s.bench[i]), [s.book, s.bench]);
  return { ...s, excess };
}

/** 4. Standard errors and the t-statistic. */
export function TStatLesson(p: StationProps) {
  const tx = useTx();
  const { excess, loading, days } = useExcess();
  const [window, setWindow] = useState(0);
  const x = window === 0 ? excess : excess.slice(-window);
  const m = x.length ? x.reduce((a, b) => a + b, 0) / x.length : 0;
  const se = x.length ? sampleStd(x) / Math.sqrt(x.length) : 0;
  const guess = p.state.answers["lesson-tstat"];
  return (
    <Lesson
      id="tstat" title={tx("4. Standard errors and the t-statistic")}
      misconception={tx("a positive average means the effect is real.")}
      idea={tx("An average of noisy numbers is itself noisy. The standard error says by how much; the t-statistic says how many standard errors the average sits from zero. Below about 2, zero is a fair explanation.")}
      formula={tx("t = mean(x) / ( sd(x) / √N )")}
      tex={tx(String.raw`t = \frac{\bar{x}}{\operatorname{sd}(x) / \sqrt{N}}`)}
      symbols={[["x", tx("daily excess return over the benchmark")], ["sd(x)", tx("sample standard deviation")], ["N", tx("number of days")], ["sd/√N", tx("the standard error of the mean")]]}
      sourceName="diebold_mariano_nonoverlapping"
      quiz={{
        question: tx("You have 4 times as many days. Roughly what happens to the standard error of the mean?"),
        options: [tx("It halves"), tx("It quarters"), tx("It stays the same")],
        correct: 0,
        explanation: tx("The standard error falls with √N. Four times the data halves it, which is why a skill needs years, not months, to show."),
      }}
    >
      {days < 30 ? <NoData loading={loading} days={days} need={30} /> : (
        <>
          <Guess id="lesson-tstat" {...p} min={-4} max={4} step={0.5} unit=" t" label={tx("Guess the t-statistic of your excess return over the benchmark")} />
          {guess != null ? (
            <div className="space-y-2 text-sm text-text-primary" role="status">
              <p>{rich(tx("Mean {mean} a year over {n} days, standard error {se}: t = {t}. You guessed {guess}."), { mean: pct(m * 252), n: x.length, se: pct(se * 252), t: <strong>{formatNumber(se ? m / se : 0, { digits: 2 })}</strong>, guess: guess.toLocaleString(APP_LOCALE) })}</p>
              <label className="block text-xs text-text-secondary">
                {window === 0 ? tx("Use all days") : fill(tx("Use the last {n} days"), { n: window })}
                <input type="range" min={0} max={Math.min(days, 500)} step={10} value={window} onChange={(e) => setWindow(Number(e.target.value))} className={SLIDER} aria-label={tx("Window length in days")} />
              </label>
            </div>
          ) : null}
        </>
      )}
    </Lesson>
  );
}

/** 5. Overlapping returns and Newey-West. */
export function NeweyWestLesson(p: StationProps) {
  const tx = useTx();
  const { excess, loading, days } = useExcess();
  const [lags, setLags] = useState(5);
  const guess = p.state.answers["lesson-nw"];
  return (
    <Lesson
      id="nw" title={tx("5. Overlapping returns and Newey-West")}
      misconception={tx("a thousand overlapping observations are a thousand pieces of evidence.")}
      idea={tx("A 21-day return measured every day shares 20 of its 21 days with the day before. The numbers move together, so you have far fewer independent observations than rows. Newey-West widens the standard error to account for it.")}
      formula={tx("long-run variance = γ₀ + 2 Σₖ (1 − k/(L+1)) γₖ")}
      tex={tx(String.raw`\hat\sigma^2_{\text{long-run}} = \hat\gamma_0 + 2 \sum_{k=1}^{L} \Big(1 - \frac{k}{L+1}\Big)\hat\gamma_k`)}
      symbols={[["γₖ", tx("covariance of the series with itself k days earlier")], ["L", tx("number of lags allowed")], ["1 − k/(L+1)", tx("Bartlett weight: far lags count less")]]}
      sourceName="newey_west_t_stat"
      quiz={{
        question: tx("Daily rows overlap by 20 of 21 days. The honest t-statistic, compared with the naive one, is usually…"),
        options: [tx("The same"), tx("Smaller"), tx("Larger")],
        correct: 1,
        explanation: tx("Positive autocorrelation makes the naive standard error too small, so the naive t is too large. Newey-West pulls it back."),
      }}
    >
      {days < 30 ? <NoData loading={loading} days={days} need={30} /> : (
        <>
          <Guess id="lesson-nw" {...p} min={0} max={20} step={1} unit={tx(" lags")} label={tx("How many lags would you allow for daily excess returns?")} />
          {guess != null ? (
            <div className="space-y-2 text-sm text-text-primary" role="status">
              <p>{rich(tx("t with no correction: {plain}. With {lags} lags: {corrected}. You chose {guess}."), { plain: <strong>{formatNumber(neweyWestT(excess, 0), { digits: 2 })}</strong>, lags, corrected: <strong>{formatNumber(neweyWestT(excess, lags), { digits: 2 })}</strong>, guess })}</p>
              <label className="block text-xs text-text-secondary">
                {fill(tx("Lags: {n}"), { n: lags })}
                <input type="range" min={0} max={30} value={lags} onChange={(e) => setLags(Number(e.target.value))} className={SLIDER} aria-label={tx("Lags")} />
              </label>
              <p className="text-xs text-text-secondary">{tx("Daily returns are close to independent, so little changes here. Run the same on a 21-day forward return and it changes a lot.")}</p>
            </div>
          ) : null}
        </>
      )}
    </Lesson>
  );
}

/** 6. Testing many things and t ≥ 3. Needs no data of yours: it is a simulation of nothing. */
export function MultipleTestingLesson(p: StationProps) {
  const tx = useTx();
  const [k, setK] = useState(50);
  const guess = p.state.answers["lesson-multi"];
  const best = useMemo(() => bestOfK(k, 250), [k]);
  return (
    <Lesson
      id="multi" title={tx("6. Testing many things, and why t must reach 3")}
      misconception={tx("the best of many tries is a discovery.")}
      idea={tx("Try 100 strategies that have no edge at all and a few will show t above 2 by luck. The more you try, the higher the best one looks. A bar of 3 and a count of how many things were tried keep luck from passing.")}
      formula={tx("E[max of k noise t-stats] ≈ √(2 ln k)")}
      tex={tx(String.raw`\mathbb{E}\Big[\max_{i \le k} t_i\Big] \approx \sqrt{2 \ln k}`)}
      symbols={[["k", tx("number of strategies tried")], ["t", tx("t-statistic of one strategy's mean return")], ["ln k", tx("natural logarithm of k")]]}
      sourceName="deflated_sharpe_ratio"
      quiz={{
        question: tx("You try 200 strategies with zero true edge. The best one has t = 2.5. Is it skill?"),
        options: [tx("Yes, t above 2"), tx("No, the best of 200 noise strategies usually reaches that"), tx("Cannot tell without a chart")],
        correct: 1,
        explanation: tx("√(2 ln 200) ≈ 3.3. A best-of-200 of pure noise often tops 2.5, which is why the gate counts trials."),
      }}
    >
      <Guess id="lesson-multi" {...p} min={0} max={5} step={0.5} unit=" t" label={tx("Best t among 50 strategies that all have zero edge?")} />
      {guess != null ? (
        <div className="space-y-2 text-sm text-text-primary" role="status">
          <p>{rich(tx("Simulated: best of {k} no-edge strategies over 250 days has t = {t}. Rule of thumb {rule}. You guessed {guess}."), { k, t: <strong>{formatNumber(best, { digits: 2 })}</strong>, rule: formatNumber(Math.sqrt(2 * Math.log(Math.max(k, 2))), { digits: 2 }), guess: guess.toLocaleString(APP_LOCALE) })}</p>
          <label className="block text-xs text-text-secondary">
            {fill(tx("Strategies tried: {k}"), { k })}
            <input type="range" min={1} max={500} value={k} onChange={(e) => setK(Number(e.target.value))} className={SLIDER} aria-label={tx("Strategies tried")} />
          </label>
        </div>
      ) : null}
    </Lesson>
  );
}

/** 7. Out-of-sample and walk-forward. */
export function WalkForwardLesson(p: StationProps) {
  const tx = useTx();
  const { excess, loading, days } = useExcess();
  const [train, setTrain] = useState(60);
  const guess = p.state.answers["lesson-wf"];
  const w = useMemo(() => walkForward(excess, train, 20), [excess, train]);
  return (
    <Lesson
      id="wf" title={tx("7. Out-of-sample and walk-forward")}
      misconception={tx("a rule that fitted the past will work on the future.")}
      idea={tx("Pick a rule on a stretch of history, then score it only on the next stretch it has never seen, and roll forward. The in-sample score is always flattering; only the out-of-sample score is evidence.")}
      formula={tx("rule: follow the sign of the trailing mean over the last T days")}
      tex={tx(String.raw`\text{position}_t = \operatorname{sign}\Big(\frac{1}{T}\sum_{s=t-T}^{t-1} x_s\Big)`)}
      symbols={[["T", tx("training window, in days")], [tx("in-sample"), tx("the same days that chose the rule")], [tx("out-of-sample"), tx("the 20 days after, unseen when the rule was chosen")]]}
      sourceName="walk_forward_splits"
      quiz={{
        question: tx("A rule earns 12 % a year on the data it was tuned on and 0 % on new data. Which number do you believe?"),
        options: ["12 %", "0 %", tx("The average, 6 %")],
        correct: 1,
        explanation: tx("Tuning chooses the rule that fits that data, noise included. The new-data figure is the honest estimate."),
      }}
    >
      {days < 120 ? <NoData loading={loading} days={days} need={120} /> : (
        <>
          <Guess id="lesson-wf" {...p} min={-10} max={20} step={1} unit={tx(" % a year")} label={tx("Guess the out-of-sample return of 'follow your own recent trend'")} />
          {guess != null ? (
            <div className="space-y-2 text-sm text-text-primary" role="status">
              <p>{rich(tx("In-sample: {inside} a year. Out-of-sample, over {folds} folds: {outside}. You guessed {guess} %."), { inside: <strong>{pct(w.inSample * 252)}</strong>, folds: w.folds, outside: <strong>{pct(w.outSample * 252)}</strong>, guess })}</p>
              <label className="block text-xs text-text-secondary">
                {fill(tx("Training window: {n} days"), { n: train })}
                <input type="range" min={20} max={Math.min(250, days - 40)} step={10} value={train} onChange={(e) => setTrain(Number(e.target.value))} className={SLIDER} aria-label={tx("Training window in days")} />
              </label>
            </div>
          ) : null}
        </>
      )}
    </Lesson>
  );
}

/** 8. The ladder's e-process as a betting game. */
export function EProcessLesson(p: StationProps) {
  const tx = useTx();
  const { excess, loading, days } = useExcess();
  const [lambda, setLambda] = useState(0.5);
  const e = useMemo(() => eProcess(excess, lambda), [excess, lambda]);
  const last = e.length ? e[e.length - 1] : 1;
  const guess = p.state.answers["lesson-eproc"];
  return (
    <Lesson
      id="eproc" title={tx("8. The ladder's e-process as a betting game")}
      misconception={tx("you must fix the sample size before you may look.")}
      idea={tx("Start with 1 euro and bet a fixed share of it each day that your excess return is positive. If there is no edge the wealth drifts down; if there is one it compounds. Reaching 20 euros is a rare event under no edge (1 in 20 at most), so you may look every day.")}
      formula={tx("Eₜ = Eₜ₋₁ · (1 + λ · yₜ),   yₜ = clip(xₜ / σₜ, ±3) / 3")}
      tex={tx(String.raw`E_t = E_{t-1}\,(1 + \lambda\, y_t), \qquad y_t = \tfrac{1}{3}\operatorname{clip}(x_t / \sigma_t,\, \pm 3)`)}
      symbols={[["Eₜ", tx("your wealth after day t")], ["λ", tx("share of wealth bet, between 0 and 1")], ["xₜ", tx("excess return on day t")], ["σₜ", tx("volatility estimated from earlier days only")]]}
      sourceName="e_processes"
      quiz={{
        question: tx("Under no edge, how often can a betting wealth that starts at 1 ever reach 20?"),
        options: [tx("At most 1 time in 20"), tx("About half the time"), tx("Never")],
        correct: 0,
        explanation: tx("Ville's inequality: a fair-or-worse bet reaches 20 with probability at most 1/20, however often you look. That is what lets the ladder check every night."),
      }}
    >
      {days < 60 ? <NoData loading={loading} days={days} need={60} /> : (
        <>
          <Guess id="lesson-eproc" {...p} min={0} max={20} step={1} unit={tx(" € after betting")} label={tx("Start with 1 €: where does betting on your excess return end up?")} />
          {guess != null ? (
            <div className="space-y-2 text-sm text-text-primary" role="status">
              <p>{rich(tx("1 € became {value} over {days} days at λ = {lambda}. The ladder's bar starts at 10 € for the 10 % stage and 40 € for the next. You guessed {guess} €."), { value: <strong>{formatCurrency(last, "EUR", { digits: 2 })}</strong>, days, lambda: formatNumber(lambda, { digits: 1 }), guess })}</p>
              <label className="block text-xs text-text-secondary">
                {fill(tx("Share bet λ: {lambda}"), { lambda: formatNumber(lambda, { digits: 1 }) })}
                <input type="range" min={0.1} max={0.9} step={0.1} value={lambda} onChange={(e) => setLambda(Number(e.target.value))} className={SLIDER} aria-label={tx("Share of wealth bet")} />
              </label>
              <p className="text-xs text-text-secondary">{tx("Betting more makes a real edge pay faster and a missing one cost faster. The ladder averages several sizes so it need not guess.")}</p>
            </div>
          ) : null}
        </>
      )}
    </Lesson>
  );
}

/** 9. Covariance shrinkage. The two series are the reader's book and its benchmark. */
export function ShrinkageLesson(p: StationProps) {
  const tx = useTx();
  const { book, bench, loading, days } = useOwnSeries();
  const [s, setS] = useState(0.3);
  const guess = p.state.answers["lesson-shrink"];
  const cov = useMemo(() => {
    if (book.length < 30) return null;
    return [[sampleCov(book, book), sampleCov(book, bench)], [sampleCov(book, bench), sampleCov(bench, bench)]];
  }, [book, bench]);
  const sh = cov ? shrinkToDiagonal(cov, s) : null;
  const corr = (c: number[][]) => c[0][1] / Math.sqrt(c[0][0] * c[1][1]);
  return (
    <Lesson
      id="shrink" title={tx("9. Covariance shrinkage")}
      misconception={tx("the sample covariance matrix is the truth.")}
      idea={tx("With many assets and little history, the sample correlations are noisy and the optimiser bets on the noise. Shrinkage pulls every correlation part-way toward zero, trading a little bias for much less noise.")}
      formula={tx("Σ_shrunk = (1 − s) · S + s · diag(S)")}
      tex={tx(String.raw`\hat\Sigma_{\text{shrunk}} = (1 - s)\, S + s \, \operatorname{diag}(S)`)}
      symbols={[["S", tx("sample covariance matrix")], ["diag(S)", tx("its diagonal: the variances only")], ["s", tx("shrinkage, between 0 and 1; Ledoit-Wolf picks it from the data")]]}
      sourceName="shrunk_covariance"
      quiz={{
        question: tx("50 assets, 60 days of returns. Why is the sample covariance matrix a poor input to an optimiser?"),
        options: [tx("It has too few observations for 1,275 numbers"), tx("Returns are not normal"), tx("Assets are too correlated")],
        correct: 0,
        explanation: tx("1,275 distinct covariances are estimated from 60 days. The optimiser then chases estimation noise. Shrinkage damps it."),
      }}
    >
      {days < 60 || !cov || !sh ? <NoData loading={loading} days={days} need={60} /> : (
        <>
          <Guess id="lesson-shrink" {...p} min={-1} max={1} step={0.1} unit={tx(" correlation")} label={tx("Guess the correlation between your book and its benchmark")} />
          {guess != null ? (
            <div className="space-y-2 text-sm text-text-primary" role="status">
              <p>{rich(tx("Sample correlation {sample}; after shrinking by {s}: {shrunk}. You guessed {guess}."), { sample: <strong>{formatNumber(corr(cov), { digits: 2 })}</strong>, s: formatNumber(s, { digits: 1 }), shrunk: <strong>{formatNumber(corr(sh), { digits: 2 })}</strong>, guess: guess.toLocaleString(APP_LOCALE) })}</p>
              <label className="block text-xs text-text-secondary">
                {fill(tx("Shrinkage: {s}"), { s: formatNumber(s, { digits: 1 }) })}
                <input type="range" min={0} max={1} step={0.1} value={s} onChange={(e) => setS(Number(e.target.value))} className={SLIDER} aria-label={tx("Shrinkage")} />
              </label>
              <p className="text-xs text-text-secondary">{tx("Two series are well measured, so the sample value is fine here. The cost shows with dozens of assets.")}</p>
            </div>
          ) : null}
        </>
      )}
    </Lesson>
  );
}

/** 10. Monte Carlo and the fan chart, resampled from the reader's own days. */
export function MonteCarloLesson(p: StationProps) {
  const tx = useTx();
  const { book, loading, days } = useOwnSeries();
  const [years, setYears] = useState(5);
  const guess = p.state.answers["lesson-mc"];
  const fan = useMemo(() => (book.length >= 60 ? bootstrapFan(book, years * 252) : null), [book, years]);
  return (
    <Lesson
      id="mc" title={tx("10. Monte Carlo and the fan chart")}
      misconception={tx("the middle line of a projection is what will happen.")}
      idea={tx("Draw your own past days at random, with replacement, to build many possible futures. The spread of where they end is the fan. It assumes the future resembles the sample, so a short or calm sample gives a fan that is too narrow.")}
      formula={tx("W_T = Π (1 + r*ₜ),  r*ₜ drawn at random from your daily returns")}
      tex={tx(String.raw`W_T = \prod_{t=1}^{T} (1 + r^{*}_t), \qquad r^{*}_t \text{ drawn from your daily returns}`)}
      symbols={[["r*ₜ", tx("a daily return drawn at random from your own history")], ["T", tx("horizon in trading days")], ["W_T", tx("final wealth per 1 € invested")]]}
      sourceName="gbm_fan_projection"
      quiz={{
        question: tx("The 5 % and 95 % lines of a fan chart are…"),
        options: [tx("The worst and best case"), tx("Where 9 in 10 simulated futures end between"), tx("A forecast of next year")],
        correct: 1,
        explanation: tx("Worse and better outcomes exist outside the fan, and the fan itself only reflects the history it was drawn from."),
      }}
    >
      {days < 60 || !fan ? <NoData loading={loading} days={days} need={60} /> : (
        <>
          <Guess id="lesson-mc" {...p} min={0} max={3} step={0.1} unit={tx(" € in 5 years (median)")} label={tx("Guess: 1 € in your book, where is the median after 5 years?")} />
          {guess != null ? (
            <div className="space-y-2 text-sm text-text-primary" role="status">
              <p>{rich(tx("After {years} years per 1 €: median {median}, 9 in 10 paths between {low} and {high}."), { years, median: <strong>{formatCurrency(fan.p50, "EUR", { digits: 2 })}</strong>, low: formatCurrency(fan.p5, "EUR", { digits: 2 }), high: formatCurrency(fan.p95, "EUR", { digits: 2 }) })}</p>
              <label className="block text-xs text-text-secondary">
                {fill(tx("Horizon: {n} years"), { n: years })}
                <input type="range" min={1} max={20} value={years} onChange={(e) => setYears(Number(e.target.value))} className={SLIDER} aria-label={tx("Horizon in years")} />
              </label>
              <p className="text-xs text-text-secondary">{fill(tx("Your history is {days} days. Treat the median as an estimate with its own error, not a promise."), { days })}</p>
            </div>
          ) : null}
        </>
      )}
    </Lesson>
  );
}

interface SaleTax {
  gain_eur: number; teilfreistellung_pct: number; taxable_gain_eur: number; kest_rate: number; soli_rate: number;
  tax_eur: number; estimate: boolean; not_tax_advice: boolean; note: string;
}

/** 11. German tax on a sale. The figure comes from the tax module, never from a copy of its rule. */
export function TaxLesson(p: StationProps) {
  const tx = useTx();
  const [gain, setGain] = useState(2000);
  const guess = p.state.answers["lesson-tax"];
  const tax = useQuery({
    queryKey: ["learn", "sale-tax", "lesson", gain],
    queryFn: () => api<SaleTax>(`/api/learn/sale-tax?proceeds_eur=${8000 + gain}&cost_eur=8000&fund_class=aktien`),
    enabled: guess != null,
  });
  const t = tax.data;
  return (
    <Lesson
      id="tax" title={tx("11. German tax on a sale")}
      misconception={tx("you pay 26.4 % of the gain.")}
      idea={tx("For an equity fund 30 % of the gain is exempt (Teilfreistellung), the rest is taxed at 25 % plus a 5.5 % solidarity surcharge on that tax. So the real rate on the gain is lower than the headline. Your annual saver's allowance reduces it further.")}
      formula={tx("tax = (gain × (1 − 30 %)) × 25 % × (1 + 5.5 %)")}
      tex={tx(String.raw`\text{tax} = \text{gain} \times (1 - 30\,\%) \times 25\,\% \times (1 + 5.5\,\%)`)}
      symbols={[["gain", tx("proceeds minus cost")], ["30 %", tx("partial exemption for equity funds (§20 InvStG)")], ["25 %", tx("flat withholding tax")], ["5.5 %", tx("solidarity surcharge on the tax")]]}
      sourceName="apply_teilfreistellung"
      quiz={{
        question: tx("An equity fund gains 1,000 €. Before any allowance, the tax is closest to…"),
        options: ["264 €", "185 €", "0 €"],
        correct: 1,
        explanation: tx("70 % of 1,000 is 700; × 25 % is 175; plus 5.5 % of that is about 185 €. The allowance may cut it further."),
      }}
    >
      <Guess id="lesson-tax" {...p} min={0} max={800} step={20} unit={tx(" € tax on a 2,000 € gain")} label={tx("Guess the tax on a 2,000 € gain in an equity fund")} />
      {guess != null ? (
        <div className="space-y-2 text-sm text-text-primary" role="status">
          {t ? (
            <p>
              {rich(tx("From the tax module: {tax} on {gain} (taxable after exemption {taxable}). You guessed {guess} €."), {
                tax: <strong>{formatCurrency(t.tax_eur, "EUR", { digits: 0 })}</strong>,
                gain: formatCurrency(t.gain_eur, "EUR", { digits: 0 }),
                taxable: formatCurrency(t.taxable_gain_eur, "EUR", { digits: 0 }),
                guess,
              })}{" "}{t.note}{" "}
              <strong>{tx("Estimate, not tax advice.")}</strong>
            </p>
          ) : <p>{tax.isError ? tx("The tax estimate could not be loaded.") : tx("Calculating.")}</p>}
          <label className="block text-xs text-text-secondary">
            {fill(tx("Gain: {gain}"), { gain: formatCurrency(gain, "EUR", { digits: 0 }) })}
            <input type="range" min={0} max={20000} step={500} value={gain} onChange={(e) => setGain(Number(e.target.value))} className={SLIDER} aria-label={tx("Gain in euro")} />
          </label>
        </div>
      ) : null}
    </Lesson>
  );
}


