import { useUiStore } from "./store";

/**
 * German wording for the main page texts, keyed by the English source string.
 * A text with no entry shows in English, so a page can be translated one string at a time.
 */
export const DE: Record<string, string> = {
  // Home
  "Home": "Start",
  "Your money at a glance.": "Ihr Geld auf einen Blick.",
  "Detailed overview": "Detaillierte Übersicht",
  "Retry": "Erneut versuchen",
  "Total value": "Gesamtwert",
  "Could not load your portfolio value.": "Der Portfoliowert konnte nicht geladen werden.",
  "Could not load your value history.": "Der Wertverlauf konnte nicht geladen werden.",
  "Could not load the list.": "Die Liste konnte nicht geladen werden.",
  "Portfolio value over time": "Portfoliowert im Zeitverlauf",
  "Portfolio value": "Portfoliowert",
  "Needs you": "Braucht Sie",
  "Decide": "Entscheiden",
  "Review": "Prüfen",
  "No change": "Keine Änderung",
  "Rebalance": "Umschichten",
  "Open the plan": "Plan öffnen",
  "Since the last close": "Seit dem letzten Schlusskurs",
  "No day move yet: the book needs two priced days.": "Noch keine Tagesänderung: Es braucht zwei Tage mit Kursen.",
  "Next": "Als Nächstes",
  "Nothing to do today.": "Heute ist nichts zu tun.",
  "Where the book is held": "Wo das Vermögen liegt",
  // This month
  "This month": "Dieser Monat",
  "Plan settings": "Planeinstellungen",
  "What to do": "Was zu tun ist",
  "Optional, from cash above your reserve": "Optional, aus Bargeld über Ihrer Reserve",
  "Your plan vs target": "Ihr Plan im Vergleich zum Ziel",
  "What the book is exposed to": "Wofür Ihr Vermögen anfällig ist",
  "Stock picks:": "Aktienauswahl:",
  "Evidence": "Belege",
  "More detail": "Mehr Details",
  "Money details": "Details zum Geld",
  "Cash": "Bargeld",
  "Savings plans that already run": "Bereits laufende Sparpläne",
  "Bonds, cash and gold": "Anleihen, Bargeld und Gold",
  "Evidence details": "Details zu den Belegen",
  "How this plan is decided": "Wie dieser Plan entsteht",
  "New money goes to whatever is below its target.": "Neues Geld geht dorthin, wo das Ziel noch nicht erreicht ist.",
  "How this works": "So funktioniert es",
  "Analysis report": "Analysebericht",
  "Portfolio": "Portfolio",
  "Portfolio sections": "Portfolio-Bereiche",
  "Holdings": "Bestände",
  "Performance": "Wertentwicklung",
  "Risk": "Risiko",
  "Targets & drift": "Ziele & Abweichung",
  "Accounts": "Konten",
  "Activity": "Aktivität",
  "Failed to load holdings data.": "Die Bestände konnten nicht geladen werden.",
  "Failed to load portfolio summary.": "Die Portfolio-Übersicht konnte nicht geladen werden.",
  "Asset classes": "Anlageklassen",
  "No positions": "Keine Positionen",
  "Last sync": "Letzte Synchronisierung",
  "No broker synced": "Noch kein Broker synchronisiert",
  "Net worth": "Gesamtvermögen",
  "Open in Quant Lab": "Im Quant Lab öffnen",
  "Performance could not be loaded.": "Die Wertentwicklung konnte nicht geladen werden.",
  "Fall from the previous high": "Rückgang vom letzten Höchststand",
  "Month by month": "Monat für Monat",
  "Month": "Monat",
  "Your book": "Ihr Vermögen",
  "Difference": "Unterschied",
  "Net deposits": "Netto-Einzahlungen",
  "Period": "Zeitraum",
  "Your investments (time-weighted)": "Ihre Anlagen (zeitgewichtet)",
  "Your deposits earned (IRR)": "Ihre Einzahlungen brachten (interner Zinsfuß)",
  "Deepest fall": "Größter Rückgang",
  "Since start": "Seit Beginn",
  "This year": "Dieses Jahr",
  "Total:": "Summe:",
  "Tolerance:": "Toleranz:",
  "Save Targets": "Ziele speichern",
  "Cancel": "Abbrechen",
  "Normalize": "Auf 100 % bringen",
  "Failed to load allocation data.": "Die Aufteilung konnte nicht geladen werden.",
  "Target vs Current": "Ziel und Ist",
  "Plan sleeves (targets)": "Plan-Bausteine (Ziele)",
  "Current Allocation": "Aktuelle Aufteilung",
  "Turn on": "Einschalten",
  "Connections": "Verbindungen",
  "Import CSV": "CSV importieren",
  "Trade log": "Handelsprotokoll",
};

export function translateText(lang: "en" | "de", en: string): string {
  return lang === "de" ? (DE[en] ?? en) : en;
}

/** `const tx = useTx(); tx("Total value")` gives the text in the reader's language. */
export function useTx(): (en: string) => string {
  const lang = useUiStore((s) => s.lang);
  return (en) => translateText(lang, en);
}
