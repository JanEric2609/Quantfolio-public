import { Link, Outlet } from "react-router-dom";
import { Briefcase, Wallet, Activity, TrendingUp, Target, Gauge, FileBarChart } from "lucide-react";
import { PageHeader } from "../../components/composed/PageHeader";
import { TabNav } from "../../components/composed/TabNav";
import { Button } from "../../components/ui/button";
import { breadcrumbFor } from "../../lib/routeManifest";
import { SummaryStrip } from "./components/SummaryStrip";
import { useTx } from "../../lib/pageText";

// The paper portfolio lives under Paper books (/paper/portfolio) and Trades hangs
// off Activity; the old URLs keep working, they just take no slot in this row.
const tabs = [
  { to: "/portfolio/holdings", label: "Holdings", icon: Briefcase },
  { to: "/portfolio/performance", label: "Performance", icon: TrendingUp },
  { to: "/portfolio/risk", label: "Risk", icon: Gauge },
  { to: "/portfolio/drift", label: "Targets & drift", icon: Target },
  { to: "/portfolio/accounts", label: "Accounts", icon: Wallet },
  {
    to: "/portfolio/activity",
    label: "Activity",
    icon: Activity,
    match: (pathname: string) => pathname.startsWith("/portfolio/activity") || pathname === "/portfolio/trades",
  },
];

export function PortfolioLayout() {
  const tx = useTx();
  return (
    <div className="space-y-5">
      <PageHeader
        title={tx("Portfolio")}
        breadcrumb={breadcrumbFor("/portfolio")}
        actions={
          <Button asChild variant="outline" size="sm">
            <Link to="/portfolio/analysis"><FileBarChart className="mr-2 h-4 w-4" aria-hidden="true" /> {tx("Analysis report")}</Link>
          </Button>
        }
      />
      <SummaryStrip />
      <TabNav tabs={tabs.map((t) => ({ ...t, label: tx(t.label) }))} ariaLabel={tx("Portfolio sections")} />
      <Outlet />
    </div>
  );
}
