import { useQuery } from "@tanstack/react-query";
import { api } from "../../../lib/api";

export interface RegimeHistoryEntry {
  ts: string;
  label: string;
  score: number;
  source: string;
}

/** One stretch of days in the same state. */
export interface RegimeRun {
  label: string;
  from: string;
  to: string;
  days: number;
}

/** Collapse daily snapshots into runs of the same label, oldest first. */
export function regimeRuns(entries: RegimeHistoryEntry[]): RegimeRun[] {
  const runs: RegimeRun[] = [];
  for (const e of entries) {
    const last = runs[runs.length - 1];
    if (last && last.label === e.label) last.to = e.ts;
    else runs.push({ label: e.label, from: e.ts, to: e.ts, days: 0 });
  }
  for (const r of runs) r.days = Math.round((Date.parse(r.to) - Date.parse(r.from)) / 86_400_000) + 1;
  return runs;
}

export const useRegimeHistory = (years = 2) =>
  useQuery({
    queryKey: ["quant", "regime", "history", years],
    // Only the jump model's own days: the table also holds HMM rows (the older era and any fallback day),
    // which the page's "Market state" above does not describe.
    queryFn: async () => {
      const start = new Date();
      start.setFullYear(start.getFullYear() - years);
      const rows = await api<RegimeHistoryEntry[]>(`/api/data/regime/history?start=${encodeURIComponent(start.toISOString())}`);
      return rows.filter((r) => r.source === "jump");
    },
    staleTime: 3600_000,
  });
