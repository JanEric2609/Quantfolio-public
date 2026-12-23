import { translateText } from "../../lib/pageText";
import { useUiStore } from "../../lib/store";
import { Button } from "../ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../ui/card";

/** Download of the signed-in person's own data (a plain link: the session cookie goes with it). */
export function DataExport({ lang }: { lang?: "en" | "de" }) {
  const stored = useUiStore((s) => s.lang);
  const t = (en: string) => translateText(lang ?? stored, en);
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle as="h2" className="text-base font-medium">{t("Your data")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm text-text-secondary">{t("A ZIP file with tables you can open in Excel. Sign-in details are not included.")}</p>
        <Button asChild variant="outline" className="min-h-11">
          <a href="/api/me/export" download>{t("Download my data")}</a>
        </Button>
      </CardContent>
    </Card>
  );
}
