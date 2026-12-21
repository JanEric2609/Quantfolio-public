"""Replay the "strong day, follow it" rule on saved SPY/QQQ 30-minute bars (research only, read only, no network).

    python scripts/desk_replay.py --dump bars.json        # once, on a machine with the Alpaca key
    python scripts/strong_day_replay.py --bars bars.json  # this report

The rule (pre-stated before the result was read, one primary arm; the other arms are context and are not tested):

* sigma = std of the previous 20 daily close-to-close returns; r = (close of the 10:00 bar) / previous close - 1;
* strong day: |r| >= 1.0 sigma. Confirmation: the 10:30 bar closes on the same side of the previous close and has not given
  back more than a quarter of the move. Enter at that 10:30 bar close, in the direction of r (long or short);
* exits, no fixed-time target: stop 0.3 sigma against the entry, trailing stop 0.3 sigma behind the best close once the
  trade is 0.3 sigma in profit; a position still open at the 15:30 bar close is flat there (a CFD day trade). Checked on
  bar closes only (the dump has closes), a stop fills at the worse of the stop and the bar close;
* cost: round-trip spread in bp (default 3, what Tech100 cost on Trading 212 in November), nothing else.

Arms for context: ``all_days`` (same entry and exit on every day, in the direction of r) shows whether the strong-day
filter adds anything; ``fade`` is the opposite direction on strong days; ``follow_90`` (roadmap P5) is the plain baseline the strong-day cell
must beat: on every day, enter at the 11:00 bar close in the direction of the move since the previous close, same stops. Half days and sessions without the needed bars
are skipped. Reports per symbol and pooled: trades, net mean bp, hit rate, payoff, t-statistic, long and short split and
per year. A positive mean is not proof: it is the expectation the forward paper cell is then scored against.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import defaultdict
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
T_OPEN, T_DECIDE, T_CONFIRM, T_LAST = time(9, 30), time(10, 0), time(10, 30), time(15, 30)
T_FOLLOW = time(11, 0)  # the plain baseline enters here, 1.5 hours after the open
K_STRONG, K_STOP, GIVEBACK = 1.0, 0.3, 0.25


def sessions(bars: list[dict]) -> list[tuple[date, dict[time, float]]]:
    by_day: dict[date, dict[time, float]] = defaultdict(dict)
    for b in bars:
        t = b["t"].astimezone(NY)
        if T_OPEN <= t.time() <= T_LAST and b.get("c"):
            by_day[t.date()][t.time()] = float(b["c"])
    return [(d, by_day[d]) for d in sorted(by_day)]


def trade(path: list[float], entry: float, sign: int, stop_frac: float) -> float:
    """Gross return of one trade (signed by the direction) over the closes after the entry; stop and trailing stop."""
    best, stop = 0.0, -stop_frac
    for c in path:
        r = sign * (c / entry - 1)
        if r <= stop:
            return min(stop, r)  # filled at the worse of the stop and the bar close
        best = max(best, r)
        if best >= stop_frac:
            stop = max(stop, best - stop_frac)
    return sign * (path[-1] / entry - 1)


def run(bars: list[dict], cost_bp: float) -> dict[str, list[tuple[date, int, float]]]:
    out: dict[str, list[tuple[date, int, float]]] = {"primary": [], "all_days": [], "fade": [], "follow_90": []}
    closes: list[float] = []
    for d, b in sessions(bars):
        need = [T_OPEN, T_DECIDE, T_CONFIRM, T_LAST]
        if all(k in b for k in need) and closes:
            rets = [math.log(closes[j] / closes[j - 1]) for j in range(max(1, len(closes) - 20), len(closes))]
            sigma = statistics.stdev(rets) if len(rets) >= 20 else None
            prev = closes[-1]
            if sigma and sigma > 0:
                r = b[T_DECIDE] / prev - 1
                sign = 1 if r > 0 else -1 if r < 0 else 0
                entry = b[T_CONFIRM]
                path = [b[k] for k in sorted(b) if k > T_CONFIRM]
                if sign and path:
                    stop = K_STOP * sigma
                    gross = trade(path, entry, sign, stop)
                    net = (gross * 1e4) - cost_bp
                    out["all_days"].append((d, sign, net))
                    strong = abs(r) >= K_STRONG * sigma
                    held = sign * (entry / prev - 1) >= (1 - GIVEBACK) * abs(r)
                    if strong and held:
                        out["primary"].append((d, sign, net))
                    if strong:
                        out["fade"].append((d, -sign, trade(path, entry, -sign, stop) * 1e4 - cost_bp))
        if closes and T_FOLLOW in b and T_LAST in b:
            rets = [math.log(closes[j] / closes[j - 1]) for j in range(max(1, len(closes) - 20), len(closes))]
            sigma = statistics.stdev(rets) if len(rets) >= 20 else None
            r = b[T_FOLLOW] / closes[-1] - 1
            path = [b[k] for k in sorted(b) if k > T_FOLLOW]
            if sigma and sigma > 0 and r and path:
                sign = 1 if r > 0 else -1
                out["follow_90"].append((d, sign, trade(path, b[T_FOLLOW], sign, K_STOP * sigma) * 1e4 - cost_bp))
        if max(b) == T_LAST:
            closes.append(b[T_LAST])
    return out


def stats(rows: list[tuple[date, int, float]]) -> dict:
    v = [x[2] for x in rows]
    if not v:
        return {"n": 0}
    w, lo = [x for x in v if x > 0], [x for x in v if x <= 0]
    sd = statistics.stdev(v) if len(v) > 1 else 0.0
    return {
        "n": len(v), "net_mean_bp": round(statistics.mean(v), 2), "hit": round(len(w) / len(v), 3),
        "avg_win_bp": round(statistics.mean(w), 1) if w else 0, "avg_loss_bp": round(statistics.mean(lo), 1) if lo else 0,
        "t_stat": round(statistics.mean(v) / (sd / math.sqrt(len(v))), 2) if sd else None,
        "total_bp": round(sum(v), 0),
    }


def report(rows_by_arm: dict[str, list[tuple[date, int, float]]]) -> dict:
    rep: dict = {}
    for arm, rows in rows_by_arm.items():
        rep[arm] = stats(rows)
        if arm == "primary":
            rep["primary_long"] = stats([x for x in rows if x[1] > 0])
            rep["primary_short"] = stats([x for x in rows if x[1] < 0])
            by_year: dict[int, list] = defaultdict(list)
            for x in rows:
                by_year[x[0].year].append(x)
            rep["primary_by_year"] = {y: stats(v) for y, v in sorted(by_year.items())}
    return rep


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bars", required=True)
    ap.add_argument("--cost-bp", type=float, default=3.0)
    args = ap.parse_args()
    raw = json.loads(Path(args.bars).read_text())
    pooled: dict[str, list] = defaultdict(list)
    out: dict = {"cost_bp": args.cost_bp}
    for sym, rows in raw.items():
        bars = [{"t": datetime.fromisoformat(r["t"]), "c": float(r["c"])} for r in rows]
        res = run(bars, args.cost_bp)
        out[sym] = report(res)
        for arm, v in res.items():
            pooled[arm] += v
    out["pooled"] = report(pooled)
    out["note"] = "pooled counts SPY and QQQ days as separate trades; they are highly correlated, so read t_stat as optimistic"
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
