import type { Lang } from "./i18n";

/** German names of the navigation destinations, by route id. English stays in routeManifest.ts. */
const DE: Record<string, string> = {
  home: "Start",
  plan: "Dieser Monat",
  decide: "Entscheiden",
  portfolio: "Depot",
  tax: "Steuern",
  budget: "Haushalt",
  discover: "Entdecken",
  news: "Nachrichten",
  quantlab: "Quant-Labor",
  trust: "Kann ich dem trauen?",
  paper: "Papier-Depots",
  "strategy-lab": "Strategie-Labor",
  desk: "Derivate-Desk",
  ibkr: "Interactive Brokers",
  algo: "Algo (Forschung)",
  learn: "Lernen",
  settings: "Einstellungen",
};

const GROUP_DE: Record<string, string> = {
  today: "Heute",
  money: "Mein Geld",
  ideas: "Ideen",
  trust: "Vertrauen",
  tools: "Papierhandel",
  admin: "Verwaltung",
};

const MOBILE_DE: Record<string, string> = { Holdings: "Bestand", Overview: "Übersicht", Plan: "Plan", Decide: "Entscheiden" };

export const navLabel = (id: string, en: string, lang: Lang) => (lang === "de" ? (DE[id] ?? en) : en);
export const groupLabel = (id: string, en: string, lang: Lang) => (lang === "de" ? (GROUP_DE[id] ?? en) : en);
export const mobileLabel = (en: string, lang: Lang) => (lang === "de" ? (MOBILE_DE[en] ?? en) : en);
