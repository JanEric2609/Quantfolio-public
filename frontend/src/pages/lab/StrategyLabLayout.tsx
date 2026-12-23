import { Link, Outlet, useLocation } from "react-router-dom";
import { FlaskConical } from "lucide-react";
import { Badge } from "../../components/ui/badge";
import { TabNav } from "../../components/composed/TabNav";
import { STRATEGY_LAB_TABS, activeStrategyLabTab } from "./strategyLabTabs";
import { useTx } from "../../lib/pageText";

const TABS = STRATEGY_LAB_TABS.map(({ to, label }) => ({ to, label }));

/**
 * Wraps Evidence, the LLM advisor, Mandates, and the capital ladder
 * in one "Strategy lab" with a shared tab row and a line on what each means for
 * real money. A pathless layout route: every tab keeps its own URL.
 */
export function StrategyLabLayout() {
  const tx = useTx();
  const location = useLocation();
  const active = activeStrategyLabTab(location.pathname);

  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-2 text-sm text-text-secondary">
          <FlaskConical className="h-4 w-4 text-accent" />
          <span className="font-medium text-text-primary">{tx("Strategy lab")}</span>
          <span>
            {tx("Research. What to do with real money is on")}{" "}
            <Link to="/plan" className="text-accent underline-offset-2 hover:underline">{tx("This month")}</Link>.
          </span>
        </div>
        <TabNav tabs={TABS} ariaLabel={tx("Strategy lab sections")} />
        {active && (
          <div className="flex flex-wrap items-center gap-2 text-xs text-text-secondary">
            <Badge variant={active.moves_money ? "default" : "outline"} className="gap-1">
              {active.moves_money ? tx("Can change your plan") : tx("Paper only")}
            </Badge>
            <span>{tx(active.consequence)}</span>
          </div>
        )}
      </div>
      <Outlet />
    </div>
  );
}
