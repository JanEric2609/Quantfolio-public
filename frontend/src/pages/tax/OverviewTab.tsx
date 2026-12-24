import { useTx } from "../../lib/pageText";
import { useOutletContext } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, type TaxOverview } from "../../lib/api";
import { formatCurrency, formatPercent } from "../../lib/format";
import { TaxKpiStrip } from "./components/TaxKpiStrip";
import { TaxLinesWaterfall } from "./components/TaxLinesWaterfall";
import { YearTrendChart } from "./components/YearTrendChart";
import { AllowancePlanCard } from "./components/AllowancePlanCard";
import { GainHarvestCard } from "./components/GainHarvestCard";
import { MetricGroup } from "../../components/composed/MetricGroup";
import { KpiTile } from "../../components/composed/KpiTile";

// The mapping's keys are field names; `form` and `year_hint` are the caption, not amounts.
const KAP_LINES: Record<string, string> = {
  line_7_kapitalertraege: "Line 7: investment income",
  line_8_gewinne_aktien: "Line 8: gains on shares",
  line_19_vorabpauschale: "Line 19: Vorabpauschale",
  line_37_kest_paid: "Line 37: capital gains tax withheld",
  line_41_anrechenbare_auslaendische_steuer: "Line 41: creditable foreign tax",
};

export function OverviewTab() {
  const tx = useTx();
  const { year } = useOutletContext<{ year: number }>();

  const overview = useQuery({
    queryKey: ["tax", "overview", year],
    queryFn: () => api<TaxOverview>(`/api/tax/overview?year=${year}`),
  });

  if (overview.isLoading) {
    return <div className="text-sm text-text-secondary">{tx("Computing overview…")}</div>;
  }

  if (!overview.data) {
    return <div className="text-sm text-danger">{tx("Failed to load overview.")}</div>;
  }

  const o = overview.data;
  const provenance = o.provenance.events_by_source ?? {};

  return (
    <div className="space-y-6">
      <TaxKpiStrip overview={o} />

      <AllowancePlanCard year={year} />

      <GainHarvestCard year={year} />

      {o.vorabpauschale_estimate?.estimated_from_holdings && (
        <div className="rounded-lg border border-warn/30 bg-warn/10 p-3 text-xs text-warn">
          {tx("Vorabpauschale is auto-estimated from your current fund/ETF holdings")}
          {" "}({o.vorabpauschale_estimate.items.length}{" "}
          {tx(o.vorabpauschale_estimate.items.length === 1 ? "fund" : "funds")}, {tx("Basiszins")}{" "}
          {o.vorabpauschale_estimate.items[0]?.basiszins != null
            ? formatPercent(o.vorabpauschale_estimate.items[0].basiszins, { digits: 2 })
            : "—"}
          ) {tx("because no Vorabpauschale events were recorded for")} {o.tax_year}. {tx("Estimate only — your broker's Steuerbescheinigung is authoritative.")}
        </div>
      )}

      {(o.vorabpauschale_estimate?.not_estimated?.length ?? 0) > 0 && (
        <div className="rounded-lg border border-warn/30 bg-warn/10 p-3 text-xs text-warn">
          {tx("Not included in the Vorabpauschale estimate, so it is too low:")}{" "}
          {o.vorabpauschale_estimate!.not_estimated!
            .map((f) => `${f.name || f.ticker || f.isin} (${f.reason})`)
            .join("; ")}
          .
        </div>
      )}

      <TaxLinesWaterfall overview={o} />

      <YearTrendChart year={year} />

      <div className="space-y-2">
        <MetricGroup title={tx("Anlage KAP mapping (estimate)")}>
          {Object.entries(o.anlage_kap_mapping)
            .filter(([k]) => k !== "form" && k !== "year_hint")
            .map(([k, v]) => (
              <KpiTile key={k} label={KAP_LINES[k] ? tx(KAP_LINES[k]) : k} value={typeof v === "number" ? formatCurrency(v, "EUR") : String(v)} />
            ))}
        </MetricGroup>
        {o.anlage_kap_mapping.year_hint ? <p className="text-xs text-text-muted">{String(o.anlage_kap_mapping.year_hint)}</p> : null}
      </div>

      <div className="rounded-lg border border-border bg-surface p-4">
        <div className="mb-2 text-sm font-medium text-text-primary">{tx("Provenance")}</div>
        <div className="text-xs text-text-secondary">
          {o.provenance.events_total} {tx("events")} ·
          {Object.entries(provenance).length > 0
            ? Object.entries(provenance).map(([src, count]) => ` ${src}=${count}`).join(" ·")
            : ` ${tx("no events yet")}`}
        </div>
      </div>
    </div>
  );
}
