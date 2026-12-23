import { Link } from "react-router-dom";
import { Badge } from "../../components/ui/badge";
import { formatCurrency, formatDate } from "../../lib/format";
import type { MonthlyPlan, PlanEtfSuggestions } from "../../lib/api";
import { pct } from "./shared";
import { formatNumber } from "../../lib/format";
import { fill, useTx } from "../../lib/pageText";

/** Bond, cash and gold lines from the owner's targets (rule-based, not a forecast). */
export function EtfLines({ suggestions }: { suggestions: PlanEtfSuggestions }) {
  const tx = useTx();
  return (
    <div className="space-y-4">
      {suggestions.lines.map((line) => (
        <div key={line.line} data-testid={`etf-line-${line.line}`} className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium text-text-primary">{line.label}</span>
            <Badge variant="secondary">{tx("Rule, not a forecast")}</Badge>
            <span className="ml-auto text-xs tabular-nums text-text-secondary">
              {fill(tx("now {now} · target {target}"), { now: pct(line.current_pct), target: pct(line.target_pct) })}
            </span>
          </div>
          {line.status === "under" && line.fund ? (
            <p className="text-sm text-text-secondary">
              <span className="font-medium text-text-primary">
                {fill(tx("Add about {amount}: {isin}."), { amount: formatCurrency(line.amount_eur ?? 0, "EUR"), isin: line.fund.isin })}{" "}
              </span>
              {line.fund.why}
            </p>
          ) : (
            <p className="text-sm text-text-secondary">{tx("Within the band; nothing to do.")}</p>
          )}
          {line.warning && <p className="text-sm text-warn">{line.warning}</p>}
          {line.evidence && <p className="text-sm text-text-secondary">{line.evidence}</p>}
          <p className="text-xs text-text-muted">{tx("Tax (estimate, not tax advice):")} {line.tax_note}</p>
        </div>
      ))}
    </div>
  );
}

/** What the capital ladder allows for stock picks, the lab gate's last run, and the factor-tilt check. */
export function EvidenceBlock({ evidence }: { evidence: NonNullable<MonthlyPlan["evidence"]> }) {
  const gate = evidence.satellite.gate;
  const ladder = evidence.satellite.ladder;
  const picks = evidence.satellite.picks ?? [];
  const tx = useTx();
  return (
    <div className="space-y-2 text-sm text-text-secondary">
      <p>
        <span className="font-medium text-text-primary">{tx("Stock picks:")}</span>{" "}
        {ladder
          ? fill(tx("{weight} % of the book, funded by the {who} at stage {stage} ({name}) on the"), {
              weight: formatNumber(ladder.weight_pct, { digits: 1 }),
              who: tx(ladder.slot === "llm" ? "LLM advisor" : "rules control (Mandate B)"),
              stage: ladder.stage,
              name: tx(ladder.stage_name),
            })
          : tx("0 %: no candidate is past the Paper stage of the")}{" "}
        <Link to="/graduation" className="tap-target text-accent underline underline-offset-2">{tx("capital ladder")}</Link>.
      </p>
      {picks.length > 0 && (
        <ul className="ml-4 list-disc text-xs">
          {picks.map((p) => (
            <li key={p.isin ?? p.ticker ?? p.name}>
              {p.name}
              {p.ticker ? ` (${p.ticker})` : ""}: {fill(tx("{weight} % of the book"), { weight: formatNumber(p.weight_pct, { digits: 2 }) })}
            </li>
          ))}
        </ul>
      )}
      <p className="flex flex-wrap items-center gap-2">
        <span className="font-medium text-text-primary">{tx("Lab evidence gate:")}</span>
        {gate ? (
          <>
            {fill(tx("checked {date} against {n} trials"), { date: gate.as_of ? formatDate(gate.as_of) : tx("on an unknown date"), n: gate.n_trials })}
            {gate.stale && <Badge variant="warning">{tx("out of date")}</Badge>}
          </>
        ) : (
          tx("not checked yet")
        )}
      </p>
      <p>
        <span className="font-medium text-text-primary">{tx("Factor tilt:")}</span>{" "}
        {evidence.tilt.unlocked
          ? tx("evidence passed and a tilt fund is chosen.")
          : evidence.tilt.passed
            ? tx("evidence passed, but no tilt fund is chosen. Set one in the plan settings to use it.")
            : tx("no factor strategy has passed its evidence check yet.")}
      </p>
      <Link to="/evidence" className="tap-target text-accent underline underline-offset-2">{tx("Open the evidence page")}</Link>
    </div>
  );
}

