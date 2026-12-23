import { BarChart3, ChevronDown, FlaskConical, RefreshCw } from "lucide-react";
import { Link, useLocation } from "react-router-dom";
import { PageHeader } from "../../../components/composed/PageHeader";
import { TabNav } from "../../../components/composed/TabNav";
import { Button } from "../../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuTrigger,
} from "../../../components/ui/dropdown-menu";
import { cn } from "../../../lib/utils";
import { useTx } from "../../../lib/pageText";

export interface QuantLabView {
  id: string;
  label: string;
  /** One line on what the view tells you (shown in "More views"). */
  hint?: string;
}

/** The tools in the tab row: risk, where new money goes, what the future could hold, how a rule did, and the market state. The book itself lives in Portfolio. */
export const PRIMARY_VIEWS: QuantLabView[] = [
  { id: "risk", label: "Risk" },
  { id: "allocator", label: "Allocator" },
  { id: "scenarios", label: "Monte Carlo" },
  { id: "backtest", label: "Backtest" },
  { id: "regime", label: "Regime" },
];

/** Everything else, behind "More views". Every view keeps its URL. */
export const MORE_VIEW_GROUPS: { label: string; views: QuantLabView[] }[] = [
  {
    label: "Your book",
    views: [
      { id: "overview", label: "Overview", hint: "Time-weighted return, drawdown and allocation. Same book as Portfolio." },
      { id: "holdings", label: "Holdings", hint: "Per depot, with risk scorecard, factor exposure and rebalance." },
    ],
  },
  {
    label: "Analysis",
    views: [
      { id: "analysis", label: "Analysis", hint: "Correlation, attribution and factor exposure of your book." },
    ],
  },
  {
    label: "Research",
    views: [
      { id: "research", label: "Research library", hint: "Saved papers and notes behind the methods." },
      { id: "llm-research", label: "LLM research", hint: "Questions answered by the language model, with sources." },
      { id: "intelligence", label: "Market intelligence", hint: "News, sentiment and analyst views on your names." },
    ],
  },
  {
    label: "Runs",
    views: [
      { id: "runs", label: "Runs and experiments", hint: "Log of model and backtest runs, and the strategy ideas tested." },
    ],
  },
];

const PRIMARY_TABS = PRIMARY_VIEWS.map((view) => ({ to: `/quantlab/${view.id}`, label: view.label }));

interface QuantLabHeaderProps {
  onRefresh: () => void;
}

function MoreViewsMenu({ currentId }: { currentId: string }) {
  const tx = useTx();
  const current = MORE_VIEW_GROUPS.flatMap((group) => group.views).find((view) => view.id === currentId);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          aria-current={current ? "page" : undefined}
          className={cn(
            "flex min-h-11 shrink-0 items-center gap-1 whitespace-nowrap rounded-full px-4 py-2 text-sm font-medium transition-colors sm:min-h-0",
            "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-1",
            current ? "bg-accent/15 text-accent" : "text-text-secondary hover:bg-surface-2 hover:text-text-primary",
          )}
        >
          {/* The size sits on the span: the global `button { font: inherit }` rule beats a size on the button. */}
          <span className="text-sm">{tx(current ? current.label : "More views")}</span>
          <ChevronDown className="h-4 w-4 shrink-0" aria-hidden="true" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-72">
        {MORE_VIEW_GROUPS.map((group) => (
          <DropdownMenuGroup key={group.label}>
            <DropdownMenuLabel className="text-xs uppercase tracking-wide">{tx(group.label)}</DropdownMenuLabel>
            {group.views.map((view) => (
              <DropdownMenuItem key={view.id} asChild className={cn("min-h-11 sm:min-h-0", view.id === currentId && "text-accent")}>
                <Link to={`/quantlab/${view.id}`} className="flex flex-col items-start">
                  <span>{tx(view.label)}</span>
                  {view.hint && <span className="text-[11px] font-normal text-text-muted">{tx(view.hint)}</span>}
                </Link>
              </DropdownMenuItem>
            ))}
          </DropdownMenuGroup>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function QuantLabHeader({
  onRefresh,
}: QuantLabHeaderProps) {
  const tx = useTx();
  const location = useLocation();
  const segments = location.pathname.split("/").filter(Boolean);
  const viewId = segments.at(-1) ?? "overview";

  return (
    <div className="space-y-4">
      <PageHeader
        title="Quant Lab"
        subtitle={tx("Risk, allocation, Monte Carlo and backtests on your book.")}
        icon={<FlaskConical className="h-6 w-6" />}
        actions={
          <>
            <Button asChild variant="outline" size="sm">
              <Link to="/portfolio/holdings"><BarChart3 className="mr-2 h-4 w-4" />{tx("Portfolio")}</Link>
            </Button>
            <Button size="icon" variant="ghost" title={tx("Refresh view data")} aria-label={tx("Refresh view data")} onClick={onRefresh}>
              <RefreshCw className="h-4 w-4" />
            </Button>
          </>
        }
      />
      {/* One tab row: the five main views, the rest under "More views". */}
      <div className="flex items-stretch">
        <TabNav
          tabs={PRIMARY_TABS}
          ariaLabel={tx("Quant Lab views")}
          className="mx-0 min-w-0 flex-1 px-0 lg:mx-0 lg:px-0"
        />
        <MoreViewsMenu currentId={viewId} />
      </div>
    </div>
  );
}
