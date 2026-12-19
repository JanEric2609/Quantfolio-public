import { translate, type Lang, type TextKey } from "../../lib/i18n";
import type { FamilyPreferences } from "../../lib/api";
import { cn } from "../../lib/utils";

type Level = FamilyPreferences["knowledge_level"];

const LEVELS: { id: Level; title: TextKey; text: TextKey }[] = [
  { id: "beginner", title: "lvlBeginner", text: "lvlBeginnerD" },
  { id: "informed", title: "lvlInformed", text: "lvlInformedD" },
  { id: "expert", title: "lvlExpert", text: "lvlExpertD" },
];

/** Three plain choices. The level changes how deep explanations go, never which sections exist. */
export function LevelPicker({ value, onChange, lang }: { value: Level; onChange: (level: Level) => void; lang: Lang }) {
  const t = (key: TextKey) => translate(lang, key);
  return (
    <div role="radiogroup" aria-label={t("lvlTitle")} className="grid gap-2 sm:grid-cols-3">
      {LEVELS.map((l) => (
        <button
          key={l.id}
          type="button"
          role="radio"
          aria-checked={value === l.id}
          onClick={() => onChange(l.id)}
          className={cn(
            "rounded-lg border p-3 text-left",
            value === l.id ? "border-accent bg-surface-2" : "border-border bg-surface hover:bg-surface-2",
          )}
        >
          <span className="block font-medium">{t(l.title)}</span>
          <span className="block text-sm text-text-secondary">{t(l.text)}</span>
        </button>
      ))}
    </div>
  );
}
