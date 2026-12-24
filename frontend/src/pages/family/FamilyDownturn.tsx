import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type MarketHistoryPoint } from "../../lib/api";
import { useT } from "../../lib/i18n";
import { formatCurrency, formatPercent } from "../../lib/format";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { useWealth } from "./familyData";

/** MSCI World in euros (the same fund the owner's benchmark uses); public prices only. */
const MARKET = "EUNL.DE";
const FALLS = [0.1, 0.2, 0.35] as const;
const STORE_KEY = "family-fall-choice";

export interface Fall { peak: string; trough: string; recovered: string | null; depth: number }

/** Drawdown from the running high, one value per point (0 at a new high, negative below it). */
export function drawdowns(points: { close: number }[]): number[] {
  let high = -Infinity;
  return points.map((p) => {
    high = Math.max(high, p.close);
    return high > 0 ? p.close / high - 1 : 0;
  });
}

/** The deepest falls of at least `minDepth`, each with the day prices got back to the old high (null while still below). */
export function worstFalls(points: MarketHistoryPoint[], minDepth = 0.1, limit = 3): Fall[] {
  const dd = drawdowns(points);
  const falls: Fall[] = [];
  let start = -1;
  let low = 0;
  const close = (end: number, recovered: string | null) => {
    if (start >= 0 && low <= -minDepth) {
      let troughIdx = start;
      for (let i = start; i < end; i++) if (dd[i] === low) { troughIdx = i; break; }
      falls.push({ peak: points[start].date, trough: points[troughIdx].date, recovered, depth: low });
    }
    start = -1;
    low = 0;
  };
  for (let i = 0; i < dd.length; i++) {
    if (dd[i] < 0) {
      if (start < 0) start = i - 1 >= 0 ? i - 1 : i;
      low = Math.min(low, dd[i]);
    } else if (start >= 0) {
      close(i, points[i].date);
    }
  }
  close(dd.length, null);
  return falls.sort((a, b) => a.depth - b.depth).slice(0, limit).sort((a, b) => a.peak.localeCompare(b.peak));
}

function monthsBetween(a: string, b: string): number {
  return Math.max(1, Math.round((Date.parse(b) - Date.parse(a)) / (30.44 * 86_400_000)));
}

function Chart({ values, label }: { values: number[]; label: string }) {
  const w = 600;
  const h = 120;
  const min = Math.min(...values, -0.05);
  const step = Math.max(1, Math.floor(values.length / 300));
  const pts = values.filter((_, i) => i % step === 0);
  const path = pts.map((v, i) => `${(i / Math.max(1, pts.length - 1)) * w},${(v / min) * (h - 4)}`).join(" L");
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="h-32 w-full" role="img" aria-label={label}>
      <path d={`M0,0 L${path} L${w},0 Z`} className="fill-danger/20 stroke-danger" strokeWidth="1.5" />
    </svg>
  );
}

/** Past falls of the world market and how long they took to get back, with no call to act. */
export function FamilyDownturn() {
  const { t } = useT();
  const history = useQuery({
    queryKey: ["family-market-history"],
    queryFn: () => api<MarketHistoryPoint[]>(`/api/market/history/${MARKET}?days=3650`),
    staleTime: 3600_000,
  });
  const wealth = useWealth();
  const invested = wealth.data?.security_value ?? wealth.data?.total_value ?? 0;
  const points = Array.isArray(history.data) ? history.data : [];
  if (points.length < 250) return null;
  const falls = worstFalls(points);
  return (
    <Card>
      <CardHeader><CardTitle as="h2">{t("downTitle")}</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <p className="text-text-secondary">{t("downIntro")} {t("downSince").replace("{year}", points[0].date.slice(0, 4))}</p>
        <Chart values={drawdowns(points)} label={t("downTitle")} />
        <ul className="space-y-2 text-base">
          {falls.map((f) => (
            <li key={f.peak}>
              {t("downFall").replace("{depth}", formatPercent(Math.abs(f.depth), { digits: 0 })).replace("{year}", f.peak.slice(0, 4))}{" "}
              {invested > 0 ? `${t("downMoney").replace("{amount}", formatCurrency(invested * Math.abs(f.depth)))} ` : ""}
              {f.recovered ? t("downBack").replace("{months}", String(monthsBetween(f.trough, f.recovered))) : t("downNot")}
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

/** "Which fall could you sit through?" with the euro amount for the person's own money. */
export function FamilyFallQuestion() {
  const { t } = useT();
  const wealth = useWealth();
  const [choice, setChoice] = useState<number | null>(() => {
    const raw = typeof localStorage !== "undefined" ? Number(localStorage.getItem(STORE_KEY)) : 0;
    return FALLS.includes(raw as (typeof FALLS)[number]) ? raw : null;
  });
  // Only investments can fall with the market; money in the account does not.
  const total = wealth.data?.security_value ?? wealth.data?.total_value ?? 0;
  if (total <= 0) return null;
  const pick = (value: number) => {
    setChoice(value);
    try { localStorage.setItem(STORE_KEY, String(value)); } catch { /* private mode: keep the answer for this visit only */ }
  };
  return (
    <Card>
      <CardHeader><CardTitle as="h2">{t("fallQ")}</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <p className="text-text-secondary">{t("fallQHelp")}</p>
        <div role="radiogroup" aria-label={t("fallQ")} className="grid gap-2 sm:grid-cols-3">
          {FALLS.map((f) => (
            <button
              key={f}
              type="button"
              role="radio"
              aria-checked={choice === f}
              onClick={() => pick(f)}
              className={`min-h-[44px] rounded-lg border p-3 text-left text-base ${choice === f ? "border-accent bg-accent/10" : "border-border"}`}
            >
              <span className="block font-semibold">−{formatPercent(f, { digits: 0 })}</span>
              <span className="block text-text-secondary">{formatCurrency(-total * f)}</span>
            </button>
          ))}
        </div>
        {choice != null && choice <= 0.1 ? <p>{t("fallQSmall")}</p> : null}
        {choice != null && choice > 0.1 ? <p>{t("fallQBig").replace("{amount}", formatCurrency(total * choice))}</p> : null}
      </CardContent>
    </Card>
  );
}
