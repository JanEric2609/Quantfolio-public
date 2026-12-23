import { Outlet } from "react-router-dom";
import { PageHeader } from "../../components/composed/PageHeader";
import { TabNav } from "../../components/composed/TabNav";
import { BrainCircuit } from "lucide-react";
import { useTx } from "../../lib/pageText";

const TABS = [
  { to: "/advisor/loop", label: "Advisor Loop" },
  { to: "/advisor/evolution", label: "Evolution" },
  { to: "/advisor/divergence", label: "What would change" },
  { to: "/advisor/diagnostics", label: "Diagnostics" },
];

export function PaperPortfoliosHub() {
  const tx = useTx();
  return (
    <div className="space-y-6">
      <PageHeader
        title={tx("Advisor")}
        icon={<BrainCircuit className="h-8 w-8 text-accent" />}
        subtitle={tx("The advisor loop: daily paper trades → champion/challenger evolution → capital ladder. Paper only: it never trades your real book; the ladder only sets how much This month puts into stock picks.")}
      />
      <TabNav tabs={TABS} ariaLabel={tx("Advisor sections")} />
      <Outlet />
    </div>
  );
}
