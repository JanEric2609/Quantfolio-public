import { useState } from "react";
import { LineChart } from "../../components/charts/LineChart";
import { DeltaText } from "../../components/composed/DeltaText";
import { GlossaryTooltip } from "../../components/composed/GlossaryTooltip";
import { ToggleGroup, ToggleGroupItem } from "../../components/ui/toggle-group";
import { type PortfolioRange, usePortfolioHistory } from "../../hooks/usePortfolioHistory";
import { CHART_RANGES } from "../../lib/chartRange";
import { formatCurrency, formatPercent, formatSignedDelta } from "../../lib/format";
import { useT } from "../../lib/i18n";
import { useLevel } from "./familyData";

const GERMAN_RANGE: Record<PortfolioRange, string> = { "1W": "1 Woche", "1M": "1 Monat", "3M": "3 Mon.", "6M": "6 Mon.", YTD: "Seit Jan.", "1Y": "1 Jahr", "5Y": "5 Jahre", MAX: "Alles" };

/** The top of the overview, laid out like the owner's Home: the total, its change and its history. */
export function FamilyStatus({ total, cash, invested, gain }: { total: number; cash: number; invested: number | null; gain: number | null }) {
  const { t, lang } = useT();
  const { beginner } = useLevel();
  const [range, setRange] = useState<PortfolioRange>("1M");
  const history = usePortfolioHistory(range);
  const points = Array.isArray(history.data) ? history.data : [];
  const change = points.length > 1 ? points[points.length - 1].total_value - points[0].total_value : null;
  const tile = "rounded-xl bg-surface-2 p-4";
  const label = (r: (typeof CHART_RANGES)[number]) => (lang === "de" ? GERMAN_RANGE[r.key] : r.label);
  return (
    <section aria-label={t("totalValue")} className="space-y-6 rounded-2xl bg-surface p-4 sm:p-6">
      <div className="space-y-1">
        <h2 className="text-sm text-text-secondary">{t("totalValue")}</h2>
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
          <span className="font-display text-4xl font-semibold tabular-nums tracking-tight sm:text-5xl">{formatCurrency(total)}</span>
          {change !== null && <DeltaText delta={formatSignedDelta(change, "currency")} className="text-base font-medium" />}
          {change !== null && <span className="text-sm text-text-muted">{label(CHART_RANGES.find((r) => r.key === range)!)}</span>}
        </div>
        {beginner && <p className="text-sm text-text-secondary">{t("totalValueHelp")}</p>}
      </div>
      {/* A history exists only after a few daily snapshots; until then the figures stand alone. */}
      {points.length > 1 && (
        <div className="space-y-2">
          <ToggleGroup type="single" value={range} className="max-w-full flex-wrap justify-start" onValueChange={(v) => v && setRange(v as PortfolioRange)}>
            {CHART_RANGES.map((r) => <ToggleGroupItem key={r.key} value={r.key} size="sm">{label(r)}</ToggleGroupItem>)}
          </ToggleGroup>
          <LineChart
            height={220}
            area
            ariaLabel={t("totalValue")}
            series={[{ name: t("totalValue"), data: points.map((p) => [p.date, p.total_value] as [string, number]), color: "#38a8ff" }]}
            yFormat={(v) => formatCurrency(v, { digits: 0 })}
          />
        </div>
      )}
      {/* Without a purchase price there is no gain to show: say where the money is instead of two dashes. */}
      <dl className={`grid gap-3 ${gain === null ? "sm:grid-cols-2" : "sm:grid-cols-3"}`}>
        {gain === null ? (
          <div className={tile}>
            <dt className="text-sm text-text-secondary">{t("inSecurities")}</dt>
            <dd className="text-xl font-semibold tabular-nums">{formatCurrency(total - cash)}</dd>
          </div>
        ) : (
          <>
            <div className={tile}>
              <dt className="text-sm text-text-secondary">{t("invested")}</dt>
              <dd className="text-xl font-semibold tabular-nums">{formatCurrency(invested)}</dd>
            </div>
            <div className={tile}>
              <dt className="text-sm text-text-secondary"><GlossaryTooltip k="gain">{t("gain")}</GlossaryTooltip></dt>
              <dd className={`text-xl font-semibold tabular-nums ${gain >= 0 ? "text-success" : "text-danger"}`}>{formatCurrency(gain, { signed: true })}</dd>
              <dd className="text-sm text-text-secondary">
                {!beginner && invested ? `${formatPercent(gain / invested, { digits: 1, signed: true })} ${t("sincePurchase")}` : t("gainHelp")}
              </dd>
            </div>
          </>
        )}
        <div className={tile}>
          <dt className="text-sm text-text-secondary">{t("cashInAccount")}</dt>
          <dd className="text-xl font-semibold tabular-nums">{formatCurrency(cash)}</dd>
        </div>
        {gain === null && <p className="text-sm text-text-secondary sm:col-span-2">{t("gainUnknown")}</p>}
      </dl>
    </section>
  );
}
