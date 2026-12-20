import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";

export type WealthPosition = { id: string; name: string | null; symbol: string | null; quantity: number; current_value: number; asset_type: string | null };
export type Wealth = { total_value: number; positions: WealthPosition[] };
export type FamilyHolding = { id: string; name: string; ticker: string | null; asset_type: string; quantity: number | string; avg_buy_price: number | string | null };
export type Payout = { ticker: string; name: string | null; ex_date: string; status: string; amount_eur: number | null };
export type Dividends = { upcoming: Payout[]; next: Payout | null; received_12m_eur?: number | null; received_last_12m_eur?: number | null };
export type WatchItem = { id: string; name: string; ticker: string | null };

export const useWealth = () => useQuery({ queryKey: ["family-wealth"], queryFn: () => api<Wealth>("/api/portfolio/wealth") });
export const useFamilyHoldings = () =>
  useQuery({ queryKey: ["family-holdings"], queryFn: () => api<FamilyHolding[]>("/api/portfolio/holdings") });
export const useDividends = () => useQuery({ queryKey: ["family-dividends"], queryFn: () => api<Dividends>("/api/portfolio/dividends") });
export const useWatchlist = () => useQuery({ queryKey: ["family-watchlist"], queryFn: () => api<WatchItem[]>("/api/portfolio/watchlist") });

/** Cost basis of the manual holdings: quantity times the price paid. */
export function investedAmount(holdings: FamilyHolding[]): number {
  return holdings.reduce((sum, h) => sum + Number(h.quantity) * Number(h.avg_buy_price ?? 0), 0);
}

export function shareByType(positions: WealthPosition[]): { type: string; value: number; share: number }[] {
  const total = positions.reduce((s, p) => s + p.current_value, 0);
  const byType = new Map<string, number>();
  for (const p of positions) byType.set(p.asset_type ?? "other", (byType.get(p.asset_type ?? "other") ?? 0) + p.current_value);
  return [...byType.entries()]
    .map(([type, value]) => ({ type, value, share: total > 0 ? value / total : 0 }))
    .sort((a, b) => b.value - a.value);
}

export type Bucket = "equities" | "bonds" | "cash";
const BUCKET_OF: Record<string, Bucket> = { stock: "equities", etf: "equities", fund: "equities", bond: "bonds", bond_etf: "bonds", cash: "cash" };

/** Current share (0..100) of each bucket; positions of other types are left out of the total. */
export function currentMix(positions: WealthPosition[]): Record<Bucket, number> {
  const sums: Record<Bucket, number> = { equities: 0, bonds: 0, cash: 0 };
  for (const p of positions) {
    const b = BUCKET_OF[p.asset_type ?? ""];
    if (b) sums[b] += p.current_value;
  }
  const total = sums.equities + sums.bonds + sums.cash;
  return total > 0
    ? { equities: (sums.equities / total) * 100, bonds: (sums.bonds / total) * 100, cash: (sums.cash / total) * 100 }
    : sums;
}
