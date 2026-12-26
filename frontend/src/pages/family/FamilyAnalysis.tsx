import { PageHeader } from "../../components/composed/PageHeader";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type PortfolioProjection, type QuantOptimisation, type QuantPortfolioRisk } from "../../lib/api";
import { formatCurrency, formatNumber, formatPercent } from "../../lib/format";
import { decimal } from "../../lib/formInput";
import { useT, type TextKey } from "../../lib/i18n";
import { LineChart } from "../../components/charts/LineChart";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { useLevel, useWealth } from "./familyData";

interface Correlation { assets: string[]; matrix: (number | null)[][] }

const HOUR = 3600_000;

function Section({ title, help, children }: { title: string; help: string; children: React.ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle as="h2">{title}</CardTitle>
        <p className="text-sm text-text-secondary">{help}</p>
      </CardHeader>
      <CardContent className="space-y-4">{children}</CardContent>
    </Card>
  );
}

function Stat({ label, value, help }: { label: string; value: string; help?: string }) {
  return (
    <div className="rounded-lg border border-border p-3">
      <p className="text-sm text-text-secondary">{label}</p>
      <p className="text-2xl font-semibold tabular-nums">{value}</p>
      {help ? <p className="text-sm text-text-secondary">{help}</p> : null}
    </div>
  );
}

function Status({ loading, error }: { loading: boolean; error: boolean }) {
  const { t } = useT();
  if (error) return <p role="alert">{t("failed")}</p>;
  return loading ? <p className="text-text-secondary">{t("loading")}</p> : null;
}

/** Symbol to the name the person knows, from their own holdings. */
function useNames() {
  const wealth = useWealth();
  const names = new Map((wealth.data?.positions ?? []).map((p) => [(p.symbol ?? "").toUpperCase(), p.name ?? p.symbol ?? ""]));
  return (symbol: string) => names.get(symbol.toUpperCase()) || symbol;
}

function Past() {
  const { t } = useT();
  const { beginner, expert } = useLevel();
  const q = useQuery({ queryKey: ["family-risk-history"], queryFn: () => api<QuantPortfolioRisk>("/api/quant/portfolio/risk"), staleTime: HOUR });
  const risk = q.data?.available ? q.data.risk : undefined;
  const pct = (v: number | null | undefined) => formatPercent(v, { digits: 1 });
  const num = (v: number | null | undefined) => (v == null ? "–" : formatNumber(v, { digits: 2 }));
  // Yearly ratios from a few weeks of prices would be noise.
  const enough = !!risk && !risk.insufficient_history;
  const stats: { label: TextKey; value: string; help?: TextKey; show: boolean }[] = risk
    ? [
        { label: "anReturn", value: enough ? pct(risk.annualised_return) : "–", help: "anReturnHelp", show: true },
        { label: "anVol", value: pct(risk.annualised_volatility), help: "anVolHelp", show: true },
        { label: "anDrop", value: pct(risk.drawdown?.max_drawdown), help: "anDropHelp", show: true },
        { label: "anSharpe", value: enough ? num(risk.sharpe) : "–", help: "anSharpeHelp", show: !beginner },
        { label: "anBeta", value: num(risk.beta), help: "anBetaHelp", show: !beginner },
        { label: "anSortino", value: enough ? num(risk.sortino) : "–", show: expert },
        { label: "anCalmar", value: enough ? num(risk.calmar) : "–", show: expert },
        { label: "anVar", value: pct(risk.historical_var), show: expert },
        { label: "anCvar", value: pct(risk.historical_cvar), show: expert },
        { label: "anAlpha", value: enough ? pct(risk.alpha) : "–", show: expert },
        { label: "anTracking", value: pct(risk.tracking_error), show: expert },
      ]
    : [];
  return (
    <Section title={t("anPast")} help={t("anPastHelp")}>
      <Status loading={q.isLoading} error={q.isError} />
      {q.data && !risk ? <p className="text-text-secondary">{t("anNoData")}</p> : null}
      {risk ? (
        <>
          {risk.equity_curve && risk.equity_curve.length > 1 ? (
            <LineChart
              height={220}
              ariaLabel={t("anLine")}
              series={[{ name: t("anLine"), data: risk.equity_curve.map((p) => [p.date, p.value] as [string, number]) }]}
              yFormat={(v) => formatCurrency(v, { digits: 0 })}
            />
          ) : null}
          {!enough ? <p className="text-sm text-warn">{t("anTooShort")}</p> : risk.short_history ? <p className="text-sm text-warn">{t("anShort")}</p> : null}
          <div className="grid gap-3 sm:grid-cols-3">
            {stats.filter((s) => s.show).map((s) => (
              <Stat key={s.label} label={t(s.label)} value={s.value} help={s.help ? t(s.help) : undefined} />
            ))}
          </div>
        </>
      ) : null}
    </Section>
  );
}

function Future() {
  const { t } = useT();
  const [years, setYears] = useState(15);
  const [monthly, setMonthly] = useState("");
  const amount = Math.max(0, Math.min(100_000, decimal(monthly) || 0));
  const q = useQuery({
    queryKey: ["family-projection", years, amount],
    queryFn: () => api<PortfolioProjection>(`/api/quant/portfolio/projection?years=${years}&contribution_eur=${amount}&paths=5000`),
    staleTime: HOUR,
    placeholderData: (previous) => previous,
  });
  const fan = q.data?.fan ?? [];
  const end = q.data?.terminal;
  const empty = !!q.data && q.data.inputs.start_value_eur <= 0 && amount <= 0;
  const euro = (v: number) => formatCurrency(v, { digits: 0 });
  const line = (key: TextKey, pick: (row: (typeof fan)[number]) => number) => ({
    name: t(key),
    data: fan.map((row) => [String(row.year), pick(row)] as [string, number]),
  });
  return (
    <Section title={t("anFuture")} help={t("anFutureHelp")}>
      <div className="flex flex-wrap items-end gap-4">
        <fieldset>
          <legend className="text-sm text-text-secondary">{t("anYears")}</legend>
          <div className="flex gap-2">
            {[5, 15, 30].map((y) => (
              <button
                key={y}
                type="button"
                aria-pressed={years === y}
                onClick={() => setYears(y)}
                className={`min-h-11 min-w-14 rounded-md border px-3 text-base ${years === y ? "border-accent bg-surface-2 font-medium" : "border-border"}`}
              >
                {y}
              </button>
            ))}
          </div>
        </fieldset>
        <label className="space-y-1">
          <span className="block text-sm text-text-secondary">{t("anMonthly")}</span>
          <input
            inputMode="decimal"
            className="h-11 w-32 rounded-md border border-border bg-surface px-3 text-base"
            value={monthly}
            placeholder="0"
            onChange={(e) => setMonthly(e.target.value)}
          />
        </label>
      </div>
      <Status loading={q.isLoading} error={q.isError} />
      {empty ? <p className="text-text-secondary">{t("anNoData")}</p> : end && !q.isError ? (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <Stat label={t("anLow")} value={euro(end.p5)} />
            <Stat label={t("anMid")} value={euro(end.median)} />
            <Stat label={t("anHigh")} value={euro(end.p95)} />
          </div>
          <p className="text-sm text-text-secondary">{t("anPaid")}: {euro(end.contributed)}</p>
          <LineChart
            height={240}
            ariaLabel={t("anFuture")}
            xType="category"
            series={[line("anHigh", (r) => r.p95), line("anMid", (r) => r.p50), line("anLow", (r) => r.p5), line("anPaid", (r) => r.contributed)]}
            yFormat={euro}
          />
        </>
      ) : null}
    </Section>
  );
}

function Together() {
  const { t } = useT();
  const { beginner } = useLevel();
  const name = useNames();
  const q = useQuery({ queryKey: ["family-correlation"], queryFn: () => api<Correlation>("/api/quant/correlation-matrix"), staleTime: HOUR });
  const assets = q.data?.assets ?? [];
  const pairs = assets
    .flatMap((a, i) => assets.slice(i + 1).map((b, j) => ({ a, b, value: q.data?.matrix[i]?.[i + 1 + j] ?? null })))
    .filter((p): p is { a: string; b: string; value: number } => p.value !== null)
    .sort((x, y) => y.value - x.value);
  const sentence = (key: TextKey, p: (typeof pairs)[number]) => (
    <p>
      {t(key)}: <span className="font-medium">{name(p.a)}</span> {t("anAnd")} <span className="font-medium">{name(p.b)}</span> ({formatNumber(p.value, { digits: 2 })})
    </p>
  );
  return (
    <Section title={t("anTogether")} help={t("anTogetherHelp")}>
      <Status loading={q.isLoading} error={q.isError} />
      {q.data && pairs.length === 0 ? <p className="text-text-secondary">{t("anOneOnly")}</p> : null}
      {pairs.length > 0 ? sentence("anMostAlike", pairs[0]) : null}
      {pairs.length > 1 ? sentence("anLeastAlike", pairs[pairs.length - 1]) : null}
      {!beginner && pairs.length > 1 ? (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr>
                <td />
                {assets.map((a, i) => <th key={a} scope="col" className="p-2 text-right font-medium">{i + 1}</th>)}
              </tr>
            </thead>
            <tbody>
              {assets.map((a, i) => (
                <tr key={a} className="border-t border-border">
                  <th scope="row" className="min-w-40 p-2 text-left font-normal">{i + 1}. {name(a)}</th>
                  {assets.map((b, j) => {
                    const v = q.data?.matrix[i]?.[j];
                    return <td key={b} className="p-2 text-right tabular-nums">{v == null ? "–" : formatNumber(v, { digits: 2 })}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </Section>
  );
}

function Mixes() {
  const { t, lang } = useT();
  const { expert } = useLevel();
  const name = useNames();
  const q = useQuery({ queryKey: ["family-mixes"], queryFn: () => api<QuantOptimisation>("/api/quant/portfolio/optimization"), staleTime: HOUR });
  const current = q.data?.current;
  const columns = q.data?.available && current && (q.data.assets?.length ?? 0) > 1
    ? [{ id: "now", label: t("anMixNow"), ...current }, ...Object.entries(q.data.methods ?? {}).map(([id, m]) => ({ id, ...m }))]
    : [];
  return (
    <Section title={t("anMixes")} help={t("anMixesHelp")}>
      <Status loading={q.isLoading} error={q.isError} />
      {q.data && columns.length === 0 ? <p className="text-text-secondary">{t("anOneOnly")}</p> : null}
      {columns.length > 0 ? (
        <div className="overflow-x-auto">
          <table className="w-full hyphens-auto text-sm" lang={lang}>
            <thead>
              <tr>
                <td />
                {columns.map((c) => <th key={c.id} scope="col" className="break-words px-1 py-2 text-right align-bottom font-medium">{c.label}</th>)}
              </tr>
            </thead>
            <tbody>
              {q.data!.assets!.map((a) => (
                <tr key={a} className="border-t border-border">
                  <th scope="row" className="min-w-28 px-1 py-2 text-left font-normal">{name(a)}</th>
                  {columns.map((c) => <td key={c.id} className="px-1 py-2 text-right tabular-nums">{formatPercent(c.weights[a] ?? 0, { digits: 0 })}</td>)}
                </tr>
              ))}
              <tr className="border-t border-border font-medium">
                <th scope="row" className="px-1 py-2 text-left">{t("anMixSwing")}</th>
                {columns.map((c) => <td key={c.id} className="px-1 py-2 text-right tabular-nums">{formatPercent(c.volatility, { digits: 1 })}</td>)}
              </tr>
              {expert && (["diversification_ratio", "effective_n"] as const).map((key) => (
                <tr key={key} className="border-t border-border">
                  <th scope="row" className="px-1 py-2 text-left font-normal">{t(key === "effective_n" ? "anEffN" : "anDivRatio")}</th>
                  {columns.map((c) => <td key={c.id} className="px-1 py-2 text-right tabular-nums">{c[key] == null ? "–" : formatNumber(c[key], { digits: 2 })}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </Section>
  );
}

/** Family "Analysis": the member's own Quant Lab, read-only, on their own holdings. Depth follows the level. */
export function FamilyAnalysis() {
  const { t } = useT();
  const { beginner } = useLevel();
  return (
    <>
      <PageHeader title={t("navAnalysis")} />
      <p className="text-text-secondary">{t("anIntro")}</p>
      <Past />
      <Future />
      <Together />
      {beginner ? <p className="text-sm text-text-secondary">{t("anMoreLevel")}</p> : <Mixes />}
    </>
  );
}
