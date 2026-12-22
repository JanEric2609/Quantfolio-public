# Planted-signal control: what the gates find and what they miss

Run on 23 December 2026 (roadmap L-E7) with `python scripts/planted_signal_control.py --draws 1000`. Each gate's own
code ran on made-up Gaussian noise plus an edge of known size; `t` is the t-statistic of that edge on the gate's own
sample. `t = 0` is no edge, so its "adopted" share is the false adoption rate.

| gate | check | t = 0 | t = 1.5 | t = 2.5 | t = 4 |
|---|---|---|---|---|---|
| desk cell (100 trades) | adopted | 0 % | 16 % | 49 % | 91 % |
| desk cell (100 trades) | mean above zero | 49 % | 92 % | 99 % | 100 % |
| desk cell (100 trades) | Holm-adjusted p | 0 % | 16 % | 49 % | 91 % |
| desk cell (100 trades) | beats placebo | 13 % | 61 % | 89 % | 100 % |
| forward-lab signal (1 year) | adopted | 0 % | 0 % | 4 % | 36 % |
| ladder candidate (1 year) | adopted | 0 % | 12 % | 39 % | 85 % |
| advisor promotion (one look, 1 year) | adopted | 0 % | 7 % | 22 % | 71 % |

## Reading

* No gate adopted noise in 1,000 tries. The price is missed edges: an edge at `t = 2.5`, which a single ordinary test
  would call clear, is adopted less than half the time by every gate.
* The forward lab is the strictest: with ten signals judged together by e-BH, one year is not enough even for a strong
  edge. Read "no signal passes" there as "not yet", not as "no signal".
* On the desk the Holm step decides; the mean and placebo checks reject almost nothing it would let through. The placebo
  check passes 13 % of no-edge cells because a net result of zero after costs already means a small gross edge.

## What each gate is measured against

| gate | yardstick |
|---|---|
| forward lab | dollar-neutral long minus short returns, so market drift cancels |
| ladder | paper return minus lagged beta times MSCI World in EUR |
| advisor promotion | forecast loss of the challenger against the champion on the same dates |
| desk | net EUR per trade against a coin-flip placebo, not against MSCI World (short holds, by design) |

No gate is fed raw absolute returns where a benchmark applies.

## Limits

Gaussian, independent noise. Real trade results have fatter tails and share days, so real adoption rates are likely
lower. The ladder's harm test and drawdown bands, the advisor's later looks and guardrails, and the forward lab's
robustness checks are not simulated.
