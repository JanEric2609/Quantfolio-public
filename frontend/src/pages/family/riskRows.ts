import type { TextKey } from "../../lib/i18n";
export interface Row { name: string; weight: number }

/** The largest `keep` entries; everything smaller is added to "Other". */
export function shortRows(rows: Row[], keep: number): Row[] {
  const rest = (r: Row) => r.name === "Other" || r.name === "Not classified";
  const named = rows.filter((r) => !rest(r)).sort((a, b) => b.weight - a.weight);
  if (named.length <= keep) return rows;
  const other = named.slice(keep).reduce((s, r) => s + r.weight, rows.find((r) => r.name === "Other")?.weight ?? 0);
  return [...named.slice(0, keep), { name: "Other", weight: other }, ...rows.filter((r) => r.name === "Not classified")];
}

/** The server's scenario labels are English, so known ids are named from the family dictionary. */
export const SCENARIOS: Record<string, TextKey> = {
  gfc_2008: "riskEp_gfc_2008",
  covid_2020: "riskEp_covid_2020",
  rates_2022: "riskEp_rates_2022",
  tariffs_2025: "riskEp_tariffs_2025",
  mild: "riskEp_mild",
};
