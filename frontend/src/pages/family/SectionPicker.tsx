import { useT, type TextKey } from "../../lib/i18n";

export const SECTION_LABELS: { id: string; label: TextKey; help: TextKey }[] = [
  { id: "overview", label: "secOverview", help: "secOverviewHelp" },
  { id: "holdings", label: "secHoldings", help: "secHoldingsHelp" },
  { id: "dividends", label: "secDividends", help: "secDividendsHelp" },
  { id: "spending", label: "secSpending", help: "secSpendingHelp" },
  { id: "performance", label: "secPerformance", help: "secPerformanceHelp" },
  { id: "activity", label: "secActivity", help: "secActivityHelp" },
  { id: "tax", label: "secTax", help: "secTaxHelp" },
  { id: "news", label: "secNews", help: "secNewsHelp" },
  { id: "ideas", label: "secIdeas", help: "secIdeasHelp" },
  { id: "watchlist", label: "secWatchlist", help: "secWatchlistHelp" },
  { id: "risk", label: "secRisk", help: "secRiskHelp" },
  { id: "goal", label: "secGoal", help: "secGoalHelp" },
  { id: "analysis", label: "secAnalysis", help: "secAnalysisHelp" },
  { id: "learn", label: "secLearn", help: "secLearnHelp" },
];

/** Section picker, shared by the wizard and the settings page. */
export function SectionPicker({ value, onChange }: { value: string[]; onChange: (next: string[]) => void }) {
  const { t } = useT();
  return (
    <div className="space-y-2">
      {SECTION_LABELS.map((s) => {
        const locked = s.id === "overview";
        const checked = value.includes(s.id);
        return (
          <label key={s.id} className="flex cursor-pointer items-start gap-3 rounded-lg border border-border p-3">
            <input
              type="checkbox"
              className="mt-1 h-5 w-5 shrink-0"
              checked={checked}
              disabled={locked}
              onChange={() => onChange(checked ? value.filter((v) => v !== s.id) : [...value, s.id])}
            />
            <span>
              <span className="block font-medium">{t(s.label)}</span>
              <span className="block text-sm text-text-secondary">{t(s.help)}</span>
            </span>
          </label>
        );
      })}
    </div>
  );
}

