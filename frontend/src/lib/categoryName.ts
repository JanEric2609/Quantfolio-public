import { useCallback } from "react";
import { useTx } from "./pageText";

/** The categories every account starts with are stored in English (merchant rules match them by name). */
const BUILT_IN = new Set([
  "Groceries", "Eating Out", "Housing/Rent", "Utilities", "Transport", "Education",
  "Health", "Subscriptions", "Social & Entertainment", "Travel", "Miscellaneous",
  // Not categories: the fixed words of the cash-flow chart.
  "Income", "Other income", "Uncategorized", "Other",
]);

/** A built-in category in the screen's language; a name the person chose stays as it is. Display only. */
export function useCategoryName(): (name: string) => string {
  const tx = useTx();
  // "::category" because "Health" and "Utilities" mean something else on other screens.
  return useCallback((name: string) => (BUILT_IN.has(name) ? tx(`${name}::category`) : name), [tx]);
}

/** Stored codes for how often something repeats and where a line came from. */
const CODES: Record<string, string> = {
  weekly: "Weekly::cycle", monthly: "Monthly", quarterly: "Quarterly::cycle", annual: "Annual",
  manual: "Manual", dkb: "DKB", dkb_auto: "DKB", dkb_verified: "DKB",
  subscription: "Subscription::source", invoice: "Invoice::source", expenses: "Expenses",
};

export function useCodeName(): (code: string) => string {
  const tx = useTx();
  return useCallback((code: string) => (CODES[code] ? tx(CODES[code]) : code), [tx]);
}
