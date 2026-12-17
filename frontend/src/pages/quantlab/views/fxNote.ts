import { formatDate } from "../../../lib/format";

/** "; USD at 0.8512 EUR (rate of 16 Dec)": says which rate the EUR figures of US assets use and how old it is. */
export function fxNote(fx: { eur_per_usd: number; as_of: string; age_days: number } | null | undefined): string {
  if (!fx) return "";
  const when = fx.age_days === 0 ? "today" : `rate of ${formatDate(fx.as_of)}`;
  return `; USD at ${fx.eur_per_usd.toFixed(4)} EUR (${when})`;
}
