import { useTx } from "../../lib/pageText";
import { Outlet, useSearchParams, useLocation } from "react-router-dom";
import { PageHeader } from "../../components/composed/PageHeader";
import { TabNav } from "../../components/composed/TabNav";
import { useInFamily } from "../../lib/useInFamily";
import { QuickAddExpense } from "./components/QuickAddExpense";

const TABS = [
  { to: "/money/overview", label: "Overview" },
  { to: "/money/envelopes", label: "Envelopes" },
  { to: "/money/income", label: "Income" },
  { to: "/money/expenses", label: "Expenses" },
  { to: "/money/subscriptions", label: "Subscriptions" },
  { to: "/money/invoices", label: "Invoices" },
];

export function MoneyLayout() {
  const tx = useTx();
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const inFamily = useInFamily();
  return (
    <div className="space-y-6">
      <PageHeader title={tx(inFamily ? "Spending" : "Budget")} actions={<QuickAddExpense />} />
      <TabNav tabs={TABS.map((tab) => ({ ...tab, label: tx(tab.label), to: `${inFamily ? "/family" : ""}${tab.to}${location.search}` }))} ariaLabel={tx("Budget sections")} />
      {/* The owner's pages have small mouse-sized switches; an iPad needs a finger's height. */}
      <div className="min-w-0 [@media(pointer:coarse)]:[&_button:not([aria-label])]:min-h-11 [@media(pointer:coarse)]:[&_input]:min-h-11">
        <Outlet context={{ searchParams }} />
      </div>
    </div>
  );
}
