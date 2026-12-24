import { Link } from "react-router-dom";
import { useTx } from "../../lib/pageText";
import { rich } from "./rich";

const METHODS = [
  { method: "Purged walk-forward CV", guards: "Leakage between train and test", where: "lab/quant_lab" },
  { method: "Newey-West t >= 3 (Harvey-Liu-Zhu)", guards: "Data-mining across many tested ideas", where: "foundation/quant_metrics" },
  { method: "Deflated Sharpe and PSR", guards: "Luck after many trials", where: "foundation/quant_metrics" },
  { method: "CSCV / probability of overfitting", guards: "Picking the best of many backtests", where: "lab/quant_lab" },
  { method: "Trial ledger per family", guards: "Forgetting how many things were tried", where: "lab/quant_lab" },
  { method: "e-processes (skill and harm)", guards: "Peeking at results every day", where: "decision/graduation" },
  { method: "Paired Diebold-Mariano (HLN)", guards: "Promoting a challenger on noise", where: "decision/advisor" },
  { method: "Ledoit-Wolf shrinkage", guards: "Noisy covariance in allocation", where: "foundation/allocation" },
  { method: "Jump-model regime", guards: "Treating all markets alike", where: "lab/regime" },
  { method: "Pre-registration hashes", guards: "Changing the rule after seeing results", where: "decision/desk" },
  { method: "One stopped e-BH over every test", guards: "Counting only the tests that worked", where: "lab/algo_lab" },
  { method: "Reading rules written before the data", guards: "Choosing the yardstick after the result", where: "docs/march-2027-reading-rules.md" },
];

const RESULTS = [
  { big: "0 of 9", label: "weekly ML runs passed the gate", note: "Mean rank IC >= 0.02 and NW t >= 3. A price-only model of large caps should sit near zero, so this is the gate doing its job." },
  { big: "32 / 32", label: "closed desk trades were small losses", note: "23 to 29 Nov only, so a snapshot, not a live count. Too few to call the desk bad, enough to refuse any real money." },
  { big: "-1.48", label: "advisor Sharpe over 137 resolved calls", note: "PSR and DSR near 0.27: no evidence of edge after costs." },
  { big: "46 %", label: "day-1 direction hits of the local model, company names masked", note: "600 headlines re-scored with the names removed (17 Dec 2026): about a coin flip, and no sign that the model leaned on a company's name. Good for reading news, not for trading." },
  { big: "~4,500", label: "trading days to confirm an IC of 0.02", note: "So forward data can detect harm fast, but not confirm a small edge. It is a sanity check, not a skill test." },
];

/** The methods and the honest results, side by side. Snapshot figures are dated. */
export function Evidence() {
  const tx = useTx();
  return (
    <div className="space-y-6" data-testid="learn-evidence">
      <section className="rounded-2xl bg-surface p-5">
        <h2 className="text-base font-semibold text-text-primary">{tx("What each method protects against")}</h2>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase tracking-wider text-text-muted">
              <tr><th className="py-2 pr-4 font-semibold">{tx("Method")}</th><th className="py-2 pr-4 font-semibold">{tx("Guards against")}</th><th className="py-2 font-semibold">{tx("Lives in")}</th></tr>
            </thead>
            <tbody className="divide-y divide-border">
              {METHODS.map((m) => (
                <tr key={m.method}>
                  <td className="py-2.5 pr-4 font-medium text-text-primary">{tx(m.method)}</td>
                  <td className="py-2.5 pr-4 text-text-secondary">{tx(m.guards)}</td>
                  <td className="py-2.5 font-mono text-xs text-text-muted">{m.where}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section>
        <h2 className="text-base font-semibold text-text-primary">{tx("Honest results")}</h2>
        <p className="mt-1 text-xs text-text-muted">{rich(tx("Snapshot of 23 to 29 Nov 2026. A further check, the masked-name headline test, ran on 17 Dec 2026. Live figures are on {page}."), { page: <Link to="/trust" className="text-accent hover:underline">{tx("Can I trust it?")}</Link> })}</p>
        <ul className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-5">
          {RESULTS.map((r) => (
            <li key={r.label} className="rounded-2xl bg-surface p-5">
              <p className="text-3xl font-semibold tabular-nums text-text-primary">{tx(r.big)}</p>
              <p className="mt-1 text-sm font-medium text-text-primary">{tx(r.label)}</p>
              <p className="mt-2 text-xs text-text-muted">{tx(r.note)}</p>
            </li>
          ))}
        </ul>
        <p className="mt-4 rounded-2xl bg-surface-2 p-4 text-sm text-text-secondary">
          {tx("The honest summary for an interview: the platform has not found an edge, and it is built to say so. That is the result, not an apology.")}
        </p>
      </section>
    </div>
  );
}
