/** What the yearly fund costs (TER) of today's holdings add up to, in euros. */

/** Assumed yearly growth of the funds before costs, only to say what the fees add up to. */
export const ASSUMED_GROWTH = 0.05;
const FUND_TYPES = new Set(["etf", "fund", "bond_etf", "bond"]);

export interface FeePosition {
  current_value: number;
  asset_type?: string | null;
  /** Yearly fund cost in percent; null or missing when unknown. */
  ter_pct?: number | null;
}

/** The difference between growing without and with the fee, over `years`. */
export function feesOver(value: number, terPct: number, years: number, growth = ASSUMED_GROWTH): number {
  return value * ((1 + growth) ** years - (1 + growth - terPct / 100) ** years);
}

export function fundFees(positions: FeePosition[]): { perYear: number; in10: number; in20: number; unknown: number } | null {
  const known = positions.filter((p) => p.ter_pct != null && p.current_value > 0);
  const unknown = positions.filter((p) => p.ter_pct == null && p.current_value > 0 && FUND_TYPES.has(p.asset_type ?? "")).length;
  if (known.length === 0) return null;
  const sum = (f: (value: number, ter: number) => number) => known.reduce((s, p) => s + f(p.current_value, p.ter_pct as number), 0);
  return {
    perYear: sum((v, t) => (v * t) / 100),
    in10: sum((v, t) => feesOver(v, t, 10)),
    in20: sum((v, t) => feesOver(v, t, 20)),
    unknown,
  };
}
