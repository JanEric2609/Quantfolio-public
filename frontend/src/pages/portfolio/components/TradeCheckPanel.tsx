import { useQuery } from "@tanstack/react-query";
import { api, type TradeCheckSummary } from "../../../lib/api";
import { formatCurrency, formatDate } from "../../../lib/format";
import { Table } from "../../../components/ui/table";
import { useTx, fill } from "../../../lib/pageText";

const pct = (v?: number | null) => (v == null ? "–" : `${(v * 100).toFixed(0)} %`);
const eur = (v?: number | null, digits = 0) => formatCurrency(v, "EUR", { digits });

/**
 * The trade check in shadow (decision/trade_check.py): for each trade the
 * sleeve booked, did the edge its source has shown cover the cost? Nothing is
 * blocked yet; the panel shows which trades the check would have stopped and
 * the value the run would have with it on. Renders nothing for a run with no
 * checked trades (a manual book, or a run reset today).
 */
export function TradeCheckPanel({ portfolioId }: { portfolioId: string }) {
  const tx = useTx();
  const q = useQuery({
    queryKey: ["paper-trade-check", portfolioId],
    queryFn: () => api<TradeCheckSummary>(`/api/paper-portfolio/${portfolioId}/trade-check`),
  });
  const d = q.data;
  if (q.isError) {
    return (
      <p role="alert" className="text-xs text-text-muted">
        {tx("The trade check could not be loaded. Reload to try again.")}
      </p>
    );
  }
  if (!d || typeof d.trades_checked !== "number" || d.trades_checked === 0 || !Array.isArray(d.recent)) return null;

  // What the blocked trades added against the index; turning the check on gives it up.
  const effect = -d.blocked_contribution_eur;
  return (
    <details className="rounded-md border border-border p-2">
      <summary className="cursor-pointer text-text-primary">
        {tx("Trade check (shadow): would have stopped")}{" "}{d.would_block} of {d.trades_checked} trades
        {d.checked_nav_eur != null && (
          <>
            {" · "}
            <span title={tx("Blocked buys counted as money held in MSCI World, blocked sells as positions kept (ADR 0021). An estimate.")}>
              {tx("estimated value with the check on")}
            </span>{" "}
            <strong className="tabular-nums">{eur(d.checked_nav_eur)}</strong>
            {" ("}
            <span className={effect < 0 ? "text-danger" : "text-success"}>
              {effect >= 0 ? "+" : ""}
              {eur(effect)}
            </span>
            {")"}
          </>
        )}
      </summary>
      <div className="mt-2 space-y-2">
        {d.nav_net_of_spread_eur != null && (d.spread_not_paid_eur ?? 0) > 0 && (
          <p className="text-text-muted">
            {tx("Paper fills pay the fee but not the spread. Net of the half-spread (")}{eur(d.spread_not_paid_eur ?? 0, 2)}{tx("), the value is")}{" "}<strong className="tabular-nums">{eur(d.nav_net_of_spread_eur)}</strong>{" "}{tx("against the booked")}{" "}
            {d.nav_eur != null ? eur(d.nav_eur) : "value"}.
          </p>
        )}
        <p className="text-text-muted">
          {tx("A trade passes when the edge its source has shown so far (calibrated calls, or the run's own resolved trades against MSCI World, shrunk toward a coin flip) is larger than its cost: fee, half the spread and tax on a realised gain (none while the NV certificate covers the year). The value with the check on counts a blocked buy's money as held in MSCI World and a blocked sell's position as kept, so it mixes the run's cash with an index holding: an estimate, not a second portfolio. Costs paid so far")}{" "}{eur(d.cost_paid_eur, 2)}{tx(", of which")}{" "}{eur(d.cost_of_blocked_eur, 2)}{" "}{tx("on trades the check would have stopped.")}{" "}{d.open} trade
          {d.open === 1 ? " is" : tx("s are")}{" "}{tx("still inside the 21 trading days they are measured over.")}
        </p>
        {d.call_bias && d.call_bias.resolved_calls > 0 && (
          <p className="text-text-muted" title={d.call_bias.reading}>
            {tx("Calls against days:")}{" "}{pct(d.call_bias.call_hit_rate)} of {d.call_bias.resolved_calls}{" "}{tx("resolved calls beat the index, but only")}{" "}{pct(d.call_bias.day_hit_rate)} of {d.call_bias.days}{" "}{tx("days did on average")}
            {d.call_bias.design_effect != null && d.call_bias.design_effect > 1.5
              ? fill(tx(" (the calls of a day move together: the per-call evidence is about {n}x too firm)"), { n: d.call_bias.design_effect.toFixed(1) })
              : ""}
            . {pct(d.call_bias.buy_share)}{" "}{tx("of the calls are buys.")}
            {d.call_bias.enough ? "" : tx(" Counts only until 20 days have resolved.")}
          </p>
        )}
        <div className="overflow-x-auto">
          <Table className="w-full text-left tabular-nums">
            <thead className="text-text-muted">
              <tr>
                <th className="pr-2 font-normal">{tx("Day")}</th>
                <th className="pr-2 font-normal">{tx("Trade")}</th>
                <th className="pr-2 text-right font-normal">{tx("Cost")}</th>
                <th className="pr-2 text-right font-normal">{tx("Edge")}</th>
                <th className="pr-2 font-normal">{tx("Check")}</th>
                <th className="text-right font-normal">{tx("Added vs. index")}</th>
              </tr>
            </thead>
            <tbody>
              {d.recent.slice(0, 20).map((r) => (
                <tr key={r.trade_id} title={r.reason}>
                  <td className="pr-2">{formatDate(r.traded_on)}</td>
                  <td className="pr-2">
                    {r.side} {r.ticker} {eur(r.notional_eur)}
                  </td>
                  <td className="pr-2 text-right">{eur(r.cost_eur, 2)}</td>
                  <td className="pr-2 text-right">{eur(r.edge_eur, 2)}</td>
                  <td className={`pr-2 ${r.verdict === "block" ? "text-warn" : "text-success"}`}>
                    {r.verdict === "block" ? tx("would stop") : "pass"}
                  </td>
                  <td className="text-right">
                    {r.contribution_eur == null ? "–" : eur(r.contribution_eur, 2)}
                    {!r.resolved && r.contribution_eur != null ? tx(" (open)") : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        </div>
        <p className="text-text-muted">{tx("Shadow mode: the run trades as before. Estimates, not tax advice.")}</p>
      </div>
    </details>
  );
}
