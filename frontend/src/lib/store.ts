import { create } from "zustand";
import { setPrivacyMode } from "./privacy";

import type { Lang } from "./i18n";
import type { Level } from "./glossaryLocal";

type ViewMode = "desktop" | "mobile";
type Density  = "comfortable" | "compact";
/** Which synced broker the position views show; "all" includes hand-entered holdings. */
export type BrokerFilter = "all" | "dkb" | "scalable" | "trading212";
const BROKER_FILTERS: readonly BrokerFilter[] = ["all", "dkb", "scalable", "trading212"];

interface UiState {
  viewMode: ViewMode;
  density: Density;
  textSize: "normal" | "large";
  setTextSize(t: "normal" | "large"): void;
  searchOpen: boolean;
  setViewMode(v: ViewMode): void;
  setDensity(d: Density): void;
  setSearchOpen(open: boolean): void;
  dkbUseTestPid: boolean;
  setDkbUseTestPid(v: boolean): void;
  /** The sidebar's "Research tools" group (Quant Lab, Strategy lab) is collapsed unless this is on. */
  showResearchTools: boolean;
  setShowResearchTools(v: boolean): void;
  /** Shared by every page with the All / DKB / Scalable / Trading 212 filter. */
  brokerFilter: BrokerFilter;
  setBrokerFilter(v: BrokerFilter): void;
  /** Blurs money amounts app-wide (percentages stay); persisted locally. */
  privacyMode: boolean;
  setPrivacyMode(v: boolean): void;
  /** Interface language. The server copy (`/api/me`) wins once it loads; this one avoids a flash. */
  lang: Lang;
  setLang(l: Lang): void;
  /** How much explanation the person wants; synced from `/api/me`. */
  level: Level;
  setLevel(v: Level): void;
}

function readFlag(key: string): boolean {
  try {
    return localStorage.getItem(key) === "true";
  } catch {
    return false;
  }
}

function readBrokerFilter(): BrokerFilter {
  try {
    const stored = localStorage.getItem("quantfolio:brokerFilter");
    return BROKER_FILTERS.includes(stored as BrokerFilter) ? (stored as BrokerFilter) : "all";
  } catch {
    return "all";
  }
}

function writeFlag(key: string, value: boolean): void {
  try {
    localStorage.setItem(key, String(value));
  } catch {
    // Storage blocked (private window): the choice lasts for this session only.
  }
}

function readLang(): Lang {
  try {
    const stored = localStorage.getItem("quantfolio:lang");
    if (stored === "de" || stored === "en") return stored;
    // Nothing chosen yet on this device: follow the browser, so a German phone gets a German sign-in page.
    return navigator.language?.toLowerCase().startsWith("de") ? "de" : "en";
  } catch {
    return "en";
  }
}

export const useUiStore = create<UiState>((set) => ({
  lang: readLang(),
  level: "informed",
  setLevel(v) { set({ level: v }); },
  setLang(l) {
    try {
      localStorage.setItem("quantfolio:lang", l);
    } catch {
      // Blocked storage: the choice lasts for this session.
    }
    document.documentElement.lang = l;
    set({ lang: l });
  },
  viewMode: (localStorage.getItem("quantfolio:viewMode") as ViewMode | null) ?? "desktop",
  density:  (localStorage.getItem("quantfolio:density")  as Density  | null) ?? "comfortable",
  textSize: (localStorage.getItem("quantfolio:textSize") === "large" ? "large" : "normal") as "normal" | "large",
  setTextSize(t) {
    try { localStorage.setItem("quantfolio:textSize", t); } catch { /* blocked storage: lasts for this session */ }
    document.documentElement.dataset.textSize = t;
    set({ textSize: t });
  },
  searchOpen: false,
  setViewMode(v) { localStorage.setItem("quantfolio:viewMode", v); set({ viewMode: v }); },
  setDensity(d)  { localStorage.setItem("quantfolio:density", d);  document.documentElement.dataset.density = d; set({ density: d }); },
  setSearchOpen(open) { set({ searchOpen: open }); },
  dkbUseTestPid: localStorage.getItem("quantfolio:dkbUseTestPid") === "true",
  setDkbUseTestPid(v) { localStorage.setItem("quantfolio:dkbUseTestPid", String(v)); set({ dkbUseTestPid: v }); },
  showResearchTools: readFlag("quantfolio:showResearchTools"),
  setShowResearchTools(v) { writeFlag("quantfolio:showResearchTools", v); set({ showResearchTools: v }); },
  privacyMode: readFlag("quantfolio:privacyMode"),
  setPrivacyMode(v) { writeFlag("quantfolio:privacyMode", v); setPrivacyMode(v); set({ privacyMode: v }); },
  brokerFilter: readBrokerFilter(),
  setBrokerFilter(v) {
    try {
      localStorage.setItem("quantfolio:brokerFilter", v);
    } catch {
      // Storage blocked: the filter lasts for this session only.
    }
    set({ brokerFilter: v });
  },
}));
