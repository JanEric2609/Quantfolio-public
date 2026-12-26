import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Landmark } from "lucide-react";
import { PageHeader } from "../../components/composed/PageHeader";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { api } from "../../lib/api";
import { formatCurrency } from "../../lib/format";
import { decimal } from "../../lib/formInput";
import { useT, type TextKey } from "../../lib/i18n";

interface Estimate {
  tax_year: number;
  dividends_taxable_eur: number;
  vorabpauschale_taxable_eur: number;
  taxable_eur: number;
  allowance_eur: number;
  allowance_left_eur: number;
  tax_eur: number;
  funds: { name: string | null; taxable_eur: number }[];
  not_estimated: string[];
}

// order: the Freistellungsauftrag at the bank in EUR, "" when none is set up.
interface Choices { couple: boolean; church: "0" | "8" | "9"; order: string }

const KEY = "family-tax-choices";

function saved(): Choices {
  try {
    const c = JSON.parse(localStorage.getItem(KEY) ?? "") as Choices;
    if (["0", "8", "9"].includes(c.church)) return { couple: c.couple === true, church: c.church, order: typeof c.order === "string" ? c.order : "" };
  } catch { /* nothing stored yet */ }
  return { couple: false, church: "0", order: "" };
}

/** What this year's fund income costs in tax, from the member's own holdings and choices. */
export function FamilyTax() {
  const { t } = useT();
  const [choices, setChoices] = useState(saved);
  const set = (next: Partial<Choices>) => {
    const c = { ...choices, ...next };
    setChoices(c);
    localStorage.setItem(KEY, JSON.stringify(c));
  };
  const q = useQuery({
    queryKey: ["family-tax", choices.couple, choices.church],
    queryFn: () => api<Estimate>(`/api/me/tax-estimate?couple=${choices.couple}&church=${choices.church}`),
  });
  const data = q.data;
  const order = Math.max(0, decimal(choices.order) || 0);
  const covered = data ? Math.min(order, data.allowance_eur) : 0;
  const rows: [TextKey, number][] = data ? [
    ["txDividends", data.dividends_taxable_eur],
    ["txVorab", data.vorabpauschale_taxable_eur],
    ["txTaxable", data.taxable_eur],
    ["txAllowance", data.allowance_eur],
    ["txAllowanceLeft", data.allowance_left_eur],
  ] : [];
  const select = "h-11 rounded-md border border-border bg-surface px-3 text-base";

  return (
    <div className="space-y-6">
      <PageHeader title={t("secTax")} subtitle={t("secTaxHelp")} icon={<Landmark className="h-6 w-6" />} />
      <Card>
        <CardContent className="flex flex-wrap gap-4 pt-6">
          <label className="flex flex-col gap-1 text-sm text-text-secondary">
            {t("txFiling")}
            <select className={select} value={choices.couple ? "couple" : "single"} onChange={(e) => set({ couple: e.target.value === "couple" })}>
              <option value="single">{t("txSingle")}</option>
              <option value="couple">{t("txCouple")}</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm text-text-secondary">
            {t("txChurch")}
            <select className={select} value={choices.church} onChange={(e) => set({ church: e.target.value as Choices["church"] })}>
              <option value="0">{t("txChurchNone")}</option>
              <option value="8">{t("txChurch8")}</option>
              <option value="9">{t("txChurch9")}</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm text-text-secondary">
            {t("txOrder")}
            <input className={`${select} w-48`} inputMode="decimal" placeholder={t("txOrderNone")} value={choices.order} onChange={(e) => set({ order: e.target.value })} />
          </label>
        </CardContent>
      </Card>
      {q.isError ? <p role="alert" className="text-danger">{t("txFailed")}</p> : null}
      {data ? (
        <Card>
          <CardHeader>
            <CardTitle as="h2">{t("txOrderTitle")}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {order === 0 ? (
              <p className="text-warn">{t("txOrderMissing")}</p>
            ) : (
              <>
                <p>{t("txOrderUsed")} <span className="font-mono tabular-nums">{formatCurrency(Math.min(data.taxable_eur, covered))} / {formatCurrency(covered)}</span></p>
                <progress className="h-3 w-full" max={covered} value={Math.min(data.taxable_eur, covered)} aria-label={t("txOrderTitle")} />
                {order > data.allowance_eur ? <p className="text-warn">{t("txOrderTooHigh")}</p> : null}
                {data.taxable_eur > covered && covered < data.allowance_eur ? <p className="text-warn">{t("txOrderTooLow")}</p> : null}
              </>
            )}
          </CardContent>
        </Card>
      ) : null}
      {data ? (
        <Card>
          <CardHeader>
            <CardTitle as="h2">{t("txResult")} {data.tax_year}</CardTitle>
            <p className="text-3xl font-semibold tabular-nums">{formatCurrency(data.tax_eur)}</p>
          </CardHeader>
          <CardContent className="space-y-3">
            <dl className="divide-y divide-border">
              {rows.map(([label, value]) => (
                <div key={label} className="flex justify-between gap-4 py-2">
                  <dt>{t(label)}</dt>
                  <dd className="shrink-0 font-mono tabular-nums">{formatCurrency(value)}</dd>
                </div>
              ))}
            </dl>
            <p className="text-sm text-text-secondary">{t("txExplain")}</p>
            {data.not_estimated.length > 0 ? <p className="text-sm text-warn">{t("txMissing")} {data.not_estimated.join(", ")}</p> : null}
            <p className="text-sm text-text-muted">{t("txDisclaimer")}</p>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
