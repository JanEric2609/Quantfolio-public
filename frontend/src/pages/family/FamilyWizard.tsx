import { useState } from "react";
import { useNavigate } from "react-router-dom";
import type { FamilyPreferences } from "../../lib/api";
import { translate, useMe, useSavePreferences, type Lang } from "../../lib/i18n";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { HoldingForm } from "./HoldingForm";
import { DkbConnect } from "./DkbConnect";
import { LevelPicker } from "./LevelPicker";
import { BrokerPicker } from "./BrokerPicker";
import { SectionPicker } from "./SectionPicker";
import { useTx } from "../../lib/pageText";

/** First sign-in: language, what to show, first investment. Every step can be skipped. */
export function FamilyWizard() {
  const tx = useTx();
  const { data } = useMe();
  const save = useSavePreferences();
  const navigate = useNavigate();
  const [step, setStep] = useState(0);
  // The saved choice, not a copy of it: the header's DE/EN button must change this page too.
  const lang: Lang = data?.preferences.language === "en" ? "en" : "de";
  const [level, setLevel] = useState<FamilyPreferences["knowledge_level"]>(data?.preferences.knowledge_level ?? "beginner");
  const [brokers, setBrokers] = useState<string[]>(data?.preferences.brokers ?? []);
  const [sections, setSections] = useState<string[]>(data?.preferences.sections ?? ["overview"]);
  const t = (key: Parameters<typeof translate>[1]) => translate(lang, key);

  // The button sits at the bottom of a long step: the next one must start at its title.
  const go = (to: number) => {
    setStep(to);
    window.scrollTo(0, 0);
  };
  const finish = async () => {
    await save({ language: lang, brokers, sections, knowledge_level: level, onboarded: true });
    navigate("/family", { replace: true });
  };

  return (
    <div className="mx-auto max-w-xl py-8">
      <p className="mb-2 text-sm text-text-secondary">{step + 1} / 4</p>
      <Card>
        <CardHeader>
          <CardTitle as="h1" className="text-2xl">{step === 0 ? t("wizLanguage") : step === 1 ? t("wizBanks") : step === 2 ? t("wizSections") : brokers.includes("dkb") ? t("wizDkbTitle") : t("wizFirst")}</CardTitle>
          {step === 0 && <p className="text-text-secondary">{t("wizWelcomeText")}</p>}
          {step === 1 && <p className="text-text-secondary">{t("wizBanksText")}</p>}
          {step === 2 && <p className="text-text-secondary">{t("wizSectionsText")}</p>}
          {step === 3 && <p className="text-text-secondary">{t(brokers.includes("dkb") ? "wizDkbText" : "wizFirstText")}</p>}
        </CardHeader>
        <CardContent className="space-y-6">
          {step === 0 && (
            <div className="flex gap-3">
              {(["de", "en"] as const).map((l) => (
                <Button key={l} size="lg" variant={lang === l ? "default" : "outline"} onClick={() => void save({ language: l })}>
                  {l === "de" ? tx("Deutsch") : tx("English")}
                </Button>
              ))}
            </div>
          )}
          {step === 0 && (
            <div className="space-y-2">
              <h2 className="font-medium">{t("lvlTitle")}</h2>
              <LevelPicker value={level} onChange={setLevel} lang={lang} />
            </div>
          )}
          {step === 1 && <BrokerPicker value={brokers} onChange={setBrokers} lang={lang} />}
          {step === 2 && <SectionPicker value={sections} onChange={setSections} />}
          {step === 3 && (brokers.includes("dkb") ? <DkbConnect /> : <HoldingForm onAdded={() => void finish()} />)}
          <div className="flex justify-between">
            <Button variant="ghost" disabled={step === 0} onClick={() => go(step - 1)}>{t("back")}</Button>
            {step < 3 ? (
              <Button onClick={() => { if (step === 0) void save({ language: lang, knowledge_level: level }); go(step + 1); }}>{t("next")}</Button>
            ) : (
              <Button variant="outline" onClick={() => void finish()}>{t(brokers.includes("dkb") ? "finish" : "skip")}</Button>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
