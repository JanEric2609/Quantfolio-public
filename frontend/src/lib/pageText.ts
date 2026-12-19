import { useUiStore } from "./store";

/**
 * German wording for the main page texts, keyed by the English source string.
 * A text with no entry shows in English, so a page can be translated one string at a time.
 */
export const DE: Record<string, string> = {
  "Research only.": "Nur Recherche.",
  "Run history": "Verlauf der Läufe",
  "Shortlist & Dossiers": "Auswahlliste & Dossiers",
  "Run a discovery funnel to generate shortlist candidates and dossiers.": "Starte einen Entdeckungslauf, um Kandidaten und Dossiers zu erzeugen.",
  "Discover": "Entdecken",
  "Idea funnel, shortlist, and track record": "Ideentrichter, Auswahlliste und Trefferbilanz",
  "Discover sections": "Bereiche von Entdecken",
  "Funnel": "Trichter",
  "Track Record": "Trefferbilanz",
  "Watchlist": "Merkliste",
  "Configs": "Einstellungen",
  "Budget": "Budget",
  "Budget sections": "Budget-Bereiche",
  "Overview": "Übersicht",
  "Envelopes": "Umschläge",
  "Income": "Einkommen",
  "Expenses": "Ausgaben",
  "Subscriptions": "Abos",
  "Invoices": "Rechnungen",
  "Monthly Spend": "Monatliche Ausgaben",
  "Subscriptions Run Rate": "Abo-Kosten pro Monat",
  "Unpaid Invoices": "Offene Rechnungen",
  "Net Income": "Nettoeinkommen",
  "All categories": "Alle Kategorien",
  "Search expenses": "Ausgaben suchen",
  "Search description": "Beschreibung suchen",
  "Category": "Kategorie",
  "From date": "Von Datum",
  "To date": "Bis Datum",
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
};

export function translateText(lang: "en" | "de", en: string): string {
  return lang === "de" ? (DE[en] ?? en) : en;
}

/** `const tx = useTx(); tx("Total value")` gives the text in the reader's language. */
export function useTx(): (en: string) => string {
  const lang = useUiStore((s) => s.lang);
  return (en) => translateText(lang, en);
}
