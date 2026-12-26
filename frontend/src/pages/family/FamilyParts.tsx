import { DonutChart } from "../../components/charts/DonutChart";
import { GlossaryTooltip } from "../../components/composed/GlossaryTooltip";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { formatCurrency, formatPercent } from "../../lib/format";
import { useT, type TextKey } from "../../lib/i18n";
import { PALETTE } from "../../lib/theme/echarts-bloomberg";

export const TYPE_KEY: Record<string, TextKey> = { etf: "typeEtf", stock: "typeStock", other: "typeOther",
  bonds: "typeBonds", money_market: "typeMoneyMarket", commodities: "typeCommodities", crypto: "typeCrypto",
  real_estate: "typeRealEstate", derivatives: "typeDerivatives" };

/** What the wealth is made of: a ring and the same parts as a list with amounts, money in the account included. */
export function FamilyParts({ parts, cash }: { parts: { type: string; value: number }[]; cash: number }) {
  const { t } = useT();
  const all = [...parts, ...(cash > 0 ? [{ type: "account", value: cash }] : [])].filter((p) => p.value > 0).sort((a, b) => b.value - a.value);
  const total = all.reduce((sum, p) => sum + p.value, 0);
  if (total <= 0) return null;
  const name = (type: string) => (type === "account" ? t("cashInAccount") : TYPE_KEY[type] ? t(TYPE_KEY[type]) : type);
  return (
    <Card>
      <CardHeader><CardTitle as="h2">{t("wealthParts")}</CardTitle></CardHeader>
      <CardContent className="grid items-center gap-4 sm:grid-cols-[14rem_1fr]">
        <DonutChart
          height={220}
          innerRadius={55}
          showLegend={false}
          maxSlices={PALETTE.length}
          ariaLabel={t("wealthParts")}
          slices={all.map((p) => ({ name: name(p.type), value: p.value }))}
        />
        <ul className="divide-y divide-border">
          {all.map((p, i) => (
            <li key={p.type} className="flex items-center gap-3 py-2">
              <span aria-hidden className="h-3 w-3 shrink-0 rounded-full" style={{ background: PALETTE[i % PALETTE.length] }} />
              <span className="min-w-0 flex-1 break-words">{p.type === "etf" ? <GlossaryTooltip k="etf" iconOnly>{name(p.type)}</GlossaryTooltip> : name(p.type)}</span>
              <span className="shrink-0 text-right tabular-nums">
                <span className="block font-medium">{formatCurrency(p.value)}</span>
                <span className="block text-sm text-text-secondary">{formatPercent(p.value / total, { digits: 0 })}</span>
              </span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
