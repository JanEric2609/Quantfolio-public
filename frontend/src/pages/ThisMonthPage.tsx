import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { AlertTriangle, CalendarCheck, Info, RefreshCw, Settings2 } from "lucide-react";
import { CrashGuardBanner } from "../components/composed/CrashGuardBanner";
import { PageHeader } from "../components/composed/PageHeader";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../components/ui/card";
import { Badge } from "../components/ui/badge";
import { Button } from "../components/ui/button";
import { Skeleton } from "../components/ui/skeleton";
import { formatCurrency, formatDate, formatDateTime, formatMonth, formatNumber } from "../lib/format";
import { getMonthlyPlan } from "../lib/api";
import { ActionRow, buysByBroker } from "./plan/ActionList";
import { CashBreakdown, RunningPlans } from "./plan/RunningPlans";
import { EtfLines, EvidenceBlock } from "./plan/EvidenceBlock";
import { EarlierMonths } from "./plan/EarlierMonths";
import { SleeveRow } from "./plan/SleeveRows";
import { Details } from "./plan/shared";
import { fill, useTx } from "../lib/pageText";
import { useUiStore } from "../lib/store";

/**
 * "This month" answers one question: what do I do with this month's money?
 * 1. the action (amount, where, steps); 2. the plan against its targets after
 * this month; 3. everything else collapsed under "More detail".
 */
export function ThisMonthPage() {
  const tx = useTx();
  const lang = useUiStore((s) => s.lang);
  const plan = useQuery({ queryKey: ["plan", "month"], queryFn: getMonthlyPlan });

  if (plan.isLoading) {
    return (
      <div className="space-y-6">
        <PageHeader title={tx("This month")} icon={<CalendarCheck className="h-6 w-6" />} />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-56 w-full" />
      </div>
    );
  }

  if (plan.isError || !plan.data) {
    return (
      <div className="space-y-6">
        <PageHeader title={tx("This month")} icon={<CalendarCheck className="h-6 w-6" />} />
        <Card>
          <CardContent className="flex items-center justify-between gap-3 pt-6">
            <div className="flex items-center gap-2 text-sm text-danger">
              <AlertTriangle className="h-4 w-4" />
              {plan.error instanceof Error ? plan.error.message : tx("Could not load this month's plan.")}
            </div>
            <Button variant="outline" size="sm" onClick={() => plan.refetch()}>
              <RefreshCw className="mr-2 h-4 w-4" /> {tx("Retry")}
            </Button>
          </CardContent>
        </Card>
      </div>
    );
  }

  const data = plan.data;
  const budget = data.tracking_error_budget ?? { label: tx("Unknown"), tilt_max_pct: 0, satellite_max_pct: 0 };
  const actions = data.actions ?? [];
  const sleeves = data.sleeves ?? [];
  const notes = data.notes ?? [];
  const running = data.savings_plans && data.savings_plans.items.length > 0 ? data.savings_plans : null;
  const required = actions.filter((a) => a.kind !== "one_off");
  const optional = actions.filter((a) => a.kind === "one_off");
  const where = buysByBroker(required, data.broker_label ?? "your broker");
  const etf = data.etf_suggestions;
  const ladder = data.evidence?.satellite.ladder;

  return (
    <div className="space-y-6">
      <PageHeader
        title={tx("This month")}
        subtitle={formatMonth(data.month, { locale: lang === "de" ? "de-DE" : "en-GB" })}
        icon={<CalendarCheck className="h-6 w-6" />}
        actions={
          <Button asChild variant="outline" size="sm">
            <Link to="/settings/profile#monthly-plan"><Settings2 className="mr-2 h-4 w-4" /> {tx("Plan settings")}</Link>
          </Button>
        }
      />

      <CrashGuardBanner />

      {/* 1. The answer: what to do with this month's money. */}
      <Card className={data.no_change ? "border-success/40" : undefined} data-testid="month-action">
        <CardHeader className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium uppercase tracking-wide text-text-secondary">{tx("What to do")}</span>
            {data.no_change && <Badge variant="success">{tx("No change")}</Badge>}
            {!data.never_sells && <Badge variant="warning">{tx("Rebalance")}</Badge>}
          </div>
          <div className="text-4xl font-semibold tabular-nums text-text-primary" data-testid="month-amount">
            {formatCurrency(data.contribution_eur, "EUR")}
          </div>
          <CardTitle as="h2" className="text-lg font-medium leading-snug text-text-secondary">{lang === "de" ? (data.headline_de ?? data.headline) : data.headline}</CardTitle>
          {/* With one broker and one line, the line below already says where. */}
          {(where.length > 1 || required.length > 1) && (
            <p className="text-sm text-text-secondary" data-testid="month-where">
              {where.map(([broker, eur], i) => (
                <span key={broker}>
                  {i > 0 ? " · " : ""}
                  <span className="font-medium tabular-nums text-text-primary">{formatCurrency(eur, "EUR")}</span> {tx("at")} {broker}
                </span>
              ))}
            </p>
          )}
          {!data.has_holdings && (
            <CardDescription>
              {tx("No holdings yet, so the split below starts from an empty book. Sync DKB, Scalable Capital or Trading 212, and enter positions held elsewhere under Portfolio → Holdings, to see your sleeves.")}
            </CardDescription>
          )}
        </CardHeader>
        {required.length > 0 && (
          <CardContent>
            {required.map((a, i) => <ActionRow key={`${i}-${a.sleeve}-${a.kind}-${a.isin ?? ""}`} action={a} />)}
          </CardContent>
        )}
        {optional.length > 0 && (
          <CardContent className="pt-0">
            <div className="text-xs font-medium uppercase tracking-wide text-text-secondary">{tx("Optional, from cash above your reserve")}</div>
            {optional.map((a, i) => <ActionRow key={`opt-${i}-${a.sleeve}-${a.isin ?? ""}`} action={a} />)}
          </CardContent>
        )}
        {notes.length > 0 && (
          <CardContent className="space-y-2 pt-0">
            {notes.slice(0, 1).map((n) => <NoteLine key={n} text={n} />)}
            {notes.length > 1 && (
              <details className="group" data-testid="month-more-notes">
                <summary className="tap-target cursor-pointer text-sm text-accent">
                  {fill(tx(notes.length === 2 ? "{n} more note" : "{n} more notes"), { n: notes.length - 1 })}
                </summary>
                <div className="mt-2 space-y-2">{notes.slice(1).map((n) => <NoteLine key={n} text={n} />)}</div>
              </details>
            )}
          </CardContent>
        )}
      </Card>

      {data.holdings_synced_at && Date.now() - new Date(data.holdings_synced_at).getTime() > 3 * 86_400_000 && (
        <p className="flex items-center gap-2 text-sm text-warning" data-testid="month-stale">
          <AlertTriangle className="h-4 w-4" /> {fill(tx("Holdings last synced {when}. Sync before you act."), { when: formatDateTime(data.holdings_synced_at) })}
        </p>
      )}

      {/* Plan vs target: the page's best picture, so it is not hidden. */}
      {sleeves.length > 0 && (
        <Card data-testid="month-plan-vs-target">
          <CardHeader>
            <CardTitle as="h2" className="text-base">{tx("Your plan vs target")}</CardTitle>
            <CardDescription>
              {tx("Bar: today's share. Tick: target. Faint band: cap.")}{" "}
              <Link to="/portfolio/risk" className="tap-target text-accent underline underline-offset-2">{tx("What the book is exposed to")}</Link>
            </CardDescription>
          </CardHeader>
          <CardContent>
            <ul className="divide-y divide-border">
              {sleeves.map((s) => (
                <SleeveRow
                  key={s.key}
                  sleeve={s}
                  lookThrough={s.key === "core" ? data.core_look_through : null}
                  fund={data.suggested_funds?.find((f) => f.sleeve === s.key) ?? null}
                />
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      {/* The sleeve row already says why stock picks are at 0 %; this line adds the ladder stage once there is one. */}
      {(ladder ?? sleeves.length === 0) && (
      <p className="text-sm text-text-secondary" data-testid="month-picks-row">
        <span className="font-medium text-text-primary">{tx("Stock picks:")}</span>{" "}
        {ladder
          ? fill(tx("{weight} % (stage {stage}, {name})"), {
              weight: formatNumber(ladder.weight_pct, { digits: 1 }),
              stage: ladder.stage,
              name: tx(ladder.stage_name),
            })
          : tx("0 % (needs: a candidate past the paper stage)")}
        {" · "}
        <Link to="/evidence" className="tap-target text-accent underline underline-offset-2">{tx("Evidence")}</Link>
      </p>
      )}

      {/* Everything else, collapsed. */}
      <section className="space-y-3" aria-labelledby="month-more">
        <h2 id="month-more" className="text-sm font-semibold text-text-primary">{tx("More detail")}</h2>
        {(data.cash || running || (etf && etf.lines.length > 0)) && (
        <Details title={tx("Money details")} summary={data.cash ? fill(tx("{amount} investable"), { amount: formatCurrency(data.cash.investable_eur, "EUR") }) : undefined}>
          {data.cash?.savings_pot_eur ? (
            <p className="text-sm text-text-secondary" data-testid="month-savings-pot">
              {tx("Trading 212 savings pot:")} <span className="font-medium tabular-nums text-text-primary">{formatCurrency(data.cash.savings_pot_eur, "EUR")}</span>{" "}
              {tx("(kept apart, not part of the investable cash)")}
            </p>
          ) : null}
          {data.cash && (<section><h3 className="pb-1 text-xs font-medium uppercase tracking-wide text-text-secondary">{tx("Cash")}</h3><CashBreakdown cash={data.cash} /></section>)}
          {running && (<section><h3 className="pb-1 text-xs font-medium uppercase tracking-wide text-text-secondary">{tx("Savings plans that already run")}</h3><RunningPlans running={running} contribution={data.contribution_eur} /></section>)}
          {etf && etf.lines.length > 0 && (<section><h3 className="pb-1 text-xs font-medium uppercase tracking-wide text-text-secondary">{tx("Bonds, cash and gold")}</h3><EtfLines suggestions={etf} /></section>)}
        </Details>
        )}
        {data.evidence && (
          <Details
            title={tx("Evidence details")}
            summary={
              data.evidence.satellite.gate?.as_of
                ? fill(tx("stock picks checked {date}"), { date: formatDate(data.evidence.satellite.gate.as_of) })
                : undefined
            }
          >
            <EvidenceBlock evidence={data.evidence} />
          </Details>
        )}
        <EarlierMonths currentMonth={data.month} />
        <Details title={tx("How this plan is decided")} summary={fill(tx("{label} tracking-error budget"), { label: budget.label })}>
          <div className="space-y-2 text-sm text-text-secondary">
            <ul className="list-disc space-y-1 pl-5">
              <li>{tx("New money goes to whatever is below its target.")}</li>
              <li>{fill(tx("Sales only past a {n}-point band, and never of parts that have not passed their evidence check."), { n: data.drift_band_pp ?? 5 })}</li>
              <li>{fill(tx("Orders under {amount} go to the core, so fees stay at or below 1 %."), { amount: formatCurrency(data.min_order_eur, "EUR") })}</li>
            </ul>
            {data.mix_note && <p>{data.mix_note}</p>}
            {data.acc_dist_note && <p>{data.acc_dist_note}</p>}
            {etf && etf.info.length > 0 && (
              <p className="text-xs text-text-muted">
                {tx("Other indices (information only):")} {etf.info.map((i) => i.index).join(", ")}.
                {etf.covered.length > 0 && ` ${tx("Already covered:")} ${etf.covered.map((c) => fill(tx("{index} by {fund}"), { index: c.index, fund: c.held_by })).join("; ")}.`}
              </p>
            )}
            <p>
              <Link to="/learn" className="tap-target text-accent underline underline-offset-2">{tx("How this works")}</Link>
              {" · "}
              <Link to="/evidence" className="tap-target text-accent underline underline-offset-2">{tx("Evidence")}</Link>
              {data.holdings_synced_at ? ` · ${fill(tx("Holdings as of {when}"), { when: formatDateTime(data.holdings_synced_at) })}` : ""}. {tx("Not investment advice.")}
            </p>
          </div>
        </Details>
      </section>
    </div>
  );
}

function NoteLine({ text }: { text: string }) {
  return (
    <p className="flex gap-2 text-sm text-text-secondary">
      <Info className="mt-0.5 h-4 w-4 shrink-0" /> <span>{text}</span>
    </p>
  );
}
