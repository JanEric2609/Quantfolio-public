import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { useMe, useT, type TextKey } from "../../lib/i18n";
import { formatCurrency, formatPercent } from "../../lib/format";
import { translateText } from "../../lib/pageText";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { shortRows } from "./riskRows";
import { FamilyDownturn, FamilyFallQuestion } from "./FamilyDownturn";

import type { Row } from "./riskRows";
interface View { rows: Row[]; covered: number }
interface Xray { available: boolean; currency_view: View | null; country_view: View | null; sector_view: View | null }
interface Stress {
  available?: boolean;
  scenarios?: { id: string; label: string; shock: number; loss_eur: number }[];
  fx?: { id: string; label: string; change_eur: number }[];
}

function Bars({ title, view, unknown, keep }: { title: string; view: View | null; unknown: string; keep: number }) {
  const { t, lang } = useT();
  if (!view || view.rows.length === 0) return null;
  return (
    <Card>
      <CardHeader><CardTitle as="h2">{title}</CardTitle></CardHeader>
      <CardContent>
        <ul className="space-y-3">
          {shortRows(view.rows, keep).map((r) => {
            const name = r.name === "Not classified" ? unknown : r.name === "Other" ? t("riskOther") : translateText(lang, r.name);
            return (
              <li key={r.name} className="space-y-1">
                <div className="flex items-baseline justify-between gap-2 text-base">
                  <span className="min-w-0 truncate">{name}</span>
                  <span className="shrink-0 tabular-nums">{formatPercent(r.weight, { digits: 0 })}</span>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-surface-2" aria-hidden="true">
                  <div className="h-full rounded-full bg-accent" style={{ width: `${Math.min(100, r.weight * 100)}%` }} />
                </div>
              </li>
            );
          })}
        </ul>
      </CardContent>
    </Card>
  );
}

/** The server's scenario labels are English, so known ids are named from the family dictionary. */
const SCENARIOS: Record<string, TextKey> = {
  gfc_2008: "riskEp_gfc_2008",
  covid_2020: "riskEp_covid_2020",
  rates_2022: "riskEp_rates_2022",
  tariffs_2025: "riskEp_tariffs_2025",
  mild: "riskEp_mild",
};

/** Family "Risk" section: where the money sits and what a bad market would do, in plain words. */
export function FamilyRisk() {
  const { t } = useT();
  const { data: me } = useMe();
  const xray = useQuery({ queryKey: ["family-xray"], queryFn: () => api<Xray>("/api/portfolio/xray"), staleTime: 3600_000 });
  const stress = useQuery({ queryKey: ["family-stress"], queryFn: () => api<Stress>("/api/portfolio/stress"), staleTime: 3600_000 });
  const level = me?.preferences.knowledge_level ?? "beginner";
  const keep = level === "expert" ? Infinity : 5;

  return (
    <>
      <h1 className="text-2xl font-semibold">{t("secRisk")}</h1>
      <p className="text-text-secondary">{level === "expert" ? t("riskIntroExpert") : t("riskIntroBeginner")}</p>
      {xray.isError || stress.isError ? <p role="alert">{t("failed")}</p> : null}
      {xray.isLoading ? <p>{t("loading")}</p> : null}
      {xray.data && !xray.data.available ? <p className="text-text-secondary">{t("riskNeedsData")}</p> : null}
      {stress.data?.scenarios && stress.data.scenarios.length > 0 ? (
        <Card>
          <CardHeader><CardTitle as="h2">{t("riskBad")}</CardTitle></CardHeader>
          <CardContent>
            <ul className="space-y-3">
              {[...stress.data.scenarios].sort((a, b) => a.shock - b.shock).map((s) => (
                <li key={s.id} className="flex items-baseline justify-between gap-3 text-base">
                  <span>{SCENARIOS[s.id] ? t(SCENARIOS[s.id]) : s.label}: {t("riskMarket")} {formatPercent(s.shock, { digits: 0 })}</span>
                  <span className="shrink-0 tabular-nums">{t("riskLoss")} {formatCurrency(-Math.abs(s.loss_eur))}</span>
                </li>
              ))}
              {stress.data.fx?.[0] ? (
                <li className="flex items-baseline justify-between gap-3 text-base">
                  <span>{t("riskDollar")}</span>
                  <span className="shrink-0 tabular-nums">{t("riskLoss")} {formatCurrency(stress.data.fx.find((f) => f.id === "eur_up")?.change_eur ?? 0, { signed: true })}</span>
                </li>
              ) : null}
            </ul>
          </CardContent>
        </Card>
      ) : null}
      <FamilyFallQuestion />
      {xray.data?.available ? (
        <div className="space-y-4">
          <h2 className="text-lg font-semibold">{t("riskWhere")}</h2>
          <Bars title={t("riskCurrency")} view={xray.data.currency_view} unknown={t("riskUnknown")} keep={keep} />
          <Bars title={t("riskCountry")} view={xray.data.country_view} unknown={t("riskUnknown")} keep={keep} />
          <Bars title={t("riskSector")} view={xray.data.sector_view} unknown={t("riskUnknown")} keep={keep} />
        </div>
      ) : null}
      <FamilyDownturn />
    </>
  );
}
