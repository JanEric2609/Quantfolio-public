import { fill, translateText } from "../../lib/pageText";
import { formatCurrency } from "../../lib/format";
import { fundFees, type FeePosition } from "../../lib/fundFees";
import { useUiStore } from "../../lib/store";
import { Card, CardContent, CardHeader, CardTitle } from "../ui/card";

/** What the fund costs of today's holdings add up to over the years. Nothing to show without a known cost. */
export function FundFees({ positions, lang }: { positions: FeePosition[]; lang?: "en" | "de" }) {
  const stored = useUiStore((s) => s.lang);
  const fees = fundFees(positions);
  if (!fees) return null;
  const t = (en: string, values: Record<string, string | number> = {}) => fill(translateText(lang ?? stored, en), values);
  return (
    <Card data-testid="fund-fees">
      <CardHeader className="pb-3">
        <CardTitle as="h2" className="text-base font-medium text-text-secondary">{t("Fund costs")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-1">
        <p>{t("About {amount} a year.", { amount: formatCurrency(fees.perYear) })}</p>
        <p>{t("Over 10 years about {ten}, over 20 years about {twenty}.", { ten: formatCurrency(fees.in10), twenty: formatCurrency(fees.in20) })}</p>
        <p className="text-sm text-text-secondary">
          {t("An estimate for today's funds, if they grew 5 % a year. The fund takes these costs itself; you get no bill.")}
          {fees.unknown > 0 ? ` ${t("Cost unknown for {count} more.", { count: fees.unknown })}` : ""}
        </p>
      </CardContent>
    </Card>
  );
}
