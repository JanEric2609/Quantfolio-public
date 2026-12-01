import { useSearchParams } from "react-router-dom";
import { TabNav } from "../../../components/composed/TabNav";
import { RunsView } from "./RunsView";
import { ExperimentsView } from "./ExperimentsView";

const TABS = [
  { label: "Runs", param: "runs" },
  { label: "Experiments", param: "experiments" },
];

/** The log of model and backtest runs, and the strategy ideas tested: one page, two tabs. */
export function RunsAndExperimentsView() {
  const [params] = useSearchParams();
  return (
    <div className="space-y-4">
      <TabNav tabs={TABS} ariaLabel="Runs sections" defaultParam="runs" />
      {params.get("tab") === "experiments" ? <ExperimentsView /> : <RunsView />}
    </div>
  );
}
