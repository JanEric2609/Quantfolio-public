import { useState } from "react";
import { useNavigate } from "react-router-dom";
import type { FamilyPreferences } from "../../lib/api";
import { translate, useMe, useSavePreferences, type Lang } from "../../lib/i18n";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { HoldingForm } from "./HoldingForm";
import { LevelPicker } from "./LevelPicker";
import { SectionPicker } from "./SectionPicker";

/** First sign-in: language, what to show, first investment. Every step can be skipped. */
export function FamilyWizard() {
  const { data } = useMe();
  const save = useSavePreferences();
  const navigate = useNavigate();
  const [step, setStep] = useState(0);
  const [lang, setLang] = useState<Lang>(data?.preferences.language === "en" ? "en" : "de");
  const [level, setLevel] = useState<FamilyPreferences["knowledge_level"]>(data?.preferences.knowledge_level ?? "beginner");
  const [sections, setSections] = useState<string[]>(data?.preferences.sections ?? ["overview"]);
  const t = (key: Parameters<typeof translate>[1]) => translate(lang, key);

  const finish = async () => {
    await save({ language: lang, sections, knowledge_level: level, onboarded: true });
    navigate("/family", { replace: true });
  };

  return (
    <div className="mx-auto max-w-xl py-8">
      <p className="mb-2 text-sm text-text-secondary">{step + 1} / 3</p>
      <Card>
        <CardHeader>
          <CardTitle className="text-2xl">{step === 0 ? t("wizLanguage") : step === 1 ? t("wizSections") : t("wizFirst")}</CardTitle>
          {step === 0 && <p className="text-text-secondary">{t("wizWelcomeText")}</p>}
          {step === 1 && <p className="text-text-secondary">{t("wizSectionsText")}</p>}
          {step === 2 && <p className="text-text-secondary">{t("wizFirstText")}</p>}
        </CardHeader>
        <CardContent className="space-y-6">
          {step === 0 && (
            <div className="flex gap-3">
              {(["de", "en"] as const).map((l) => (
                <Button key={l} size="lg" variant={lang === l ? "default" : "outline"} onClick={() => setLang(l)}>
                  {l === "de" ? "Deutsch" : "English"}
                </Button>
              ))}
            </div>
          )}
          {step === 0 && (
            <div className="space-y-2">
              <h3 className="font-medium">{t("lvlTitle")}</h3>
              <LevelPicker value={level} onChange={setLevel} lang={lang} />
            </div>
          )}
          {step === 1 && <SectionPicker value={sections} onChange={setSections} />}
          {step === 2 && <HoldingForm onAdded={() => void finish()} />}
          <div className="flex justify-between">
            <Button variant="ghost" disabled={step === 0} onClick={() => setStep(step - 1)}>{t("back")}</Button>
            {step < 2 ? (
              <Button onClick={() => { if (step === 0) void save({ language: lang, knowledge_level: level }); setStep(step + 1); }}>{t("next")}</Button>
            ) : (
              <Button variant="outline" onClick={() => void finish()}>{t("skip")}</Button>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
