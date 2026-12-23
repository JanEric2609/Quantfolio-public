import type { TrustTypeVerdict } from "../../lib/api";
import { Card } from "../../components/ui/card";
import { ScatterChart } from "../../components/charts/ScatterChart";
import { fmtPct } from "./trustFormat";
import { formatNumber } from "../../lib/format";
import { Table } from "../../components/ui/table";
import { useTx, fill } from "../../lib/pageText";

/**
 * "When we said X %, what happened?" One point per bin of stated probability
 * against the share that hit, with the diagonal as perfect calibration. Drawn
 * only when the backend sends bins (30 or more calls with a stated
 * probability); the table below the plot is the accessible version of it.
 */
export function ReliabilityPlot({ type }: { type: TrustTypeVerdict }) {
  const tx = useTx();
  const bins = type.reliability;
  if (bins.length === 0) return null;
  const points = bins.map((b) => [Math.round(b.p_mean * 1000) / 10, Math.round(b.hit_rate * 1000) / 10] as [number, number]);
  return (
    <Card className="space-y-3 p-4" data-testid={`reliability-${type.type}`}>
      <div>
        <h3 className="text-sm font-semibold text-text-primary">{fill(tx("{label}: stated probability vs what happened"), { label: type.label })}</h3>
        {type.calibration_caption ? <p className="mt-1 text-sm text-text-secondary">{type.calibration_caption}</p> : null}
        <p className="text-xs text-text-muted">
          {type.n_stated_p}{" "}{tx("calls with a stated probability, in")}{" "}{bins.length}{" "}{tx("equal-count bins. Points on the diagonal mean the stated probability was right.")}
          {type.spiegelhalter_z != null ? fill(tx(" Spiegelhalter Z {spiegelhalter_z} (beyond ±1.96 means miscalibrated)."), { spiegelhalter_z: formatNumber(type.spiegelhalter_z, { digits: 2 }) }) : ""}
        </p>
      </div>
      <ScatterChart
        ariaLabel={fill(tx("{label} reliability diagram"), { label: type.label })}
        height={240}
        series={[{ name: "Bins", data: points }]}
        regression={{ slope: 1, intercept: 0, name: "Perfect calibration" }}
        regressionRange={[0, 100]}
        xName={tx("Stated probability (%)")}
        yName={tx("Share that hit (%)")}
      />
      <div className="overflow-x-auto"><Table className="w-full text-xs">
        <caption className="sr-only">{fill(tx("{label} reliability bins"), { label: type.label })}</caption>
        <thead>
          <tr className="border-b border-border text-left text-text-muted">
            <th className="py-1 pr-3 font-normal">{tx("Said")}</th>
            <th className="py-1 pr-3 font-normal">{tx("Happened")}</th>
            <th className="py-1 text-right font-normal">{tx("Calls")}</th>
          </tr>
        </thead>
        <tbody>
          {bins.map((b, i) => (
            <tr key={i} className="border-b border-border/50 last:border-0">
              <td className="py-1 pr-3 font-mono tabular-nums">{fmtPct(b.p_mean)}</td>
              <td className="py-1 pr-3 font-mono tabular-nums">{fmtPct(b.hit_rate)}</td>
              <td className="py-1 text-right font-mono tabular-nums">{b.n}</td>
            </tr>
          ))}
        </tbody>
      </Table></div>
    </Card>
  );
}
