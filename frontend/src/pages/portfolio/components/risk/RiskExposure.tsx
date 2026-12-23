import { assetClassLabel } from "../../../../lib/assetClass";
import { Card, CardContent, CardHeader, CardTitle } from "../../../../components/ui/card";
import { Badge } from "../../../../components/ui/badge";
import { BarChart } from "../../../../components/charts/BarChart";
import { DonutChart } from "../../../../components/charts/DonutChart";
import { Skeleton } from "../../../../components/ui/skeleton";
import type { RiskAssessment } from "../../../../lib/api";
import { formatNumber } from "../../../../lib/format";

const pct = (v: number, digits = 1) => `${formatNumber((v * 100), { digits: digits })} %`;

// The two bars measure different things: the holding list (a single index ETF is one
// holding) and what is inside it. The words say which, so "Extreme" above "Well
// diversified" reads as the one-fund list over a broad look-through, not a contradiction.
function concentrationLabel(hhi: number, byHolding: boolean): { label: string; variant: "success" | "info" | "warning" | "danger" } {
  if (hhi < 0.15) return { label: byHolding ? "Spread over many holdings" : "Well diversified", variant: "success" };
  if (hhi < 0.25) return { label: "Moderate", variant: "info" };
  if (hhi < 0.5) return { label: byHolding ? "Few large holdings" : "Concentrated", variant: "warning" };
  return { label: byHolding ? "One holding dominates" : "Extreme", variant: "danger" };
}

function ConcentrationBar({ hhi, label, byHolding = false }: { hhi: number; label: string; byHolding?: boolean }) {
  const meta = concentrationLabel(hhi, byHolding);
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-xs">
        <span className="text-text-secondary">{label}</span>
        <Badge variant={meta.variant}>{meta.label}</Badge>
      </div>
      <div className="h-2.5 overflow-hidden rounded-full bg-surface-2" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={1} aria-valuenow={Number(formatNumber(hhi, { digits: 3 }))}>
        <div className="h-full rounded-full bg-accent" style={{ width: `${Math.min(hhi * 100, 100)}%` }} />
      </div>
      <div className="flex justify-between font-mono text-[11px] text-text-muted">
        <span>0 diversified</span>
        <span className="tabular-nums">{formatNumber(hhi, { digits: 3 })}</span>
        <span>1 single asset</span>
      </div>
    </div>
  );
}

/** Holding-level HHI, and the look-through HHI once index ETFs are opened up. */
export function ConcentrationCard({ risk }: { risk: RiskAssessment }) {
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-sm font-medium text-text-secondary">Concentration</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <ConcentrationBar hhi={risk.concentration_index} label="By holding (HHI)" byHolding />
        {risk.lookthrough_count > 0 ? (
          <>
            <ConcentrationBar hhi={risk.lookthrough_hhi} label="Look-through (ETFs opened up)" />
            <p className="text-xs text-text-secondary">
              About {risk.lookthrough_count} underlying positions once your ETFs are looked through. This is why an ETF-heavy
              portfolio is far less concentrated than its holding list suggests.
            </p>
          </>
        ) : (
          <p className="text-xs text-text-muted">No ETF look-through data for these holdings yet.</p>
        )}
      </CardContent>
    </Card>
  );
}

/** Currency the value really moves with: index ETFs are looked through to the currencies their index trades in. */
export function CurrencyCard({ risk }: { risk: RiskAssessment }) {
  // About 25 currencies sit at 0.0 %: show those under half a percent as one "Other" row.
  const all = Object.entries(risk.currency_exposure);
  const shown = all.filter(([, value]) => value >= 0.005);
  const otherShare = all.filter(([, value]) => value < 0.005).reduce((sum, [, value]) => sum + value, 0);
  const slices = [...shown, ...(otherShare > 0 ? ([["Other", otherShare]] as [string, number][]) : [])]
    .map(([name, value]) => ({ name, value: Math.round(value * 1000) / 10 }))
    .sort((a, b) => (a.name === "Other" ? 1 : b.name === "Other" ? -1 : b.value - a.value));
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-sm font-medium text-text-secondary">Currency exposure</CardTitle>
      </CardHeader>
      <CardContent className="space-y-2">
        {slices.length > 0 ? (
          <>
            <BarChart
              categories={slices.map((s) => s.name)}
              series={[{ name: "Share of portfolio (%)", data: slices.map((s) => s.value) }]}
              horizontal
              height={Math.max(140, slices.length * 34 + 40)}
              ariaLabel="Currency exposure"
            />
            <ul className="grid grid-cols-2 gap-x-6 gap-y-1 text-xs" aria-label="Currency exposure values">
              {slices.map((s) => (
                <li key={s.name} className="flex justify-between">
                  <span className="text-text-secondary">{s.name}</span>
                  <span className="font-mono tabular-nums text-text-primary">{pct(s.value / 100)}</span>
                </li>
              ))}
            </ul>
            <p className="text-[11px] text-text-muted">
              Counts the currencies inside index ETFs: a euro-quoted MSCI World ETF is still mostly a dollar exposure.
            </p>
          </>
        ) : (
          <p className="py-6 text-center text-sm text-text-muted">No currency data yet.</p>
        )}
      </CardContent>
    </Card>
  );
}

/** Asset class (shares, bonds, money market, …) shares; not sectors. */
export function AssetTypeCard({ risk }: { risk: RiskAssessment }) {
  const slices = Object.entries(risk.asset_type_exposure)
    .map(([name, value]) => ({ name: assetClassLabel(name), value: Math.round(value * 100) }))
    .sort((a, b) => b.value - a.value);
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-sm font-medium text-text-secondary">Asset classes</CardTitle>
      </CardHeader>
      <CardContent>
        {slices.length > 0 ? (
          <div className="flex flex-col items-center">
            <DonutChart className="w-full" showLegend={false} slices={slices} height={220} innerRadius={55} ariaLabel="Asset class shares" />
            <ul className="mt-2 grid w-full grid-cols-2 gap-x-6 gap-y-1 text-xs" aria-label="Asset class shares">
              {slices.map((s) => (
                <li key={s.name} className="flex justify-between gap-3">
                  <span className="truncate text-text-secondary">{s.name}</span>
                  <span className="font-mono tabular-nums text-text-muted">{s.value} %</span>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <p className="py-6 text-center text-sm text-text-muted">No holdings to split by class yet.</p>
        )}
      </CardContent>
    </Card>
  );
}

const eur = (v: number) =>
  new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR", maximumFractionDigits: 0 }).format(v);
