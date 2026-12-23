import { AlertTriangle } from "lucide-react";
import { Link } from "react-router-dom";
import { formatCurrency, formatDate, formatDateTime, formatNumber } from "../../lib/format";
import type { PlanCash, PlanSavingsPlans, RunningSavingsPlan } from "../../lib/api";
import { fill, useTx } from "../../lib/pageText";
import { useUiStore } from "../../lib/store";

const SLEEVE_NAMES: Record<string, string> = { core: "Core", tilt: "Factor tilt", satellite: "Stock picks" };

function PlanLine({ p }: { p: RunningSavingsPlan }) {
  const tx = useTx();
  const lang = useUiStore((s) => s.lang);
  return (
    <li className="flex justify-between gap-3">
      <span className="min-w-0">
        <span className="block truncate text-text-primary" title={p.isin ?? undefined}>{p.name}</span>
        <span className="text-xs text-text-secondary">
          {p.broker_label}
          {p.next_execution_date ? ` · ${fill(tx("next {date}"), { date: formatDate(p.next_execution_date) })}` : ""}
          {p.dynamization_rate ? ` · ${fill(tx("grows {rate} %/yr"), { rate: formatNumber(p.dynamization_rate, { digits: Number.isInteger(p.dynamization_rate) ? 0 : 1 }) })}` : ""}
          {p.not_running_reason === "paused" ? ` · ${tx("paused")}` : ""}
          {p.not_running_reason === "overdue" ? ` · ${tx("overdue, no run seen")}` : ""}
          {p.declared ? ` · ${tx("set by you")}` : p.inferred ? ` · ${tx("read from its orders")}` : ""}
        </span>
      </span>
      <span className="shrink-0 tabular-nums text-text-primary">
        {p.monthly_eur != null
          ? fill(tx("{amount}/month"), { amount: formatCurrency(p.monthly_eur, "EUR") })
          : p.frequency === "UNKNOWN"
            ? `${formatCurrency(p.amount_eur, "EUR")}, ${tx(p.pie_id ? "not counted" : (p.runs ?? 0) > 1 ? "schedule not recognised" : "ran once so far")}`
            : `${formatCurrency(p.amount_eur, "EUR")} ${(lang === "de" ? tx(p.frequency.toLowerCase()) : p.frequency.toLowerCase().replace(/_/g, " "))}`}
      </span>
    </li>
  );
}

/** Savings plans the brokers already run, grouped by sleeve, checked against the monthly budget. */
export function RunningPlans({ running, contribution }: { running: PlanSavingsPlans; contribution: number }) {
  const tx = useTx();
  const active = running.items.filter((p) => p.running !== false);
  const stopped = running.items.filter((p) => p.running === false);
  const groups = ["core", "tilt", "satellite"]
    .map((key) => ({ key, items: active.filter((p) => p.sleeve === key) }))
    .filter((g) => g.items.length > 0);
  const picks = running.other_budget_eur ?? 0;
  return (
    <div className="space-y-3">
      <p className="text-sm text-text-secondary">
        {fill(tx("{amount} a month, read from your broker"), { amount: formatCurrency(running.monthly_eur, "EUR") })}
        {running.synced_at ? ` ${fill(tx("as of {when}"), { when: formatDateTime(running.synced_at) })}` : ""}.
      </p>
      {running.last_fetch_failed && (
        <p className="flex gap-2 text-sm text-warning">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{tx("The last sync could not read your savings plans, so this list may be out of date. A plan you deleted can still show here.")}</span>
        </p>
      )}
      {groups.map((g) => (
        <div key={g.key}>
          <div className="flex justify-between text-xs font-medium uppercase tracking-wide text-text-secondary">
            <span>{tx(SLEEVE_NAMES[g.key] ?? g.key)}</span>
            <span className="tabular-nums">{fill(tx("{amount}/month"), { amount: formatCurrency(running.by_sleeve[g.key] ?? 0, "EUR") })}</span>
          </div>
          <ul className="mt-1 space-y-2 text-sm">
            {g.items.map((p, i) => <PlanLine key={`${p.broker}-${p.isin ?? p.name}-${i}`} p={p} />)}
          </ul>
        </div>
      ))}
      {running.core_needed_eur != null && contribution > 0 && (
        <p className="border-t border-border pt-2 text-sm text-text-secondary">
          {fill(tx("Budget check: of your {amount} a month,"), { amount: formatCurrency(contribution, "EUR") })}{" "}
          {picks > 0 ? `${fill(tx("{amount} goes into your own plans and"), { amount: formatCurrency(picks, "EUR") })} ` : ""}
          {fill(tx("the core plans need {needed}; they run {running}."), {
            needed: formatCurrency(running.core_needed_eur, "EUR"),
            running: formatCurrency(running.by_sleeve.core ?? 0, "EUR"),
          })}
        </p>
      )}
      {stopped.length > 0 && (
        <div>
          <div className="text-xs font-medium uppercase tracking-wide text-text-secondary">{tx("Not running (not counted)")}</div>
          <ul className="mt-1 space-y-2 text-sm">
            {stopped.map((p, i) => <PlanLine key={`${p.broker}-${p.isin ?? p.name}-${i}`} p={p} />)}
          </ul>
        </div>
      )}
    </div>
  );
}

/** Overnight/Tagesgeld-type savings and free broker cash against the fixed emergency reserve. Giro money never counts. */
export function CashBreakdown({ cash }: { cash: PlanCash }) {
  const tx = useTx();
  const total = cash.savings_eur + cash.broker_cash_eur;
  return (
    <div className="space-y-1 text-sm tabular-nums">
      <p className="pb-1 text-text-secondary">
        {tx("Savings accounts and free broker cash; your giro account is spending money and never counts.")}
      </p>
      <div className="flex justify-between gap-3">
        <span className="text-text-secondary">{tx("Overnight / savings accounts (Scalable overnight, DKB Tagesgeld)")}</span>
        <span className="shrink-0">{formatCurrency(cash.savings_eur, "EUR")}</span>
      </div>
      <div className="flex justify-between"><span className="text-text-secondary">{tx("Free at the broker")}</span><span>{formatCurrency(cash.broker_cash_eur, "EUR")}</span></div>
      {cash.reserve_set ? (
        <>
          <div className="flex justify-between"><span className="text-text-secondary">{tx("Emergency reserve")}</span><span>−{formatCurrency(cash.emergency_reserve_eur, "EUR")}</span></div>
          <div className="flex justify-between border-t border-border pt-1 font-medium text-text-primary">
            <span>{tx("Investable")}</span><span>{formatCurrency(cash.investable_eur, "EUR")}</span>
          </div>
        </>
      ) : (
        total > 0 && (
          <p className="pt-1 text-text-secondary">
            {tx("Set your emergency reserve to see how much is investable:")} <Link to="/settings/profile#monthly-plan" className="tap-target text-accent underline underline-offset-2">{tx("Plan settings")}</Link>
          </p>
        )
      )}
    </div>
  );
}

