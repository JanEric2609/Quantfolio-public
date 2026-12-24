import { Link } from "react-router-dom";
import { fill, useTx } from "../../lib/pageText";
import { ArrowRight, Banknote, CalendarCheck, Compass, FlaskConical, Lock, Radar, ShieldCheck, Sparkles, Landmark, Brain, type LucideIcon } from "lucide-react";

interface Step { n: number; icon: LucideIcon; title: string; text: string; why: string; to: string; cta: string }

const STEPS: Step[] = [
  { n: 1, icon: Banknote, title: "Your real money", text: "Brokers sync read-only. Quantfolio never trades for you.", why: "One combined book across DKB, Scalable and Trading 212, so every other number starts from what you actually own.", to: "/portfolio/holdings", cta: "Open Portfolio" },
  { n: 2, icon: CalendarCheck, title: "This month's plan", text: "New money goes to what is below target. Sells only past a 5-point band.", why: "Buying with new money costs no tax and no spread twice. The plan changes only when a sleeve drifts far enough to matter.", to: "/plan", cta: "Open This month" },
  { n: 3, icon: Compass, title: "Ideas", text: "Discover scans the universe and ranks candidates. Nothing is bought from it automatically.", why: "A ranked list is a hypothesis, not a recommendation. It is research until the evidence step says otherwise.", to: "/discover", cta: "Open Discover" },
  { n: 4, icon: FlaskConical, title: "Paper books", text: "Every idea is first tested with fake money against MSCI World.", why: "The same start held in MSCI World is the yardstick, so a paper book only counts when it beats doing nothing.", to: "/paper", cta: "Open Paper books" },
  { n: 5, icon: ShieldCheck, title: "Evidence", text: "A strategy earns real weight only after enough forward results beat chance.", why: "Skill and harm are tracked as running evidence. Weight goes 0 %, tuition, 10 %, 15 %, one rung at a time.", to: "/trust", cta: "Open Can I trust it?" },
  { n: 6, icon: Radar, title: "Market state", text: "The badge at the top says bull, sideways or bear, from volatility, VIX and credit spreads.", why: "It reweights strategies and tints the app. It never sells your holdings on its own.", to: "/quantlab/regime", cta: "See the regime" },
];

interface Guardrail { icon: LucideIcon; title: string; text: string }

const GUARDRAILS: Guardrail[] = [
  { icon: Lock, title: "Read-only brokers", text: "No order path to DKB, Scalable or Trading 212." },
  { icon: Sparkles, title: "Paper only", text: "The desk and algo books place no orders; the index rule's CFD line is yours to place by hand." },
  { icon: Landmark, title: "Tax is an estimate", text: "Every tax figure says so. The broker statement is the truth." },
  { icon: Brain, title: "Local model", text: "Runs on your own server; a cloud model only if you switch the fallback on." },
];

/** The whole system in six cards, each linking to the live page it describes, plus the standing guardrails. */
export function HowItWorks() {
  const tx = useTx();
  return (
    <div className="space-y-5">
      <ol className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3" aria-label={tx("How Quantfolio works")} data-testid="how-it-works">
        {STEPS.map((s) => (
          <li key={s.n} className="flex flex-col rounded-2xl bg-surface p-5">
            <div className="flex items-center gap-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-accent/15 text-accent">
                <s.icon className="h-5 w-5" aria-hidden="true" />
              </span>
              <span className="text-xs font-semibold uppercase tracking-wider text-text-muted">{fill(tx("Step {n}"), { n: s.n })}</span>
            </div>
            <p className="mt-3 text-base font-semibold text-text-primary">{tx(s.title)}</p>
            <p className="mt-1 text-sm text-text-secondary">{tx(s.text)}</p>
            <p className="mt-2 text-xs leading-relaxed text-text-muted">{tx(s.why)}</p>
            <Link to={s.to} className="mt-auto inline-flex items-center gap-1 pt-4 text-sm font-medium text-accent hover:underline">
              {tx(s.cta)} <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </li>
        ))}
      </ol>
      <h2 id="guardrails-caption" className="pt-2 text-sm font-semibold text-text-muted">{tx("Standing guardrails")}</h2>
      <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4" aria-labelledby="guardrails-caption" data-testid="guardrails">
        {GUARDRAILS.map((g) => (
          <li key={g.title} className="flex items-start gap-3 rounded-2xl bg-surface-2 p-4">
            <g.icon className="mt-0.5 h-4 w-4 shrink-0 text-accent" aria-hidden="true" />
            <div className="min-w-0">
              <p className="text-sm font-semibold text-text-primary">{tx(g.title)}</p>
              <p className="text-xs text-text-secondary">{tx(g.text)}</p>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
