import { translate, type Lang, type TextKey } from "../../lib/i18n";

const BROKERS: { id: string; label: TextKey; help: TextKey }[] = [
  { id: "dkb", label: "bankDkb", help: "bankDkbD" },
  { id: "other", label: "bankOther", help: "bankOtherD" },
];

/** Which bank or broker the person uses. A choice only: it connects nothing by itself. */
export function BrokerPicker({ value, onChange, lang }: { value: string[]; onChange: (next: string[]) => void; lang: Lang }) {
  const t = (key: TextKey) => translate(lang, key);
  return (
    <div className="space-y-2">
      {BROKERS.map((b) => {
        const checked = value.includes(b.id);
        return (
          <label key={b.id} className="flex cursor-pointer items-start gap-3 rounded-lg border border-border p-3">
            <input
              type="checkbox"
              className="mt-1 h-5 w-5 shrink-0"
              checked={checked}
              onChange={() => onChange(checked ? value.filter((v) => v !== b.id) : [...value, b.id])}
            />
            <span>
              <span className="block font-medium">{t(b.label)}</span>
              <span className="block text-sm text-text-secondary">{t(b.help)}</span>
            </span>
          </label>
        );
      })}
    </div>
  );
}
