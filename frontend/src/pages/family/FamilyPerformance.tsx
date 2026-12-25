import { TrendingUp } from "lucide-react";
import { PageHeader } from "../../components/composed/PageHeader";
import { useT } from "../../lib/i18n";
import { PerformanceTab } from "../portfolio/PerformanceTab";

/** The owner's performance page on a family member's own DKB securities. */
export function FamilyPerformance() {
  const { t } = useT();
  return (
    <div className="space-y-6">
      <PageHeader title={t("secPerformance")} subtitle={t("secPerformanceHelp")} icon={<TrendingUp className="h-6 w-6" />} />
      {/* The owner's view has small mouse-sized switches; an iPad needs a finger's height. */}
      <div className="min-w-0 [@media(pointer:coarse)]:[&_button:not([aria-label])]:min-h-11">
        <PerformanceTab />
      </div>
    </div>
  );
}
