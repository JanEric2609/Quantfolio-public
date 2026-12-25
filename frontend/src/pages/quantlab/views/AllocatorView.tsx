import { useTx, fill } from "../../../lib/pageText";
import { useState } from "react";
import { useInFamily } from "../../../lib/useInFamily";
import { Info, XCircle } from "lucide-react";
import { formatCurrency, formatNumber, formatPercent } from "../../../lib/format";
import { Skeleton } from "../../../components/ui/skeleton";
import { EmptyState } from "../../../components/shared/EmptyState";
import { useQuantAllocator, useSaveAllocatorUniverse } from "../hooks/useQuantAllocator";
import { SummaryStrip } from "../components/SummaryStrip";
import type { MetricItem } from "../components/SummaryStrip";
import type { NewMoneyPlan } from "../../../lib/api";
import { Table } from "../../../components/ui/table";
import { ToggleGroup, ToggleGroupItem } from "../../../components/ui/toggle-group";
import { Disclosure } from "../../../components/composed/Disclosure";
import { decimal } from "../../../lib/formInput";

const pct = (v?: number | null, digits = 1) => formatPercent(v, { digits });
const eur = (v?: number | null) => (v == null ? "-" : formatCurrency(v, "EUR", { digits: 0 }));
const ORDER = ["min_variance", "erc", "hrp", "equal"];
const ISIN_RE = /^[A-Z]{2}[A-Z0-9]{9}[0-9]$/;

const WHY: Record<string, string> = {
  min_variance: "Aims for the calmest mix; can lean heavily on one or two funds.",
  erc: "Every fund adds the same share of the book's risk (Maillard, Roncalli and Teiletche 2010).",
  hrp: "Groups similar funds first, then splits risk between the groups (López de Prado 2016).",
  equal: "Every fund the same weight. Hard to beat out of sample (DeMiguel, Garlappi and Uppal 2009).",
};

/**
 * How to split the next monthly contribution across a list of candidate ETFs.
 * Targets use only the covariance of EUR returns (no expected returns); the new
 * money goes to the most underweight candidate first and nothing is sold.
 */
export function AllocatorView() {
  const tx = useTx();
  // The candidate list and the monthly amount are the owner's settings; a member picks an amount only.
  const inFamily = useInFamily();
  const [cap, setCap] = useState<number | undefined>(undefined);
  const [amountText, setAmountText] = useState("");
  const [newIsin, setNewIsin] = useState("");
  const [picked, setPicked] = useState<string>("");
  const amountNum = decimal(amountText);
  const amount = amountText.trim() !== "" && Number.isFinite(amountNum) && amountNum >= 0 ? amountNum : undefined;
  const alloc = useQuantAllocator({ amount, maxWeight: cap });
  const save = useSaveAllocatorUniverse();

  if (alloc.isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-40 w-full" />
      </div>
    );
  }
  if (alloc.error) {
    return (
      <EmptyState
        icon={XCircle}
        title={tx("Failed to load the allocator")}
        description={alloc.error instanceof Error ? alloc.error.message : tx("An unexpected error occurred.")}
      />
    );
  }
  const data = alloc.data;
  const universe = data?.universe ?? [];
  const isins = universe.map((u) => u.isin);
  const assets = data?.assets ?? [];
  const plans = ORDER.filter((k) => data?.plans?.[k]).map((k) => [k, data!.plans![k]] as [string, NewMoneyPlan]);
  const hist = data?.history;
  const activeKey = plans.some(([k]) => k === picked) ? picked : (plans[0]?.[0] ?? "");
  const active = plans.find(([k]) => k === activeKey)?.[1];
  const notes: { id: string; text: string }[] = [
    hist?.limited_by ? { id: "history-warning", text: fill(tx("History: {days} days, limited by {limited_by}. A young fund shortens the sample for all candidates."), { days: hist.days, limited_by: hist.limited_by }) } : null,
    data?.overlap_note ? { id: "overlap-note", text: data.overlap_note } : null,
    (data?.unresolved?.length ?? 0) > 0 ? { id: "unresolved", text: fill(tx("No ticker found for {n}; left out."), { n: data!.unresolved!.join(", ") }) } : null,
    (data?.missing_history?.length ?? 0) > 0 ? { id: "missing", text: fill(tx("No price history for {n}; left out."), { n: data!.missing_history!.join(", ") }) } : null,
  ].filter((n): n is { id: string; text: string } => n !== null);

  const addIsin = () => {
    const isin = newIsin.trim().toUpperCase();
    if (!ISIN_RE.test(isin) || isins.includes(isin)) return;
    save.mutate([...isins, isin], { onSuccess: () => setNewIsin("") });
  };
  const newIsinBad = newIsin.trim() !== "" && !ISIN_RE.test(newIsin.trim().toUpperCase());

  const metrics: MetricItem[] = [
    { label: tx("To invest"), value: eur(data?.contribution_eur), hint: amount != null ? tx("your amount") : inFamily ? tx("enter an amount below") : tx("monthly setting") },
    { label: tx("Candidates"), value: String(universe.length), hint: fill(tx("{n} with prices"), { n: assets.length }) },
    { label: tx("History"), value: hist ? fill(tx("{n} days"), { n: hist.days }) : "-", hint: hist?.start ? fill(tx("{from} to {to}"), { from: hist.start, to: hist.end ?? "" }) : undefined },
    ...(active ? [{ label: tx("Mix volatility"), value: pct(active.volatility), hint: tx("yearly, selected method") }] : []),
  ];
  const maxAfter = Math.max(0.01, ...assets.map((a) => Math.max(data?.weights_current?.[a] ?? 0, active?.target_weights[a] ?? 0)));

  return (
    <div className="space-y-0">
      <SummaryStrip metrics={metrics} />
      <div className="space-y-4 pt-4">
        <section className="flex flex-wrap items-end gap-x-4 gap-y-3 rounded-md bg-surface p-3 text-xs">
          <label className="flex flex-col gap-1">
            <span className="text-text-muted">{tx("Amount (€)")}</span>
            <input
              className="w-24 rounded border border-line bg-surface px-2 py-1"
              inputMode="decimal"
              value={amountText}
              placeholder={data?.contribution_eur != null ? String(data.contribution_eur) : ""}
              onChange={(e) => setAmountText(e.target.value)}
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-text-muted">{tx("Cap per fund")}</span>
            <select
              className="rounded border border-line bg-surface px-2 py-1"
              value={cap ?? ""}
              onChange={(e) => setCap(e.target.value ? Number(e.target.value) : undefined)}
            >
              <option value="">{tx("none")}</option>
              <option value="0.8">80 %</option>
              <option value="0.6">60 %</option>
              <option value="0.4">40 %</option>
            </select>
          </label>
          <div className="flex min-w-0 flex-1 flex-col gap-1">
            <span className="text-text-muted">{tx("Candidate ETFs")}{inFamily ? ` ${tx("(world and emerging markets)")}` : data?.universe_is_default ? ` ${tx("(default: your core ETFs; adding one saves your own list)")}` : ""}</span>
            <ul className="flex flex-wrap items-center gap-2" aria-label={tx("Candidate ETFs")}>
              {universe.map((u) => (
                <li key={u.isin} className="flex items-center gap-2 rounded-full border border-line px-2.5 py-1" data-testid={`cand-${u.isin}`} title={u.name ?? u.isin}>
                  <span className="font-mono">{u.ticker ?? u.isin}</span>
                  {!u.ticker && <span className="text-warn">{tx("no ticker")}</span>}
                  {!inFamily && (
                  <button
                    type="button"
                    aria-label={fill(tx("Remove {isin}"), { isin: u.isin })}
                    className="tap-target text-text-muted hover:text-danger"
                    disabled={save.isPending}
                    onClick={() => save.mutate(isins.filter((i) => i !== u.isin))}
                  >
                    ×
                  </button>
                  )}
                </li>
              ))}
              {!inFamily && (
              <li className="flex items-center gap-1">
                <input
                  className="w-36 rounded border border-line bg-surface px-2 py-1 font-mono uppercase"
                  aria-label={tx("ISIN to add")}
                  placeholder={tx("Add ISIN")}
                  value={newIsin}
                  onChange={(e) => setNewIsin(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && addIsin()}
                />
                <button
                  type="button"
                  className="rounded border border-line px-2 py-1 hover:bg-surface-2 disabled:opacity-50"
                  disabled={save.isPending || newIsin.trim() === "" || newIsinBad}
                  onClick={addIsin}
                >
                  {tx("Add ETF")}
                </button>
              </li>
              )}
            </ul>
            {newIsinBad && <span className="text-warn">{tx("An ISIN has 12 characters, e.g. IE00B4L5Y983.")}</span>}
          </div>
        </section>

        {notes.length > 0 && (
          <div className="flex items-start gap-2 rounded-md border border-warn/30 bg-warn/10 p-3 text-xs text-warn" data-testid="data-notes">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <ul className="space-y-0.5">
              {notes.map((n) => <li key={n.id} data-testid={n.id}>{n.text}</li>)}
            </ul>
          </div>
        )}
        {!data?.available && (
          <div className="rounded-md bg-surface p-3 text-sm text-text-secondary">
            {data?.reason ?? tx("Price history is needed for the allocator.")}
          </div>
        )}

        {plans.length > 0 && (
          <section className="rounded-md border border-line bg-panel">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line p-3">
              <ToggleGroup
                type="single"
                value={activeKey}
                onValueChange={(v) => v && setPicked(v)}
                className="flex-wrap justify-start"
                aria-label={tx("Target mix method")}
              >
                {plans.map(([key, p]) => (
                  <ToggleGroupItem key={key} value={key} variant="outline" size="sm" className="[@media(pointer:coarse)]:min-h-11" data-testid={`method-${key}`}>
                    {p.label} <span className="ml-1.5 font-mono text-text-muted">{pct(p.volatility)}</span>
                  </ToggleGroupItem>
                ))}
              </ToggleGroup>
              <span className="text-[11px] text-text-muted">{tx("figure = yearly volatility of the target mix")}</span>
            </div>
            {active && (
              <article className="p-3" data-testid={`plan-${activeKey}`}>
                <p className="text-sm text-text-primary" data-testid={`summary-${activeKey}`}>{active.summary}</p>
                <p className="mt-0.5 text-[11px] text-text-muted">{tx(WHY[activeKey] ?? "")}</p>
                <div className="overflow-x-auto">
                  <Table className="mt-3 w-full text-xs">
                    <thead className="text-text-muted">
                      <tr>
                        <th className="text-left font-normal">{tx("Fund")}</th>
                        <th className="w-1/3 text-left font-normal">{tx("Now vs target")}</th>
                        <th className="text-right font-normal">{tx("Target")}</th>
                        <th className="text-right font-normal">{tx("This month")}</th>
                        <th className="text-right font-normal">{fill(tx("In {n} months"), { n: active.months })}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {assets.map((a) => {
                        const now = data?.weights_current?.[a] ?? 0;
                        const tgt = active.target_weights[a] ?? 0;
                        const buy = active.eur_this_month[a] ?? 0;
                        return (
                          <tr key={a} className="border-t border-line/60">
                            <td className="py-1.5 font-mono">{a}</td>
                            <td className="py-1.5 pr-3">
                              <div className="relative h-2 rounded bg-surface-2" aria-hidden="true">
                                <div className="absolute inset-y-0 left-0 rounded bg-text-muted/50" style={{ width: `${(now / maxAfter) * 100}%` }} />
                                <div className="absolute -inset-y-0.5 w-0.5 bg-accent" style={{ left: `${(tgt / maxAfter) * 100}%` }} />
                              </div>
                              <span className="sr-only">{fill(tx("now {now}, target {tgt}"), { now: pct(now), tgt: pct(tgt) })}</span>
                            </td>
                            <td className="py-1.5 text-right font-mono tabular-nums">{pct(tgt)}</td>
                            <td className={`py-1.5 text-right font-mono tabular-nums ${buy > 0 ? "font-semibold text-success" : "text-text-muted"}`}>{eur(buy)}</td>
                            <td className="py-1.5 text-right font-mono tabular-nums">{pct(active.weights_after[a])}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </Table>
                </div>
                <p className="mt-2 text-[11px] text-text-muted">{tx("Grey bar: weight now. Blue tick: target.")}</p>
              </article>
            )}
          </section>
        )}
        {Object.keys(data?.errors ?? {}).length > 0 && (
          <p className="text-xs text-warn">{fill(tx("Not solved: {n}"), { n: Object.entries(data!.errors!).map(([k, v]) => `${k} (${v})`).join("; ") })}</p>
        )}
        <Disclosure title={tx("How this works")} summary={inFamily ? tx("A what-if on how the funds move together; not advice.") : tx("A what-if on covariance only; your real plan is on This month.")}>
          <p className="text-xs text-text-muted">
            {tx("Only the candidates above are counted, not the rest of your book. Each method gives a target mix from EUR daily returns (covariance shrunk toward a scaled identity, Ledoit-Wolf")}
            {data?.covariance ? `, ${tx("intensity")} ${formatNumber(data.covariance.shrinkage, { digits: 2 })}` : ""}
            {tx("); no expected returns are used. The money goes to the funds furthest below target and nothing is sold.")}{" "}
            {tx("“In {n} months” assumes the same amount every month and ignores price moves.").replace("{n}", String(active?.months ?? 12))}
          </p>
        </Disclosure>
      </div>
    </div>
  );
}
