import { useQuery } from "@tanstack/react-query";
import { Badge } from "../../components/ui/badge";
import { formatCurrency, formatMonth } from "../../lib/format";
import { listPlanActions, type StoredPlanAction } from "../../lib/api";
import { Details } from "./shared";
import { fill, useTx } from "../../lib/pageText";
import { useUiStore } from "../../lib/store";

export interface MonthSummary {
  month: string;
  done: number;
  total: number;
  amountEur: number;
}

/** Past months' stored steps, newest first: how many were carried out (a synced order matched them). */
export function summariseMonths(actions: StoredPlanAction[], currentMonth: string): MonthSummary[] {
  const byMonth = new Map<string, MonthSummary>();
  for (const a of actions) {
    if (a.month === currentMonth || a.kind === "one_off") continue;
    const m = byMonth.get(a.month) ?? { month: a.month, done: 0, total: 0, amountEur: 0 };
    m.total += 1;
    m.amountEur += a.amount_eur;
    if (a.status === "fulfilled") m.done += 1;
    byMonth.set(a.month, m);
  }
  return [...byMonth.values()].sort((a, b) => b.month.localeCompare(a.month));
}

/** "Earlier months": the plan is stored each month, so you can see what you did with it. */
export function EarlierMonths({ currentMonth }: { currentMonth: string }) {
  const q = useQuery({ queryKey: ["plan", "actions"], queryFn: listPlanActions, staleTime: 600_000 });
  const tx = useTx();
  const lang = useUiStore((s) => s.lang);
  const months = summariseMonths(q.data ?? [], currentMonth).slice(0, 6);
  if (months.length === 0) return null;
  return (
    <Details title={tx("Earlier months")} summary={fill(tx("{n} stored"), { n: months.length })}>
      <ul className="divide-y divide-border" data-testid="earlier-months">
        {months.map((m) => (
          <li key={m.month} className="flex items-center justify-between gap-3 py-2 text-sm">
            <span className="text-text-primary">{formatMonth(`${m.month}-01`, { locale: lang === "de" ? "de-DE" : "en-GB" })}</span>
            <span className="flex items-center gap-3">
              <span className="tabular-nums text-text-secondary">{formatCurrency(m.amountEur, "EUR")}</span>
              <Badge variant={m.done === m.total ? "success" : "secondary"}>
                {fill(tx("{done} of {total} done"), { done: m.done, total: m.total })}
              </Badge>
            </span>
          </li>
        ))}
      </ul>
      <p className="text-xs text-text-muted">{tx("A step counts as done when a later broker sync finds the matching order.")}</p>
    </Details>
  );
}
