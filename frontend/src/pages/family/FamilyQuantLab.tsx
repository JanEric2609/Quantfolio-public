import { FlaskConical } from "lucide-react";
import { Outlet } from "react-router-dom";
import { PageHeader } from "../../components/composed/PageHeader";
import { TabNav } from "../../components/composed/TabNav";
import { useTx } from "../../lib/pageText";
import { PRIMARY_VIEWS } from "../quantlab/components/QuantLabHeader";

/** The owner's Quant Lab tools on a family member's own book; the views themselves are shared. */
export function FamilyQuantLab() {
  const tx = useTx();
  return (
    <div className="space-y-6">
      <PageHeader title="Quant Lab" subtitle={tx("Risk, allocation, Monte Carlo and backtests on your book.")} icon={<FlaskConical className="h-6 w-6" />} />
      <TabNav tabs={PRIMARY_VIEWS.map((v) => ({ to: `/family/quantlab/${v.id}`, label: v.label }))} ariaLabel={tx("Quant Lab views")} className="mx-0 px-0 lg:mx-0 lg:px-0" />
      <div className="min-w-0">
        <Outlet />
      </div>
    </div>
  );
}
