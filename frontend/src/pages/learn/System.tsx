import { ArrowDown } from "lucide-react";
import { useTx } from "../../lib/pageText";
import { HowItWorks } from "./HowItWorks";

const LAYERS = [
  { name: "interface", may: "imports all below", text: "FastAPI routers, response envelope, auth. 430 operations, each wired to a screen.", tone: "bg-accent/20" },
  { name: "decision", may: "imports lab, foundation", text: "The live loop: advisor, discover, LLM portfolio, derivatives desk, capital ladder, paper portfolio.", tone: "bg-accent/15" },
  { name: "lab", may: "imports foundation", text: "Research and measurement: backtests, trial ledger, CSCV/PBO, quant ML, regime, forward lab.", tone: "bg-accent/10" },
  { name: "foundation", may: "imports nothing above", text: "Database, brokers, prices, tax, shared kernels (metrics, indicators, fees), settings and secrets.", tone: "bg-accent/5" },
];

const KERNELS = [
  { owner: "quant_metrics", owns: "Sharpe, Sortino, Calmar, CVaR, beta, drawdown, deflated Sharpe, Diebold-Mariano" },
  { owner: "technical", owns: "Indicators and the event desk's rules, shared with the replay lab" },
  { owner: "broker_fees", owns: "Fees, half-spreads and the default backtest cost" },
  { owner: "eur_prices", owns: "Every close restated in EUR; one benchmark (MSCI World EUR)" },
  { owner: "live_positions", owns: "The one reader of the real book across three brokers" },
  { owner: "tax_calc", owns: "Pure German tax functions; every output says estimate and not advice" },
];

/** The system on one screen: layers, the rule that keeps them apart, shared kernels, and the idea-to-capital flow. */
export function System() {
  const tx = useTx();
  return (
    <div className="space-y-6" data-testid="learn-system">
      <section className="grid gap-5 lg:grid-cols-[1.1fr_1fr]">
        <div className="rounded-2xl bg-surface p-5">
          <h2 className="text-base font-semibold text-text-primary">{tx("Four layers, one direction")}</h2>
          <p className="mt-1 text-xs text-text-muted">{tx("A layer may import only the layers below it. CI fails on a violation.")}</p>
          <ol className="mt-4 space-y-1" aria-label={tx("Architecture layers")}>
            {LAYERS.map((l, i) => (
              <li key={l.name}>
                <div className={`rounded-xl p-4 ${l.tone}`}>
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className="font-mono text-sm font-semibold text-text-primary">{l.name}/</span>
                    <span className="text-xs text-text-muted">{tx(l.may)}</span>
                  </div>
                  <p className="mt-1 text-sm text-text-secondary">{tx(l.text)}</p>
                </div>
                {i < LAYERS.length - 1 ? <ArrowDown className="mx-auto my-0.5 h-4 w-4 text-text-muted" aria-hidden="true" /> : null}
              </li>
            ))}
          </ol>
          <p className="mt-3 text-xs text-text-muted">{tx("Two entrypoints, main and worker, sit outside the layers and wire them together.")}</p>
        </div>
        <div className="rounded-2xl bg-surface p-5">
          <h2 className="text-base font-semibold text-text-primary">{tx("One calculation, one owner")}</h2>
          <p className="mt-1 text-xs text-text-muted">{tx("A CI script fails on a second copy, so live code and backtests cannot disagree.")}</p>
          <ul className="mt-4 divide-y divide-border">
            {KERNELS.map((k) => (
              <li key={k.owner} className="flex flex-col gap-0.5 py-2.5 sm:flex-row sm:gap-4">
                <span className="w-36 shrink-0 font-mono text-sm text-accent">{k.owner}</span>
                <span className="text-sm text-text-secondary">{tx(k.owns)}</span>
              </li>
            ))}
          </ul>
        </div>
      </section>
      <section>
        <h2 className="mb-3 text-base font-semibold text-text-primary">{tx("From idea to capital")}</h2>
        <HowItWorks />
      </section>
    </div>
  );
}
