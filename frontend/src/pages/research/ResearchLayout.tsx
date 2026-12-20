import { useTx } from "../../lib/pageText";
import { Outlet, useMatch } from "react-router-dom";
import { PageHeader } from "../../components/composed/PageHeader";

/** Saved research reports. The watchlist itself lives in Discover. */
export function ResearchLayout() {
  const tx = useTx();
  // A stock's page has its own title and breadcrumb: no "Research" title above it.
  const onStock = useMatch("/research/stocks/:ticker") != null;
  if (onStock) return <Outlet />;
  return (
    <div className="space-y-6">
      <PageHeader title={tx("Research library")} subtitle={tx("Saved reports. Your watchlist is in Discover.")} />
      <Outlet />
    </div>
  );
}
