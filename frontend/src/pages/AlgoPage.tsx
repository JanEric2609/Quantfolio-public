import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Lock } from "lucide-react";
import { Badge } from "../components/ui/badge";
import { Card } from "../components/ui/card";
import { Disclosure } from "../components/composed/Disclosure";
import { PageHeader } from "../components/composed/PageHeader";
import { getAlgoOverview, getPooledEvidence, type AlgoOverview, type PooledEvidence } from "../lib/api";
import { useTx, fill } from "../lib/pageText";

export function AlgoPage() {
  const tx = useTx();
  const [data, setData] = useState<AlgoOverview | null>(null);
  const [error, setError] = useState(false);
  const [pooled, setPooled] = useState<PooledEvidence | null>(null);
  useEffect(() => {
    getAlgoOverview().then(setData).catch(() => setError(true));
    getPooledEvidence().then(setPooled).catch(() => setPooled(null));
  }, []);

  const maxYears = data ? Math.max(1, ...data.years_to_detect.map((r) => r.years)) : 1;

  return (
    <div className="space-y-5">
      <PageHeader title={tx("Algo trading (research)")} subtitle={tx("Slow, low-cost rules on paper. Nothing here is funded or ordered.")} />
      {error && <p role="alert" className="text-sm text-red-600">{tx("The overview could not be loaded.")}</p>}
      {data && (
        <>
          <Card className="flex flex-wrap items-center gap-3 border-l-4 border-l-amber-500 p-5">
            <Badge variant="outline" className="gap-1.5"><Lock className="h-3 w-3" aria-hidden="true" />{tx("Paper only")}</Badge>
            <p className="min-w-0 flex-1 text-sm text-text-primary">
              {data.funded_candidates === 0 ? tx("No rule has earned real money yet.") : fill(tx("{funded_candidates} rule(s) funded."), { funded_candidates: data.funded_candidates })}{" "}
              <span className="text-text-secondary">{data.note}</span>
            </p>
          </Card>

          <section className="space-y-2" aria-labelledby="algo-cells">
            <h2 id="algo-cells" className="text-sm font-semibold text-text-primary">{tx("Running on paper")}{" "}<span className="font-normal text-text-muted">({data.paper_cells.length})</span></h2>
            <div className="grid gap-3 lg:grid-cols-2">
              {data.paper_cells.map((c) => (
                <Card key={c.id} className="space-y-2 p-4" data-testid="algo-paper-cell">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <p className="text-sm font-medium text-text-primary">{c.name}</p>
                    <Badge variant="outline" className="text-[10px]">{c.status}</Badge>
                  </div>
                  <p className="text-xs text-text-secondary">{c.rule}</p>
                  <Disclosure title={tx("Instruments and evidence")} className="border-0 bg-surface-2">
                    <p className="text-xs text-text-secondary">{fill(tx("Instruments: {instruments}."), { instruments: c.instruments })}</p>
                    <p className="text-xs text-text-secondary">{fill(tx("Evidence: {evidence}"), { evidence: c.evidence })}</p>
                  </Disclosure>
                </Card>
              ))}
            </div>
          </section>

          <section className="space-y-2" aria-labelledby="algo-cards">
            <h2 id="algo-cards" className="text-sm font-semibold text-text-primary">{tx("Ideas waiting for a start")}{" "}<span className="font-normal text-text-muted">({data.cards.length} of {data.max_arms})</span></h2>
            <div className="grid gap-3 lg:grid-cols-3">
              {data.cards.map((c) => (
                <Card key={c.id} className="space-y-2 p-4" data-testid="algo-card">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <p className="text-sm font-medium text-text-primary">{c.name}</p>
                    <Badge variant="secondary" className="text-[10px]">{c.verdict_class}</Badge>
                  </div>
                  <p className="text-xs text-text-secondary">{c.summary}</p>
                  <p className="text-xs text-text-muted">{fill(tx("Turnover: {turnover}"), { turnover: c.turnover })}</p>
                  <Disclosure title={tx("Expectation and source")} className="border-0 bg-surface-2">
                    <p className="text-xs text-text-secondary">{fill(tx("Expected: {prior}"), { prior: c.prior })}</p>
                    <p className="text-xs text-text-muted">Quantpedia: {c.quantpedia}</p>
                  </Disclosure>
                </Card>
              ))}
            </div>
          </section>

          <Disclosure title={tx("How long a verdict takes")} summary={data.years_to_detect[0] ? fill(tx("{years} years for a Sharpe of {sharpe}"), { years: data.years_to_detect[0].years, sharpe: data.years_to_detect[0].sharpe }) : undefined}>
            <p className="mb-2 text-xs text-text-secondary">{tx("Years of daily data to detect each Sharpe ratio (80 % power).")}</p>
            <ul className="space-y-2">
              {data.years_to_detect.map((r) => (
                <li key={r.sharpe} className="grid grid-cols-[5.5rem_1fr_13rem] items-center gap-3 text-xs">
                  <span className="text-text-secondary">Sharpe {r.sharpe}</span>
                  <span className="h-2 overflow-hidden rounded-full bg-surface-2">
                    <span className="block h-full rounded-full bg-accent" style={{ width: `${(r.years / maxYears) * 100}%` }} />
                  </span>
                  <span className="font-mono text-text-primary">about {r.years} years <span className="text-text-muted">{fill(tx("({years_single_arm} one arm)"), { years_single_arm: r.years_single_arm })}</span></span>
                </li>
              ))}
            </ul>
          </Disclosure>

          {pooled && pooled.k > 0 && (
            <Disclosure
              title={tx("All tests together (e-BH)")}
              summary={fill(tx("{rejected} of {k} pass at {n} % false discoveries"), { rejected: pooled.rejected, k: pooled.k, n: (pooled.alpha * 100).toFixed(0) })}
            >
              <p className="mb-2 text-xs text-text-secondary">
                {tx("Every skill test the app runs, judged as one family. The e-value each holds today counts; looking early does not hurt.")}
              </p>
              <ul className="space-y-1" data-testid="pooled-evidence">
                {pooled.rows.map((r) => (
                  <li key={r.key} className="flex flex-wrap justify-between gap-2 text-xs">
                    <span className="text-text-primary">{r.name} <span className="text-text-muted">({r.family})</span></span>
                    <span className="font-mono text-text-secondary">
                      {r.e_value.toFixed(1)} of {r.needed.toFixed(0)} needed{r.rejected ? tx(" · passes") : ""}
                    </span>
                  </li>
                ))}
              </ul>
              {pooled.shrinkage && (
                <p className="mt-2 text-xs text-text-muted">
                  {tx("Forward-lab effects shrink to")}{" "}{(pooled.shrinkage.factor * 100).toFixed(0)}{" "}{tx("% of their distance from the group mean (James-Stein).")}
                  {pooled.shrinkage.factor === 0 ? tx(" The spread is no bigger than noise.") : ""}
                </p>
              )}
            </Disclosure>
          )}

          {pooled?.funded && (
            <Disclosure
              title={tx("Funded ledger")}
              summary={fill(tx("{passed} of {k} tests have passed. Recording only."), {
                passed: pooled.funded.rows.filter((r) => r.passed).length,
                k: pooled.funded.rows.length,
              })}
            >
              <p className="mb-2 text-xs text-text-secondary">
                {fill(tx("Each test got a fixed share of one lifetime budget and counts only what it sees from {day}. The bar is high on purpose, so months of data will mostly read unresolved. It switches nothing on or off."), {
                  day: new Date(pooled.funded.born).toLocaleDateString("de-DE"),
                })}
              </p>
              <ul className="space-y-1" data-testid="funded-ledger">
                {pooled.funded.rows.map((r) => (
                  <li key={r.key} className="flex flex-wrap justify-between gap-2 text-xs">
                    <span className="text-text-primary">{r.key === "llm" ? tx("Ladder: the advisor") : r.key === "rules" ? tx("Ladder: Mandate B") : data.sunset?.find((s) => s.key === r.key)?.name ?? r.key}</span>
                    <span className="font-mono text-text-secondary">
                      {fill(tx("{e} of {needed} needed, {n} results"), { e: r.evidence.toFixed(1), needed: r.needed.toFixed(0), n: r.observations })}
                      {r.passed ? tx(" · passes") : ""}
                      {r.clipped_fraction > 0 ? fill(tx(" · {n} % cut off"), { n: (r.clipped_fraction * 100).toFixed(1) }) : ""}
                    </span>
                  </li>
                ))}
              </ul>
            </Disclosure>
          )}

          {data.sunset && data.sunset.length > 0 && (
            <Disclosure title={tx("When each test ends")} summary={fill(tx("First review {n}"), { n: new Date(data.sunset[0].review_by).toLocaleDateString("de-DE") })}>
              <p className="mb-2 text-xs text-text-secondary">{tx("Nothing is retired automatically: at its review date you decide.")}</p>
              <ul className="space-y-1" data-testid="sunset-calendar">
                {data.sunset.map((r) => (
                  <li key={r.key} className="grid gap-x-3 text-xs sm:grid-cols-[6rem_14rem_1fr]">
                    <span className="font-mono text-text-muted">{new Date(r.review_by).toLocaleDateString("de-DE")}</span>
                    <span className="text-text-primary">{r.name}</span>
                    <span className="text-text-secondary">{r.stop_if}</span>
                  </li>
                ))}
              </ul>
            </Disclosure>
          )}

          <Disclosure title={tx("Looked at, not carded")} summary={tx("Quantpedia ideas that do not fit a small slow ETF sleeve")}>
            {data.not_carded.map((n) => (
              <p key={n.quantpedia} className="text-sm"><span className="font-medium">{n.quantpedia}</span>: {n.why}</p>
            ))}
          </Disclosure>

          <p className="text-xs text-text-muted">
            {tx("The intraday rules are measured on the")}{" "}<Link className="underline" to="/desk">{tx("derivatives desk")}</Link>{" "}{tx("as paper nulls; this page is the slow, cheap counterpart.")}
          </p>
        </>
      )}
    </div>
  );
}
