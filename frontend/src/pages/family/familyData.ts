import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { useMe } from "../../lib/i18n";

export type WealthPosition = { id: string; isin?: string | null; name: string | null; symbol: string | null; quantity: number; current_value: number; asset_type: string | null; asset_class?: string | null; ter_pct?: number | null; broker?: string };
export type Wealth = { total_value: number; cash_value?: number; security_value?: number; positions: WealthPosition[];
  /** Typed in and reported by the bank as well: shown so it can be removed, part of no total. */
  uncounted_positions?: WealthPosition[] };
export type FamilyHolding = { id: string; isin?: string | null; name: string; ticker: string | null; asset_type: string; quantity: number | string; avg_buy_price: number | string | null };
export type Payout = { ticker: string; name: string | null; ex_date: string; status: string; amount_eur: number | null };
export type Dividends = { upcoming: Payout[]; next: Payout | null; next_12m_total_eur?: number | null; received_12m_eur?: number | null; received_last_12m_eur?: number | null };
export type WatchItem = { id: string; name: string; ticker: string | null };

/** How much the person knows: decides how much each page shows. */
export function useLevel() {
  const level = useMe().data?.preferences.knowledge_level ?? "beginner";
  return { level, beginner: level === "beginner", expert: level === "expert" };
}

/** Reported by a bank or broker (not typed in by hand); only those carry a broker name. */
export const isSynced = (p: WealthPosition) => !!p.broker;

export const useWealth = () => useQuery({ queryKey: ["family-wealth"], queryFn: () => api<Wealth>("/api/portfolio/wealth") });
export const useFamilyHoldings = () =>
  useQuery({ queryKey: ["family-holdings"], queryFn: () => api<FamilyHolding[]>("/api/portfolio/holdings") });
export const useDividends = () => useQuery({ queryKey: ["family-dividends"], queryFn: () => api<Dividends>("/api/portfolio/dividends") });
export const useWatchlist = () => useQuery({ queryKey: ["family-watchlist"], queryFn: () => api<WatchItem[]>("/api/portfolio/watchlist") });

/**
 * What was paid for the securities shown, or null when it is not known for all of them (a bank may not
 * report a purchase price). A partial sum would show the missing part as a gain.
 */
export function costBasis(positions: WealthPosition[], holdings: FamilyHolding[], uncounted: WealthPosition[] = []): number | null {
  const known = holdings.filter((h) => h.avg_buy_price != null);
  if (known.length !== holdings.length) return null;
  const covered = positions.every((p) => holdings.some((h) => h.id === p.id || (!!p.isin && h.isin === p.isin)));
  if (!covered) return null;
  // A typed entry the bank reports too stands for the bank's shares: its price paid, the bank's quantity.
  const twins = new Set(uncounted.map((p) => p.id));
  return investedAmount(holdings.map((h) => (twins.has(h.id)
    ? { ...h, quantity: positions.filter((p) => p.isin === h.isin).reduce((s, p) => s + p.quantity, 0) }
    : h)));
}

/** Cost basis of the holdings: quantity times the price paid. */
export function investedAmount(holdings: FamilyHolding[]): number {
  return holdings.reduce((sum, h) => sum + Number(h.quantity) * Number(h.avg_buy_price ?? 0), 0);
}

/** Classes shown under their own name; shares and share funds keep "Stock" / "ETF (fund)". */
const OWN_ROW = new Set(["bonds", "money_market", "commodities", "crypto", "real_estate", "derivatives"]);

export function shareByType(positions: WealthPosition[]): { type: string; value: number; share: number }[] {
  const total = positions.reduce((s, p) => s + p.current_value, 0);
  const byType = new Map<string, number>();
  for (const p of positions) {
    const key = p.asset_class && OWN_ROW.has(p.asset_class) ? p.asset_class : p.asset_type ?? "other";
    byType.set(key, (byType.get(key) ?? 0) + p.current_value);
  }
  return [...byType.entries()]
    .map(([type, value]) => ({ type, value, share: total > 0 ? value / total : 0 }))
    .sort((a, b) => b.value - a.value);
}

export type Bucket = "equities" | "bonds" | "cash";
const BUCKET_OF: Record<string, Bucket> = { equities: "equities", mixed: "equities", bonds: "bonds", money_market: "cash", cash: "cash" };

/** Current share (0..100) of each bucket; positions of other types are left out of the total. */
export function currentMix(positions: WealthPosition[], accountCash = 0): Record<Bucket, number> {
  const sums: Record<Bucket, number> = { equities: 0, bonds: 0, cash: Math.max(0, accountCash) };
  for (const p of positions) {
    const b = BUCKET_OF[p.asset_class ?? ""];
    if (b) sums[b] += p.current_value;
  }
  const total = sums.equities + sums.bonds + sums.cash;
  return total > 0
    ? { equities: (sums.equities / total) * 100, bonds: (sums.bonds / total) * 100, cash: (sums.cash / total) * 100 }
    : sums;
}
