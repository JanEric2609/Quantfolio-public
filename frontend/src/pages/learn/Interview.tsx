import { useTx } from "../../lib/pageText";
import { INTERVIEW } from "./pitchData";

/** Likely interview questions with a short spoken answer each. */
export function Interview() {
  const tx = useTx();
  return (
    <div className="space-y-3" data-testid="learn-interview">
      <p className="text-xs text-text-muted">{tx("Short answers to say out loud. Open one, say it in your own words, then check.")}</p>
      <div className="grid gap-3 xl:grid-cols-2">
        {INTERVIEW.map((x) => (
          <details key={x.q} className="group rounded-2xl bg-surface p-5">
            <summary className="cursor-pointer list-none text-sm font-semibold text-text-primary marker:hidden">
              <span className="mr-2 text-accent group-open:hidden">+</span><span className="mr-2 hidden text-accent group-open:inline">-</span>{tx(x.q)}
            </summary>
            <p className="mt-3 text-sm leading-relaxed text-text-secondary">{tx(x.a)}</p>
          </details>
        ))}
      </div>
    </div>
  );
}
