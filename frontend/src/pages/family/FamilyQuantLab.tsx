import { FlaskConical } from "lucide-react";
import { Outlet } from "react-router-dom";
import { PageHeader } from "../../components/composed/PageHeader";
import { TabNav } from "../../components/composed/TabNav";
import { useTx } from "../../lib/pageText";
import { PRIMARY_VIEWS } from "../quantlab/components/QuantLabHeader";

// The owner's "More views" without the research library and the model's answers,
// which are the owner's own notes and hours of the local model.
const MORE = [
  { id: "overview", label: "Overview" },
  { id: "holdings", label: "Holdings" },
  { id: "analysis", label: "Analysis" },
  { id: "runs", label: "Runs and experiments" },
  { id: "intelligence", label: "Market intelligence" },
];

/** The owner's Quant Lab tools on a family member's own book; the views themselves are shared. */
export function FamilyQuantLab() {
  const tx = useTx();
  return (
    <div className="space-y-6">
      <PageHeader title="Quant Lab" subtitle={tx("Risk, allocation, Monte Carlo and backtests on your book.")} icon={<FlaskConical className="h-6 w-6" />} />
      <div className="space-y-1">
        <TabNav tabs={PRIMARY_VIEWS.map((v) => ({ to: `/family/quantlab/${v.id}`, label: v.label }))} ariaLabel={tx("Quant Lab views")} className="mx-0 px-0 lg:mx-0 lg:px-0" />
        <TabNav tabs={MORE.map((v) => ({ to: `/family/quantlab/${v.id}`, label: v.label }))} ariaLabel={tx("More views")} className="mx-0 px-0 lg:mx-0 lg:px-0" />
      </div>
      {/* The owner's views have small mouse-sized switches; an iPad needs a finger's height. */}
      <div className="min-w-0 [@media(pointer:coarse)]:[&_button:not([aria-label])]:min-h-11">
        <Outlet />
      </div>
    </div>
  );
}
