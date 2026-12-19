import type { Lang } from "./i18n";

export type Level = "beginner" | "informed" | "expert";

/** German wording and plain-language versions of the terms people meet first. */
interface Local {
  de?: { label: string; body: string };
  plain?: { en: string; de: string };
}

export const LOCALISED: Record<string, Local> = {
  etf: { plain: { en: "A basket of many shares you buy in one go. It is cheap and spreads your risk.", de: "Ein Korb aus vielen Aktien, den man mit einem Kauf erwirbt. Das ist günstig und verteilt das Risiko." }, de: { label: "ETF", body: "Ein börsengehandelter Indexfonds: bildet einen Index nach und ist breit gestreut und günstig." } },
  gain: { plain: { en: "What your holdings are worth now minus what you paid in.", de: "Was Ihre Anlagen jetzt wert sind, abzüglich dessen, was Sie eingezahlt haben." }, de: { label: "Gewinn", body: "Aktueller Wert abzüglich Einstandswert, vor Steuern und Gebühren." } },
  dividend: { plain: { en: "A share of a company's profit paid out to you, usually once or twice a year.", de: "Ein Anteil am Gewinn einer Firma, der an Sie ausgezahlt wird, meist ein- bis zweimal im Jahr." }, de: { label: "Dividende", body: "Gewinnausschüttung eines Unternehmens oder Fonds an seine Anleger." } },
  diversification: { plain: { en: "Not putting all eggs in one basket: if one holding falls, others may hold up.", de: "Nicht alles auf eine Karte setzen: Fällt eine Anlage, halten sich andere vielleicht." }, de: { label: "Streuung", body: "Verteilung des Geldes auf viele Anlagen, um das Einzelrisiko zu senken." } },
  max_drawdown: { plain: { en: "The biggest fall from a high point to the next low. It shows how bad it felt at the worst time.", de: "Der größte Rückgang von einem Höchststand bis zum nächsten Tiefpunkt. So schlimm war es zur schlechtesten Zeit." }, de: { label: "Maximaler Rückgang", body: "Größter Verlust vom Höchststand bis zum folgenden Tiefstand im Zeitraum." } },
  volatility: { plain: { en: "How much the price jumps around. More jumping means a bumpier ride.", de: "Wie stark der Kurs schwankt. Mehr Schwankung heißt eine unruhigere Fahrt." }, de: { label: "Schwankung", body: "Standardabweichung der Renditen, auf ein Jahr hochgerechnet." } },
  sharpe: { plain: { en: "How much return you got for the ups and downs you lived through. Higher is better.", de: "Wie viel Ertrag Sie für die erlebten Schwankungen bekamen. Höher ist besser." }, de: { label: "Sharpe-Ratio", body: "Überrendite je Einheit Gesamtschwankung. Über 1 ist gut, über 2 sehr gut." } },
  beta: { plain: { en: "How strongly a holding follows the market. 1 means it moves with it.", de: "Wie stark eine Anlage dem Markt folgt. 1 bedeutet: gleiche Bewegung wie der Markt." }, de: { label: "Beta", body: "Empfindlichkeit gegenüber dem Vergleichsindex. 1,0 = wie der Markt." } },
};

/**
 * The wording for a glossary entry in the reader's language and level.
 * Beginner gets the plain sentence, informed gets plain plus the precise text,
 * expert gets the precise text. Terms without a local version fall back to English.
 */
export function localise(
  key: string,
  en: { label: string; body: string },
  lang: Lang,
  level: Level,
): { label: string; body: string } {
  const loc = LOCALISED[key];
  const precise = lang === "de" && loc?.de ? loc.de : en;
  const plain = loc?.plain?.[lang];
  if (!plain || level === "expert") return precise;
  if (level === "beginner") return { label: precise.label, body: plain };
  return { label: precise.label, body: `${plain} ${precise.body}` };
}
