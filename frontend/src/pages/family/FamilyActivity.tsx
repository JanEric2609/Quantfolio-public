import { ArrowLeftRight } from "lucide-react";
import { PageHeader } from "../../components/composed/PageHeader";
import { useT } from "../../lib/i18n";
import { ActivityTable } from "../portfolio/components/ActivityTable";

/** Every booking a member's DKB update brought in. */
export function FamilyActivity() {
  const { t } = useT();
  return (
    <div className="space-y-6">
      <PageHeader title={t("secActivity")} subtitle={t("secActivityHelp")} icon={<ArrowLeftRight className="h-6 w-6" />} />
      <div className="min-w-0 [@media(pointer:coarse)]:[&_button:not([aria-label])]:min-h-11 [@media(pointer:coarse)]:[&_input]:h-11">
        <ActivityTable />
      </div>
    </div>
  );
}
