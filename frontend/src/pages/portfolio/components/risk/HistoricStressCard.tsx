import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../../../lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "../../../../components/ui/card";
import { Skeleton } from "../../../../components/ui/skeleton";
import { formatCurrency, formatPercent } from "../../../../lib/format";
import { useTx } from "../../../../lib/pageText";

export interface BookStress {
  available: boolean;
  reason?: string;
  value_eur?: number;
  usd_share?: number;
  scenarios?: {
    id: string; label: string; shock: number; loss_eur: number; value_after_eur: number;
    source?: "measured" | "rounded"; rounded_shock?: number | null; series?: string | null;
    peak?: string | null; trough?: string | null;
  }[];
  fx?: { id: string; label: string; change_eur: number }[];
  concentration?: {
    available: boolean; holdings?: number; top1_weight?: number; top3_weight?: number; effective_holdings?: number;
    largest_is_fund?: boolean; note?: string;
    shocks?: { id: string; label: string; weight: number; shock: number; loss_eur: number; kind?: string; name?: string }[];
  };
  ladder?: { fall: number; loss_eur: number }[];
  saving_per_year_eur?: number | null;
  fall_equal_to_a_year_of_saving?: number | null;
  reverse?: { contributions_eur: number; fall_to_money_in: number; already_below: boolean } | null;
  note?: string;
}

export interface BookReplay {
  available: boolean;
  episodes?: {
    id: string; label: string; available: boolean; book_fall?: number | null; worst_day?: number | null; worst_week?: number | null;
    days_peak_to_recovery?: number | null; own_history_share?: number; proxy_share?: number; uncovered_share?: number;
  }[];
  note?: string;
}

export interface BookTail {
  available: boolean; reason?: string; days?: number; history_years?: number; note?: string; own_history_share?: number; uncovered_share?: number;
  rows?: { measure: string; confidence: number; one_day: number; low: number; high: number; one_day_eur: number; low_eur: number; high_eur: number; tail_days?: number; tail_spells?: number }[];
  backtest_95?: { days: number; breaches: number; expected: number; p_value: number | null; p_value_block?: number } | null;
  backtest_975?: { days: number; breaches: number; expected: number; p_value: number | null; p_value_block?: number } | null;
}

export interface BookFactors {
  available: boolean; note?: string;
  market?: { book_sensitivity: number; covered_share: number; rows: { fall: number; loss_eur: number; loss_pct: number }[] } | null;
  everything_at_once?: { together_pct: number; measured_pct: number; together_eur: number; measured_eur: number; diversification_worth_pct: number | null } | null;
  backtest?: { days: number; inside_share: number; claimed_share: number; standard_error: number; big_days: number; big_inside: number; big_falls_worse: number } | null;
  reverse?: {
    min_windows: number;
    scenarios: { loss: number; windows: number; rows: { name: string; move: number; loss_eur: number; seen_move: number | null }[] }[];
  } | null;
}

const eur = (v: number) => formatCurrency(v, "EUR");

/** Known bad markets in euros, a dollar move, and the fall back to the money put in. */
export function HistoricStressCard() {
  const tx = useTx();
  /** Translate a sentence with ``{name}`` slots: the template is looked up, then the values are put in. */
  const f = (en: string, vars: Record<string, string | number> = {}) =>
    Object.entries(vars).reduce((acc, [k, v]) => acc.split(`{${k}}`).join(String(v)), tx(en));
  const q = useQuery({ queryKey: ["portfolio", "stress"], queryFn: () => api<BookStress>("/api/portfolio/stress"), staleTime: 3600_000 });
  const replay = useQuery({ queryKey: ["portfolio", "stress-replay"], queryFn: () => api<BookReplay>("/api/portfolio/stress/replay"), staleTime: 3600_000 });
  const tail = useQuery({ queryKey: ["portfolio", "stress-tail"], queryFn: () => api<BookTail>("/api/portfolio/stress/tail"), staleTime: 3600_000 });
  const factors = useQuery({ queryKey: ["portfolio", "stress-factors"], queryFn: () => api<BookFactors>("/api/portfolio/stress/factors"), staleTime: 3600_000 });
  const fx5 = factors.data?.available ? factors.data : null;
  const t = tail.data?.available ? tail.data : null;
  const d = q.data;
  const rows = replay.data?.available ? (replay.data.episodes ?? []).filter((e) => e.available) : [];
  return (
    <Card data-testid="historic-stress">
      <CardHeader className="pb-3">
        <CardTitle className="text-sm font-medium text-text-secondary">{tx("Bad markets in euros")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {q.isLoading ? (
          <Skeleton className="h-32 w-full rounded-md" />
        ) : q.isError ? (
          <p role="alert" className="text-xs text-text-muted">{tx("The scenarios could not be loaded. Reload to try again.")}</p>
        ) : !d?.available ? (
          <p className="text-xs text-text-muted">{d?.reason ? tx(d.reason) : tx("Needs synced securities.")}</p>
        ) : (
          <>
            <ul className="divide-y divide-border">
              {d.scenarios?.map((s) => (
                <li key={s.id} className="flex items-baseline justify-between gap-3 py-2 text-sm first:pt-0">
                  <span className="min-w-0 text-text-primary">
                    {tx(s.label)} <span className="text-text-muted">({formatPercent(s.shock)})</span>
                    {s.source === "measured" ? (
                      <span className="block text-[11px] text-text-muted" data-testid={`measured-${s.id}`}>
                        {f("Measured on {series}, {peak} to {trough}", { series: s.series ?? "", peak: s.peak ?? "", trough: s.trough ?? "" })}
                        {s.rounded_shock != null && Math.abs(s.rounded_shock - s.shock) >= 0.01
                          ? f("; the old rounded figure was {pct}", { pct: formatPercent(s.rounded_shock) }) : ""}
                      </span>
                    ) : s.id !== "mild" ? (
                      <span className="block text-[11px] text-text-muted">{tx("Rounded figure: our history does not reach back this far")}</span>
                    ) : null}
                  </span>
                  <span className="shrink-0 font-mono tabular-nums text-danger">-{eur(s.loss_eur)}</span>
                </li>
              ))}
              {d.fx?.map((f_) => (
                <li key={f_.id} className="flex items-baseline justify-between gap-3 py-2 text-sm">
                  <span className="min-w-0 truncate text-text-primary">{tx(f_.label)}</span>
                  <span className={`shrink-0 font-mono tabular-nums ${f_.change_eur < 0 ? "text-danger" : "text-success"}`}>
                    {f_.change_eur > 0 ? "+" : ""}{eur(f_.change_eur)}
                  </span>
                </li>
              ))}
            </ul>
            {d.reverse ? (
              <p className="text-sm text-text-primary" data-testid="reverse-stress">
                {d.reverse.already_below
                  ? f("You have put in {amount} in total (the starting value plus later deposits). The book is worth less than that today.", { amount: eur(d.reverse.contributions_eur) })
                  : f("You have put in {amount} in total (the starting value plus later deposits). A fall of {pct} would wipe out everything the book has earned.", { amount: eur(d.reverse.contributions_eur), pct: formatPercent(d.reverse.fall_to_money_in) })}
              </p>
            ) : null}
            {d.ladder && d.ladder.length > 0 ? (
              <div data-testid="loss-ladder" className="space-y-1 border-t border-border pt-3">
                <p className="text-xs font-medium text-text-secondary">{tx("What a fall would cost")}</p>
                <p className="text-sm text-text-primary">
                  {d.ladder.map((r) => `${formatPercent(-r.fall)}: -${eur(r.loss_eur)}`).join("  ·  ")}
                </p>
                {d.fall_equal_to_a_year_of_saving != null ? (
                  <p className="text-sm text-text-primary" data-testid="year-of-saving">
                    {f("A fall of {pct} would cost as much as a year of your saving ({amount} a year at the pace since tracking began).", { pct: formatPercent(d.fall_equal_to_a_year_of_saving), amount: eur(d.saving_per_year_eur ?? 0) })}
                  </p>
                ) : null}
              </div>
            ) : null}
            {t?.rows ? (
              <div data-testid="tail-risk" className="space-y-1 border-t border-border pt-3">
                <p className="text-xs font-medium text-text-secondary">{f("A bad day, with a range ({years} years of today's weights)", { years: t.history_years ?? "" })}</p>
                <ul className="divide-y divide-border">
                  {t.rows.map((r) => (
                    <li key={`${r.measure}-${r.confidence}`} className="flex items-baseline justify-between gap-3 py-1.5 text-sm">
                      <span className="text-text-primary">
                        {f(r.measure === "VaR" ? "Loss on the worst {pct} of days" : "Average loss on the worst {pct} of days", { pct: formatPercent(1 - r.confidence) })}
                        {r.measure === "VaR" && r.tail_days != null ? (
                          <span className="block text-[11px] text-text-muted">{f("Rests on {days} bad days in {spells} separate spells", { days: r.tail_days, spells: r.tail_spells ?? 0 })}</span>
                        ) : null}
                      </span>
                      <span className="shrink-0 font-mono tabular-nums text-danger">
                        {formatPercent(r.one_day)} <span className="text-text-muted">({formatPercent(r.low)} to {formatPercent(r.high)})</span>
                      </span>
                    </li>
                  ))}
                </ul>
                {([[t.backtest_95, 95, "tail-backtest"], [t.backtest_975, 97.5, "tail-backtest-975"]] as const).map(([bt, level, id]) => bt ? (
                  <p key={id} className="text-[11px] text-text-muted" data-testid={id}>
                    {f("Check: a rolling {level}% loss limit was exceeded on {n} of {days} days (about {exp} expected)", { level: level.toLocaleString(), n: bt.breaches, days: bt.days, exp: Math.round(bt.expected) })}
                    {bt.p_value != null && bt.p_value < 0.05 && (bt.p_value_block ?? 0) >= 0.05
                      ? tx("; the difference could still be chance, because bad days come in clusters")
                      : bt.p_value != null && bt.p_value < 0.05
                      ? tx(bt.breaches > bt.expected ? "; that is more than chance, so treat the tail numbers as too low" : "; that is fewer than chance, so the tail numbers may be too high")
                      : tx("; consistent with chance")}.
                  </p>
                ) : null)}
                {(t.uncovered_share ?? 0) > 0.0005 ? (
                  <p role="alert" className="text-[11px] text-amber-600" data-testid="tail-uncovered">
                    {f("{pct}% of the book has no price history and is left out of these numbers.", { pct: Math.round((t.uncovered_share ?? 0) * 100) })}
                  </p>
                ) : null}
                {t.own_history_share != null && t.own_history_share < 0.9995 ? (
                  <p className="text-[11px] text-text-muted" data-testid="tail-coverage">
                    {f("{pct}% of the book is on its own prices; the rest follows a stand-in index.", { pct: Math.round(t.own_history_share * 100) })}
                  </p>
                ) : null}
                {t.note ? <p className="text-[11px] italic text-text-muted">{tx(t.note)}</p> : null}
              </div>
            ) : null}
            {fx5 && (fx5.market || fx5.everything_at_once) ? (
              <div data-testid="factor-stress" className="space-y-1 border-t border-border pt-3">
                <p className="text-xs font-medium text-text-secondary">{tx("If the market falls, holding by holding")}</p>
                {fx5.market ? (
                  <>
                    <p className="text-sm text-text-primary">
                      {f("Your book has moved {n} times as much as the benchmark in the past.", { n: fx5.market.book_sensitivity.toFixed(2) })}
                    </p>
                    <p className="text-sm text-text-primary">
                      {fx5.market.rows.map((r) => `${formatPercent(-r.fall)} ${tx("market")}: -${eur(r.loss_eur)}`).join("  ·  ")}
                    </p>
                    {fx5.backtest ? (
                      <p className="text-[11px] text-text-muted" data-testid="scenario-backtest">
                        {f("Check: fed the market's real moves, this rule was close enough on {pct} of {days} days (it claims {claim}).", { pct: formatPercent(fx5.backtest.inside_share), days: fx5.backtest.days, claim: formatPercent(fx5.backtest.claimed_share) })}
                        {fx5.backtest.big_days > 0 ? " " + f("On days the market moved 2% or more: {hit} of {n}; {worse} falls were clearly worse than it said.", { hit: fx5.backtest.big_inside, n: fx5.backtest.big_days, worse: fx5.backtest.big_falls_worse }) : ""}
                      </p>
                    ) : null}
                  </>
                ) : null}
                {fx5.everything_at_once ? (
                  <p className="text-sm text-text-primary" data-testid="everything-at-once">
                    {f("If every holding had its bad day on the same day you would lose about {together} ({eur}); measured on your actual mix the bad day costs {measured} ({eurm}).",
                      { together: formatPercent(fx5.everything_at_once.together_pct), eur: eur(fx5.everything_at_once.together_eur),
                        measured: formatPercent(fx5.everything_at_once.measured_pct), eurm: eur(fx5.everything_at_once.measured_eur) })}
                  </p>
                ) : null}
                {fx5.reverse ? <ReverseStress data={fx5.reverse} /> : null}
                {fx5.note ? <p className="text-[11px] italic text-text-muted">{tx(fx5.note)}</p> : null}
              </div>
            ) : null}
            {d.concentration?.available ? (
              <div data-testid="concentration" className="space-y-1 border-t border-border pt-3">
                <p className="text-xs font-medium text-text-secondary">{tx("How much rides on one thing")}</p>
                <p className="text-sm text-text-primary">
                  {f("The biggest holding is {pct} of the book; the book behaves like {n} equal-sized holdings", { pct: formatPercent(d.concentration.top1_weight ?? 0), n: (d.concentration.effective_holdings ?? 0).toFixed(1) })}
                  {d.concentration.largest_is_fund ? tx(" (the biggest is a fund, so it is itself spread over many companies)") : ""}.
                </p>
                <ul className="divide-y divide-border">
                  {d.concentration.shocks?.map((c) => (
                    <li key={c.id} className="flex items-baseline justify-between gap-3 py-1.5 text-sm">
                      <span className="min-w-0 truncate text-text-primary">{c.kind && c.name ? f(c.kind === "holding" ? "Largest holding ({name}) falls {pct}" : c.kind === "country" ? "Largest country ({name}) falls {pct}" : "Largest sector ({name}) falls {pct}", { name: c.name, pct: formatPercent(Math.abs(c.shock)) }) : c.label} <span className="text-text-muted">({f("{pct} of the book", { pct: formatPercent(c.weight) })})</span></span>
                      <span className="shrink-0 font-mono tabular-nums text-danger">-{eur(c.loss_eur)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
            {rows.length > 0 ? (
              <div data-testid="book-replay" className="space-y-1 border-t border-border pt-3">
                <p className="text-xs font-medium text-text-secondary">{tx("Your current weights through those episodes")}</p>
                <ul className="space-y-1">
                  {rows.map((e) => (
                    <li key={e.id} className="text-sm text-text-primary">
                      {tx(e.label)}: <span className="font-mono tabular-nums text-danger">{formatPercent(e.book_fall ?? 0)}</span>
                      <span className="block text-[11px] text-text-muted">
                        {f("worst day {day}, worst week {week}", { day: formatPercent(e.worst_day ?? 0), week: formatPercent(e.worst_week ?? 0) })};{" "}
                        {e.days_peak_to_recovery != null ? f("back at the peak after {n} days", { n: e.days_peak_to_recovery }) : tx("not back at the peak inside the window")};{" "}
                        {f("{pct}% on the holdings' own prices", { pct: Math.round((e.own_history_share ?? 0) * 100) })}
                        {(e.proxy_share ?? 0) > 0 ? ", " + f("{pct}% on a stand-in index", { pct: Math.round((e.proxy_share ?? 0) * 100) }) : ""}
                        {(e.uncovered_share ?? 0) > 0 ? ", " + f("{pct}% not covered", { pct: Math.round((e.uncovered_share ?? 0) * 100) }) : ""}
                      </span>
                    </li>
                  ))}
                </ul>
                {replay.data?.note ? <p className="text-[11px] italic text-text-muted">{tx(replay.data.note)}</p> : null}
              </div>
            ) : null}
            {d.note ? <p className="text-[11px] italic text-text-muted">{tx(d.note)}</p> : null}
          </>
        )}
      </CardContent>
    </Card>
  );
}

function ReverseStress({ data }: { data: NonNullable<BookFactors["reverse"]> }) {
  const tx = useTx();
  const [loss, setLoss] = useState(0.2);
  const s = data.scenarios.find((x) => x.loss === loss) ?? data.scenarios[0];
  if (!s) return null;
  return (
    <div data-testid="reverse-stress" className="space-y-1 pt-2">
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-xs font-medium text-text-secondary">{tx("To lose this much, what would have to happen")}</p>
        {data.scenarios.map((x) => (
          <button key={x.loss} type="button" aria-pressed={x.loss === loss} onClick={() => setLoss(x.loss)}
            className={`rounded-md px-2 py-0.5 text-xs ${x.loss === loss ? "bg-surface-2 font-medium text-text-primary" : "text-text-muted"}`}>
            {formatPercent(x.loss)}
          </button>
        ))}
      </div>
      <ul className="divide-y divide-border">
        {s.rows.slice(0, 6).map((r) => (
          <li key={r.name} className="flex items-baseline justify-between gap-3 py-1.5 text-sm">
            <span className="min-w-0 truncate text-text-primary">{r.name}</span>
            <span className="shrink-0 font-mono tabular-nums text-danger">
              {formatPercent(r.move)}
              {r.seen_move != null ? <span className="text-text-muted"> ({tx("past")} {formatPercent(r.seen_move)})</span> : null}
            </span>
          </li>
        ))}
      </ul>
      <p className="text-[11px] text-text-muted">
        {tx("Most likely mix in rough markets, not a forecast.")}{" "}
        {s.windows >= data.min_windows
          ? tx("\"Past\" is the average of real months that lost about as much.")
          : tx("Too few past months lost this much to show what really happened.")}
      </p>
    </div>
  );
}
