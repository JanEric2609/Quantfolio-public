import { Check } from "lucide-react";
import { CV_BULLETS, FACTS, PILLARS, PITCH } from "./pitchData";

/** The 60-second story: what it is, why it exists, how big it is, and CV lines. */
export function Story() {
  return (
    <div className="space-y-5" data-testid="learn-story">
      <section className="rounded-2xl bg-surface p-6 lg:p-8">
        <p className="text-xs font-semibold uppercase tracking-wider text-accent">In one line</p>
        <p className="mt-2 max-w-4xl text-xl font-semibold leading-snug tracking-tight text-text-primary lg:text-2xl">{PITCH.oneLine}</p>
        <div className="mt-5 grid gap-4 md:grid-cols-2">
          <div><p className="text-xs font-semibold uppercase tracking-wider text-text-muted">The problem</p><p className="mt-1 text-sm text-text-secondary">{PITCH.problem}</p></div>
          <div><p className="text-xs font-semibold uppercase tracking-wider text-text-muted">The answer</p><p className="mt-1 text-sm text-text-secondary">{PITCH.answer}</p></div>
        </div>
      </section>
      <ul className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6" aria-label="Size of the project">
        {FACTS.map((f) => (
          <li key={f.label} className="rounded-2xl bg-surface p-4">
            <p className="text-2xl font-semibold tabular-nums text-text-primary">{f.value}</p>
            <p className="mt-1 text-xs text-text-muted">{f.label}</p>
          </li>
        ))}
      </ul>
      <ul className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4" aria-label="Four pillars">
        {PILLARS.map((p) => (
          <li key={p.title} className="rounded-2xl bg-surface p-5">
            <span className="flex h-10 w-10 items-center justify-center rounded-full bg-accent/15 text-accent"><p.icon className="h-5 w-5" aria-hidden="true" /></span>
            <p className="mt-3 text-base font-semibold text-text-primary">{p.title}</p>
            <p className="mt-1 text-sm text-text-secondary">{p.text}</p>
          </li>
        ))}
      </ul>
      <section className="rounded-2xl bg-surface p-5" aria-labelledby="cv-heading">
        <h2 id="cv-heading" className="text-base font-semibold text-text-primary">CV and cover letter lines</h2>
        <ul className="mt-3 grid gap-2 lg:grid-cols-2">
          {CV_BULLETS.map((b) => (
            <li key={b} className="flex items-start gap-2 text-sm text-text-secondary">
              <Check className="mt-0.5 h-4 w-4 shrink-0 text-accent" aria-hidden="true" />{b}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
