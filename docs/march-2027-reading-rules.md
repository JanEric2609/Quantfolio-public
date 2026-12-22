# Reading rules for the March 2027 look at the forward tests

Written on 18 December 2026, **before** any result exists, so that the numbers cannot choose their own yardstick
(roadmap item A9). It covers the three forward tests whose clocks started on 14 December 2026 (A1 slow ETF rules,
A2 regime rule against the jump-model label) and 8 December 2026 (A5 news reaction table). The rules are
frozen here; changing one afterwards is a new trial and has to say so.

## Ground rules for all three

1. **One look.** The analysis runs once, on or after 15 March 2027 (about 13 weeks), on every stored day and item up to
   that date. No day or item is dropped for being inconvenient; a data gap is reported as a gap.
2. **Constants stay put.** Every threshold in `etf_rules.py`, `regime_rule.py` and `news_reaction.py` is the one
   registered on its start date. A change creates a new, separately counted test with its own start date.
3. **"Too early" is a valid answer** and the default. Thirteen weeks cannot settle a slow rule, so each section says
   what a window must contain before it can say anything else.
4. **Nulls are published** with the same weight as hits, in the same table.
5. **Nothing here feeds money.** A test that passes earns a longer, bigger forward test, never an order or a plan
   weight (ADR 0029, the capital ladder).

## A1. Slow ETF rules (`sma10`, `volmom`, `volctl` against buy-and-hold of the benchmark ETF)

The question is the worst fall and volatility, not return. Each rule is compared with holding the same ETF.

* **Stress needed.** The window counts as a test only if buy-and-hold had a peak-to-trough fall of **at least 5 %**
  inside it. Otherwise the answer is "untestable: no stress in the window" and the clock simply keeps running. A rule
  that avoided a fall that never happened proved nothing.
* **Enough decisions.** Fewer than **12 month-end decisions** (a year of forward data) is "too early" for any
  verdict on the rule itself. March 2027 will have about three, so March can only describe; the first real verdict is
  due on the December 2027 look.
* **When a verdict is allowed (December 2027 or later, stress seen):** a rule is *kept running* if its max drawdown
  is smaller than buy-and-hold by at least **2 percentage points** and its return is no more than **3 percentage
  points** below it after the 5 bp costs. It is *retired* if it is not better on drawdown, or if costs and lag cost
  more than 3 points of return. Anything in between is *kept running, undecided*.
* In March, report: days, month-end decisions, buy-and-hold fall, each rule's fall, volatility, return and turnover,
  and say "too early" in the verdict column.

## A2. Plain rule against the jump-model regime label

The protocol is frozen in `regime_rule.py` (VIX above 25 or the benchmark more than 10 % below its 252-day high;
50 % in the risk leg while flagged).

* **Enough days.** At least **60 days in which both flags exist** (the module's `MIN_DAYS`), else "too early".
* **Stress needed.** If neither flag is on for a single day, the answer is "untestable: no stress".
* **The plain rule wins** if its overlay's worst fall is **no more than 1 percentage point worse** than the model's
  overlay **and** it flipped **strictly fewer times**. Reading: the simpler, explainable rule is enough.
* **The jump model wins** if its worst fall is **more than 1 percentage point better** than the plain rule's, whatever
  the flips. The model then keeps the regime chip and the rule stays a shadow.
* **Otherwise a tie**, which keeps the status quo (model drives the chip) and the rule keeps running.
* Always report: days flagged by each, flips, share of days they agree, and the overlay falls and volatilities.

## A5. News reaction table (mean absolute excess move after an event type)

The table is a ranking of **alert importance**, not alpha: how large a move follows each kind of item. It uses the
stored statistic, the mean absolute excess move over the benchmark on day 0, 1 and 2.

* **Enough items.** An event type is read only with at least **30 items** (`MIN_ITEMS`). Smaller types are counts.
* **Bigger than ordinary news.** An event type counts as *moving more than baseline* only if its day-1 mean absolute
  move exceeds the mean over **all** items **and** a bootstrap of its items (10,000 resamples, 95 % interval) keeps the
  lower bound above that baseline **after a Holm correction across all event types read**. Otherwise "no separation".
* **Direction.** A rated direction "agrees" only if, with at least **30 rated items** and the same Holm correction,
  the day-1 agreement share is above 50 % by a binomial test. The expected result is no agreement; that is reported
  as a null.
* **Use of the result.** A type that moves more than baseline may raise its alert rank (never its push level; the alert
  budget stays). A type with no separation keeps its current rank. No type changes any trade, plan or rating.
* **Look-ahead.** Only rows measured under the 17 December 2026 entry rule are used; rows are never re-measured with
  hindsight.
* **Forward time only (21 December 2026).** Only items stored within 24 hours of their publication count
  (`news_reaction.MAX_RECORD_LAG`); the table reports how many later arrivals it left out. A backfilled row was rated
  by a model that may have read the outcome in its training text, so a date-masked rerun of it is not evidence either.
* **Strong-day cell against its baseline (P5).** `scripts/strong_day_replay.py` now reports a `follow_90` arm: on every
  day, enter at the 11:00 New York close in the direction of the move since the previous close, same stops and cost.
  It differs from the cell in three ways at once (entry time, the moment the direction is read, and the strong-day and
  hold gates), and it trades more days, so it is a hurdle for the whole rule, not a test of the filter. The cell has to
  beat it, not only beat zero; if it does not, the verdict is `plain rule wins` and says nothing about why. Whether the
  strong-day filter itself adds anything is read from `all_days` against `primary`, which share entry, exit and cost.
* **Qwen look-ahead (P6).** Every stored wire row is dated after December 2026, which is after the 9B model's
  training cutoff, so a before/after-cutoff comparison has no pre-cutoff arm to read. The test that counts is the
  masked-company rerun (`scripts/headline_neuter_rescore.py`): 46 % hit rate, no name bias (17 December 2026). Rerun it
  on the March rows; a date-masked test alone is not evidence.

## Desk cells: the smallest effect that could be certified

Added on 23 December 2026. The desk cells had already been collecting paper trades by then, so this section takes
nothing from their results: every number follows from the registered test (ADR 0027 and 0028) alone.

* A cell with fewer than **40 closed paper trades** is `too early`. Nothing else is read from it.
* The yardstick is the mean net result per trade divided by its standard deviation (`m / s`). To pass the first Holm
  step the cell needs `p < 0.05 / k`, with `k` cells in its registration (5 first, 8 event). Normal approximation:

| closed trades | first registration (k = 5), even chance / 80 % power | event cells (k = 8), even chance / 80 % power |
|---|---|---|
| 40 | 0.37 / 0.50 | 0.39 / 0.53 |
| 100 | 0.23 / 0.32 | 0.25 / 0.33 |
| 200 | 0.16 / 0.22 | 0.18 / 0.24 |

* "Even chance" is the smallest effect that could be certified at all with any regularity: a true effect of that size
  passes about one time in two. A smaller true effect will almost always read `unresolved`.
* A trading edge after costs of `m / s` above 0.2 would be large. So the expected and honest March answer for most
  cells is `too early` or `unresolved`, never "the rule does not work".
* The registered pass rule (bootstrap, Holm, placebo) decides; this table and the columns below only say what was
  possible. `python scripts/march_review.py` on the app host prints, per cell, the smallest certifiable mean in EUR at
  the current spread, the trades needed and the years left at the current rate. The Signals page shows the last one.
* A long position earns the market's usual rise without skill. Beside each mean stands the mean with an assumed
  7 % a year of that rise taken out (added for shorts). A cell whose mean is positive only with it is not evidence
  of an edge. This reading is not part of the registered pass rule.
* Verdict words for desk cells: `too early`, `unresolved`, `failing`, `passing`. On the app screens `unresolved` is
  shown as `not significant`.

## What the March write-up must contain

A table per test with the window, the counts that gate it, the result in plain words and one of
`too early`, `untestable (no stress)`, `no separation`, `kept running`, `retired`, `plain rule wins`,
`jump model wins` or `tie`. The January look at the same tests, if any, is a progress note and carries no verdict.
