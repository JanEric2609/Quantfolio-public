import { Outlet, useMatch } from "react-router-dom";
import { Star, Library } from "lucide-react";
import { PageHeader } from "../../components/composed/PageHeader";
import { TabNav } from "../../components/composed/TabNav";

// The watchlist and the research written about it. News is its own page.
const WATCHLIST_TABS = [
  { to: "/research/watchlist", label: "Watchlist", icon: Star },
  { to: "/research/library", label: "Library", icon: Library },
];

export function ResearchLayout() {
  // A stock's page has its own title and breadcrumb: no "Research" title and tab row above it.
  const onStock = useMatch("/research/stocks/:ticker") != null;
  if (onStock) return <Outlet />;
  return (
    <div className="space-y-6">
      <PageHeader title="Watchlist" subtitle="Stocks you follow, with price alerts." />
      <TabNav tabs={WATCHLIST_TABS} ariaLabel="Research sections" />
      <Outlet />
    </div>
  );
}
