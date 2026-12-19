import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { ActivityTable } from "./components/ActivityTable";
import { DividendCard } from "./components/DividendCard";
import { TradeJournalCard } from "./components/TradeJournalCard";
import { useTx } from "../../lib/pageText";

export function ActivityTab() {
  const tx = useTx();
  return (
    <div className="space-y-3">
      {/* Trades lost its tab; the trade log is reached from here. */}
      <div className="flex justify-end">
        <Link to="/portfolio/trades" className="inline-flex items-center gap-1 text-sm font-medium text-accent hover:underline">
          {tx("Trade log")} <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Link>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <TradeJournalCard />
        <DividendCard />
      </div>
      <ActivityTable />
    </div>
  );
}
