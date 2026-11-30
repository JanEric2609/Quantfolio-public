import { Link } from "react-router-dom";
import { ArrowDown } from "lucide-react";

interface Step { n: number; title: string; text: string; to: string; cta: string }

const STEPS: Step[] = [
  { n: 1, title: "Your real money", text: "Brokers sync read-only. Quantfolio never trades for you.", to: "/portfolio/holdings", cta: "Open Portfolio" },
  { n: 2, title: "This month's plan", text: "New money goes to what is below target. Sells only past a 5-point band.", to: "/plan", cta: "Open This month" },
  { n: 3, title: "Ideas", text: "Discover scans the universe and ranks candidates. Nothing is bought from it automatically.", to: "/discover", cta: "Open Discover" },
  { n: 4, title: "Paper books", text: "Every idea is first tested with fake money against MSCI World.", to: "/evidence", cta: "Open Strategy lab" },
  { n: 5, title: "Evidence", text: "A strategy earns real weight only after enough forward results beat chance.", to: "/trust", cta: "Open Can I trust it?" },
  { n: 6, title: "Market state", text: "The badge at the top says bull, sideways or bear, from volatility, VIX and credit spreads.", to: "/quantlab/regime", cta: "See the regime" },
];

/** The whole system in six short cards, each linking to the live page it describes. */
export function HowItWorks() {
  return (
    <ol className="space-y-2" aria-label="How Quantfolio works" data-testid="how-it-works">
      {STEPS.map((s, i) => (
        <li key={s.n}>
          <div className="flex items-start gap-3 rounded-lg border border-border bg-surface p-4">
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-accent/15 text-sm font-semibold text-accent">{s.n}</span>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-text-primary">{s.title}</p>
              <p className="text-sm text-text-secondary">{s.text}</p>
            </div>
            <Link to={s.to} className="shrink-0 self-center text-xs font-medium text-accent hover:underline">{s.cta}</Link>
          </div>
          {i < STEPS.length - 1 && <ArrowDown className="mx-auto my-1 h-4 w-4 text-text-muted" aria-hidden="true" />}
        </li>
      ))}
    </ol>
  );
}
