
import { useTx } from "../../lib/pageText";/** The six things any result has to state before it counts (roadmap L-E3). A missing one says so. */
export interface EvidenceLines {
  window?: string | null;
  cutoff?: string | null;
  breakEven?: string | null;
  trials?: string | null;
  statistic?: string | null;
  sameMarket?: string | null;
}

const LINES: [keyof EvidenceLines, string][] = [
  ["window", "Tested on"],
  ["cutoff", "Model's knowledge"],
  ["breakEven", "Cost it survives"],
  ["trials", "Ideas tried"],
  ["statistic", "After counting the tries"],
  ["sameMarket", "Same-market comparison"],
];

export function EvidenceCard(lines: EvidenceLines) {
  const tx = useTx();
  return (
    <dl className="space-y-1 text-xs" data-testid="evidence-card">
      {LINES.map(([key, label]) => (
        <div key={key} className="flex flex-wrap justify-between gap-x-3">
          <dt className="text-text-muted">{tx(label)}</dt>
          <dd className={lines[key] ? "text-right" : "text-right text-text-muted"}>{lines[key] ?? tx("not measured")}</dd>
        </div>
      ))}
    </dl>
  );
}
