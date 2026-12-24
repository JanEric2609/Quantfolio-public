import { useCallback, useEffect, useState } from "react";
import { ShieldAlert } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../components/ui/card";
import { PageHeader } from "../components/composed/PageHeader";
import { getSignals, type SignalCell, type SignalVerdict, type SignalsDto } from "../lib/api";
import { verdictClass } from "../lib/signalVerdict";
import { stacked } from "../lib/stackedTable";
import { useTx, fill } from "../lib/pageText";

const POLL_MS = 60_000;

const eur = (v: number | string | null | undefined, digits = 2): string => {
  if (v == null || v === "") return "-";
  const n = typeof v === "number" ? v : Number(v);
  return Number.isFinite(n) ? n.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits }) : "-";
};

function VerdictChip({ verdict }: { verdict: SignalVerdict }) {
  return <span data-testid="verdict" className={`inline-block rounded-full border px-2 py-0.5 text-xs ${verdictClass(verdict)}`}>{verdict}</span>;
}

function replayText(c: SignalCell): string {
  const r = c.replay;
  if (!r || !r.n) return "n/a";
  return `n ${r.n}, ${eur(r.mean_eur)} EUR a trade`;
}

function yearsText(c: SignalCell): string {
  if (c.years_left != null) return c.years_left < 0.05 ? "enough trades" : `${eur(c.years_left, 1)} years`;
  return c.n >= 10 && c.mean_net != null && c.mean_net <= 0 ? "never at this mean" : "-";
}

function Bankroll({ b }: { b: SignalsDto["bankroll"] }) {
  const tx = useTx();
  return (
    <Card>
      <CardHeader>
        <CardTitle>{tx("Bankroll")}</CardTitle>
        <CardDescription>{tx("Your logged real trades against the stops. Order details stop when one is reached.")}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-1 text-sm">
        <p>{fill(tx("Month {month_eur} EUR of the {monthly_stop} EUR loss stop; day {day_eur} EUR of {daily_stop}."), { month_eur: eur(b.month_eur), monthly_stop: eur(b.monthly_stop, 0), day_eur: eur(b.day_eur), daily_stop: eur(b.daily_stop, 0) })}</p>
        <p>{fill(tx("Open real positions {open_real} of {max_open}; the account is about {pot} EUR."), { open_real: b.open_real, max_open: b.max_open, pot: eur(b.pot, 0) })}</p>
        {!b.ok && <p className="text-red-600">{fill(tx("Paper only: {reason}. Until {resumes}."), { reason: b.reason, resumes: b.resumes })}</p>}
      </CardContent>
    </Card>
  );
}

function PairShadow({ p }: { p: NonNullable<SignalsDto["pair_shadow"]> }) {
  const tx = useTx();
  return (
    <Card>
      <CardHeader>
        <CardTitle>{tx("DAX and Euro Stoxx 50 together")}</CardTitle>
        <CardDescription>{fill(tx("The two indices share about 30 % of their weight. What the pair would have done on the days both fired the index rule on the same side. {note}."), { note: p.note })}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-1 text-sm" data-testid="pair-shadow">
        {p.days_same_side === 0
          ? <p>{fill(tx("No day yet with both indices closed on the same side ({days_both_fired} days with both)."), { days_both_fired: p.days_both_fired })}</p>
          : <p>{fill(tx("{days_same_side} days. Mean {mean_full_eur} EUR at full size, {mean_half_eur} EUR at half size per leg; worst day {worst_full_eur} / {worst_half_eur} EUR."), { days_same_side: p.days_same_side, mean_full_eur: eur(p.mean_full_eur), mean_half_eur: eur(p.mean_half_eur), worst_full_eur: eur(p.worst_full_eur), worst_half_eur: eur(p.worst_half_eur) })}</p>}
      </CardContent>
    </Card>
  );
}

function StrongDayBaseline({ b, nMin }: { b: SignalsDto["strong_day_baseline"]; nMin: number }) {
  const tx = useTx();
  if (!b || !b.n) return null;
  return (
    <p className="text-sm" data-testid="strong-day-baseline">
      {fill(tx("Strong day against simply holding the first 1.5 hours' direction to the close, same days: {plain} EUR a trade, the rule {rule} EUR ({n} trades)."), { plain: eur(b.plain_mean_eur), rule: eur(b.rule_mean_eur), n: b.n })}
      {b.n < nMin ? ` ${tx("Small sample: too early to judge.")}` : ""}
    </p>
  );
}

function SignalsView({ data }: { data: SignalsDto }) {
  const tx = useTx();
  const events = data.cells.filter((c) => c.registration === "events");
  const first = data.cells.filter((c) => c.registration === "first");
  const table = (rows: SignalCell[]) => (
    <div className="overflow-x-auto">
      <table className={stacked.table}>
        <thead className={stacked.thead}><tr className="text-left"><th>{tx("Rule")}</th><th>{tx("Verdict")}</th><th>{tx("Live paper")}</th><th>{tx("Time to certify")}</th><th>{tx("Replay 2016-26")}</th><th>{tx("Your real trades")}</th></tr></thead>
        <tbody className={stacked.tbody}>
          {rows.map((c) => (
            <tr key={c.cell} className={stacked.tr}>
              <td className={stacked.td} data-label={tx("Rule")}>
                <span><span>{c.name && c.name !== c.cell ? c.name : c.cell}</span>{c.name && c.name !== c.cell && <span className="block text-xs text-muted-foreground">{c.cell}</span>}</span>
              </td>
              <td className={stacked.td} data-label={tx("Verdict")}><VerdictChip verdict={c.verdict} /></td>
              <td className={stacked.td} data-label={tx("Live paper")}>n {c.n}/{c.n_min}{c.mean_net != null ? fill(tx(", {mean_net} EUR a trade"), { mean_net: eur(c.mean_net) }) : ""}{c.mean_net != null && c.mean_ex_drift != null ? fill(tx(" ({mean_ex_drift} without market drift)"), { mean_ex_drift: eur(c.mean_ex_drift) }) : ""}</td>
              <td className={stacked.td} data-label={tx("Time to certify")}>{yearsText(c)}</td>
              <td className={stacked.td} data-label={tx("Replay 2016-26")}>{replayText(c)}</td>
              <td className={stacked.td} data-label={tx("Your real trades")}>{c.real ? fill(tx("{n} trades, {real_total} EUR (paper on the same: {paper_total_same_trades})"), { n: c.real.n, real_total: eur(c.real.real_total), paper_total_same_trades: eur(c.real.paper_total_same_trades) }) : "-"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
  return (
    <div className="space-y-6">
      <Bankroll b={data.bankroll} />
      {data.pair_shadow && <PairShadow p={data.pair_shadow} />}
      <Card>
        <CardHeader><CardTitle>{tx("Open positions")}</CardTitle><CardDescription>{tx("Paper positions of the event desk.")}</CardDescription></CardHeader>
        <CardContent>
          {data.open_positions.length === 0 ? <p className="text-sm">{tx("No event position is open.")}</p> : (
            <div className="overflow-x-auto">
              <table className={stacked.table}>
                <thead className={stacked.thead}><tr className="text-left"><th>Instrument</th><th>{tx("Rule")}</th><th>{tx("Side")}</th><th>{tx("Entry")}</th><th>{tx("Stop")}</th><th>{tx("Now")}</th><th>{tx("Paper")}</th><th>{tx("Exit by")}</th></tr></thead>
                <tbody className={stacked.tbody}>
                  {data.open_positions.map((p) => (
                    <tr key={p.id} className={stacked.tr}>
                      <td className={stacked.td} data-label="Instrument">{p.instrument}</td><td className={stacked.td} data-label={tx("Rule")}>{p.cell}</td><td className={stacked.td} data-label={tx("Side")}>{p.direction}</td><td className={stacked.td} data-label={tx("Entry")}>{eur(p.entry_price)}</td>
                      <td className={stacked.td} data-label={tx("Stop")}>{eur(p.stop_price)}</td><td className={stacked.td} data-label={tx("Now")}>{eur(p.last)}</td><td className={stacked.td} data-label={tx("Paper")}>{p.paper_pnl_eur == null ? "-" : `${eur(p.paper_pnl_eur)} EUR`}</td>
                      <td className={stacked.td} data-label={tx("Exit by")}>{p.max_exit_at ? new Date(p.max_exit_at).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short", timeZone: "Europe/Berlin" }) : "-"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>{tx("Rules and their evidence")}</CardTitle>
          <CardDescription>{tx("Each rule needs 40 trades before it gets a verdict. \"Too early\" is the honest answer for months. Time to certify assumes the mean, spread and trade rate seen so far.")}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <h3 className="font-medium">{tx("Event rules")}</h3>
          {table(events)}
          <StrongDayBaseline b={data.strong_day_baseline} nMin={events.find((c) => c.cell === "strong_day:cfd")?.n_min ?? 40} />
          <h3 className="font-medium">{tx("Index rule and your knock-out / warrant calls")}</h3>
          {table(first)}
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle>{tx("Your trades")}</CardTitle><CardDescription>{tx("Your own record, real result beside the paper result of the same signal.")}</CardDescription></CardHeader>
        <CardContent>
          {data.journal.length === 0 ? <p className="text-sm">{tx("No logged trades yet.")}</p> : (
            <div className="overflow-x-auto">
              <table className={stacked.table}>
                <thead className={stacked.thead}><tr className="text-left"><th>{tx("Market")}</th><th>{tx("Rule")}</th><th>{tx("Status")}</th><th>{tx("Real / paper (EUR)")}</th></tr></thead>
                <tbody className={stacked.tbody}>
                  {data.journal.map((j) => (
                    <tr key={j.position_id} className={stacked.tr}>
                      <td className={stacked.td} data-label={tx("Market")}>{j.market_key}</td><td className={stacked.td} data-label={tx("Rule")}>{j.cell ?? "-"}</td><td className={stacked.td} data-label={tx("Status")}>{j.status}</td>
                      <td className={stacked.td} data-label={tx("Real / paper (EUR)")}>{eur(j.real_pnl_eur)} / {eur(j.paper_net_eur)}{j.rule === "other" ? tx(" (your own rule, not counted in the cell)") : ""}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export function SignalsPage() {
  const tx = useTx();
  const [data, setData] = useState<SignalsDto | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    getSignals()
      .then((d) => { setData(d && Array.isArray(d.cells) ? d : null); setError(null); })
      .catch((e) => setError(e instanceof Error ? e.message : tx("Could not load the signals.")));
  }, [tx]);
  useEffect(() => {
    load();
    const t = window.setInterval(load, POLL_MS);
    return () => window.clearInterval(t);
  }, [load]);
  return (
    <div className="space-y-6">
      <PageHeader level={2} title={tx("Signals")} subtitle={tx("The event desk's cells: technical rules, hype, news and your own calls, scored on paper with the evidence beside them.")} />
      <div role="status" className="flex items-center gap-2 rounded-md border border-amber-500/50 bg-amber-500/10 px-4 py-3 text-sm font-medium">
        <ShieldAlert className="size-4" aria-hidden />{" "}{tx("Paper cells, manual trades: nothing here places an order.")}
      </div>
      {data && !data.bankroll.ok && (
        <div role="alert" className="flex items-center gap-2 rounded-md border border-red-500/50 bg-red-500/10 px-4 py-3 text-sm font-medium">
          <ShieldAlert className="size-4" aria-hidden />{" "}{tx("Paper only:")}{" "}{data.bankroll.reason}{tx(". Order details are off until")}{" "}{data.bankroll.resumes}.
        </div>
      )}
      {error && <p className="text-sm text-red-500" role="alert">{error}</p>}
      {data ? <SignalsView data={data} /> : !error && <p className="text-sm">{tx("Loading.")}</p>}
    </div>
  );
}
