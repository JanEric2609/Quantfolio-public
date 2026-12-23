import { TabNav } from "../../../components/composed/TabNav";
import { CorrelationFactorsView } from "./CorrelationFactorsView";
import { AttributionView } from "./AttributionView";
import { FactorDashboardView } from "./FactorDashboardView";
import { useSearchParams } from "react-router-dom";
import { useTx } from "../../../lib/pageText";

const TABS = [
  { label: "Correlation", param: "correlation" },
  { label: "Attribution", param: "attribution" },
  { label: "Factors", param: "factors" },
];

/** How the holdings move together, what drove the return, and which styles the book leans on: one page, three tabs. */
export function AnalysisView() {
  const tx = useTx();
  const [params] = useSearchParams();
  const tab = params.get("tab") ?? "correlation";
  return (
    <div className="space-y-4">
      <TabNav tabs={TABS} ariaLabel={tx("Analysis sections")} defaultParam="correlation" />
      {tab === "attribution" ? <AttributionView /> : tab === "factors" ? <FactorDashboardView /> : <CorrelationFactorsView />}
    </div>
  );
}
