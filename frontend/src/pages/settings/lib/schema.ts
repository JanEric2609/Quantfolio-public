import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  Bell,
  Bot,
  Building2,
  Compass,
  FlaskConical,
  Gauge,
  HardDrive,
  Home,
  Landmark,
  LineChart,
  Lock,
  ShieldCheck,
  UserCog,
  Users,
  type LucideIcon,
} from "lucide-react";
import {
  getSettings,
  getSettingsAttention,
  getSettingsSchema,
  type AttentionItem,
  type SettingsArea,
  type SettingsCatalogEntry,
  type SettingsConnection,
  type SettingsPageMeta,
  type SettingsPayload,
  type SettingsSchemaResponse,
} from "../../../lib/api";
import { useTx } from "../../../lib/pageText";

export const AREAS: { id: SettingsArea; label: string }[] = [
  { id: "you", label: "You" },
  { id: "connections", label: "Connections" },
  { id: "engine", label: "Engine tuning" },
  { id: "system", label: "System" },
];

export const PAGE_ICONS: Record<string, LucideIcon> = {
  overview: Home,
  status: Gauge,
  profile: UserCog,
  tax: Landmark,
  bank: Building2,
  "market-data": LineChart,
  ai: Bot,
  "notes-alerts": Bell,
  discover: Compass,
  regime: Activity,
  research: FlaskConical,
  verification: ShieldCheck,
  security: Lock,
  storage: HardDrive,
  family: Users,
};

/** The Status page is not a catalog page (no settings), but lives under System. */
export const STATUS_PAGE: SettingsPageMeta = {
  group: "status",
  path: "status",
  area: "system",
  label: "Status & jobs",
  description: "Background worker, scheduled jobs, data providers, research extracts and bank sync.",
};

/** Family accounts has its own screen (no catalog settings); it is listed so people find it. */
export const FAMILY_PAGE: SettingsPageMeta = {
  group: "family",
  path: "family",
  area: "you",
  label: "Family accounts",
  description: "Invite family members to their own simple view.",
};

/** Old Control Center slugs → their new page. */
export const LEGACY_PATHS: Record<string, string> = {
  overview: "",
  plan: "profile",
  general: "profile",
  banking: "bank",
  "ai-llm": "ai",
  "ai-research": "ai",
  "research-notes": "notes-alerts",
  notifications: "notes-alerts",
  automation: "discover",
  alphacrafter: "research",
  experimental: "regime",
  cronjobs: "status",
  integrations: "market-data",
  diagnostics: "status",
};

export const SETTINGS_KEY = ["settings"] as const;
export const SCHEMA_KEY = ["settings", "schema"] as const;
export const ATTENTION_KEY = ["settings", "attention"] as const;

export function useSettingsSchema() {
  return useQuery({ queryKey: SCHEMA_KEY, queryFn: getSettingsSchema, staleTime: 5 * 60_000 });
}

export function useSettingsValues() {
  return useQuery<SettingsPayload>({ queryKey: SETTINGS_KEY, queryFn: getSettings });
}

export function useAttention() {
  return useQuery({ queryKey: ATTENTION_KEY, queryFn: getSettingsAttention, refetchInterval: 60_000 });
}

export type SettingsModel = {
  pages: SettingsPageMeta[];
  entries: SettingsCatalogEntry[];
  connections: SettingsConnection[];
  pageByPath: Map<string, SettingsPageMeta>;
  pageByGroup: Map<string, SettingsPageMeta>;
  entriesForGroup: (group: string) => SettingsCatalogEntry[];
  connectionsForGroup: (group: string) => SettingsConnection[];
};

/** The catalog comes from the server in English; its wording is translated here, once, for every screen that reads it. */
function translateSchema(data: SettingsSchemaResponse, tx: (en: string) => string) {
  const opt = <T extends string | null | undefined>(text: T) => (text ? tx(text) : text) as T;
  return {
    pages: (data.pages ?? []).map((page) => ({ ...page, label: tx(page.label), description: tx(page.description) })),
    entries: Object.values(data.catalog ?? {}).map((entry) => ({
      ...entry,
      label: tx(entry.label),
      help: opt(entry.help),
      section: opt(entry.section),
      extended_help: opt(entry.extended_help),
      placeholder: opt(entry.placeholder),
      setup_steps: entry.setup_steps?.map(tx),
      option_labels: entry.option_labels && Object.fromEntries(Object.entries(entry.option_labels).map(([k, v]) => [k, tx(v)])),
    })),
    connections: (data.connections ?? []).map((connection) => ({
      ...connection,
      label: tx(connection.label),
      description: tx(connection.description),
      secret_label: tx(connection.secret_label),
      meta_fields: connection.meta_fields.map((field) => ({ ...field, label: tx(field.label), placeholder: opt(field.placeholder) })),
    })),
  };
}

export function useSettingsModel(): SettingsModel | undefined {
  const schema = useSettingsSchema();
  const tx = useTx();
  return useMemo(() => {
    if (!schema.data) return undefined;
    const translated = translateSchema(schema.data, tx);
    const catalogPages = translated.pages;
    // Family sits after the owner's own pages in the "You" area; Status closes "System".
    const pages = [...catalogPages, FAMILY_PAGE, STATUS_PAGE];
    const { entries, connections } = translated;
    return {
      pages,
      entries,
      connections,
      pageByPath: new Map(pages.map((page) => [page.path, page])),
      pageByGroup: new Map(pages.map((page) => [page.group, page])),
      entriesForGroup: (group: string) => entries.filter((entry) => entry.group === group),
      connectionsForGroup: (group: string) => connections.filter((connection) => connection.group === group),
    };
  }, [schema.data, tx]);
}

/** Attention items that point at a Control Center page, keyed by page path. */
export function attentionByPath(items: AttentionItem[] | undefined) {
  const byPath = new Map<string, AttentionItem[]>();
  for (const item of items ?? []) {
    const match = item.href.match(/^\/settings\/([^?#/]+)/);
    const path = match?.[1];
    if (!path) continue;
    byPath.set(path, [...(byPath.get(path) ?? []), item]);
  }
  return byPath;
}
