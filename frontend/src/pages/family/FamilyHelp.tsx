import { useT, type TextKey } from "../../lib/i18n";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";

const TOPICS: [TextKey, TextKey][] = [
  ["helpPwT", "helpPwD"], ["helpPhoneT", "helpPhoneD"], ["helpDkbT", "helpDkbD"], ["helpOutT", "helpOutD"], ["helpValueT", "helpValueD"],
];

/** "What do I do if …" for family accounts. Each answer describes what the app really does. */
export function FamilyHelp() {
  const { t } = useT();
  return (
    <>
      <h1 className="font-display text-2xl font-semibold sm:text-3xl">{t("helpTitle")}</h1>
      <div className="space-y-4">
        {TOPICS.map(([title, body]) => (
          <Card key={title}>
            <CardHeader><CardTitle as="h2">{t(title)}</CardTitle></CardHeader>
            <CardContent className="text-base leading-relaxed">{t(body)}</CardContent>
          </Card>
        ))}
      </div>
    </>
  );
}
