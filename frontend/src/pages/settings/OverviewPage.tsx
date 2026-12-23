import { useTx } from "../../lib/pageText";
import { useMemo } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpCircle, Building2, CheckCircle2, MonitorSmartphone, Users, type LucideIcon } from "lucide-react";
import { api, listNotifications, type FamilyAccount, type SettingsPageMeta } from "../../lib/api";
import { AttentionList } from "../../components/composed/AttentionList";
import { Skeleton } from "../../components/ui/skeleton";
import { fill } from "../../lib/pageText";
import { connectionStatus } from "./lib/connections";
import { AREAS, PAGE_ICONS, useAttention, useSettingsModel, useSettingsValues, type SettingsModel } from "./lib/schema";
import { differsFromDefault } from "./lib/values";

const SHORTCUTS: { to: string; icon: LucideIcon; title: string; detail: string }[] = [
  { to: "/settings/family", icon: Users, title: "Invite family", detail: "Send a link for their own simple view" },
  { to: "/settings/status?tab=updates", icon: ArrowUpCircle, title: "Update the app", detail: "Check first, then update" },
  { to: "/settings/bank", icon: Building2, title: "Connect a bank", detail: "DKB, Scalable, Trading 212" },
  { to: "/settings/security", icon: MonitorSmartphone, title: "Sign-in security", detail: "Passkeys and signed-in devices" },
];

export function OverviewPage() {
  const tx = useTx();
  const attention = useAttention();
  const notifications = useQuery({ queryKey: ["notifications"], queryFn: listNotifications });
  const items = attention.data?.items ?? [];
  const problems = items.filter((item) => item.severity !== "info");
  const suggestions = items.filter((item) => item.severity === "info");
  // The bell counts unread alerts, which are not problems to fix; say so, so "All good" next to a red 1 makes sense.
  const unread = notifications.data?.unread_count ?? 0;

  return (
    <div className="space-y-8">
      <h2 className="font-display text-2xl font-semibold text-text-primary">{tx("Overview")}</h2>

      <section aria-labelledby="attention-title" className="space-y-2">
        <h3 id="attention-title" className="text-xs font-semibold uppercase tracking-wide text-text-muted">
          {tx("Needs attention")}
        </h3>
        {attention.isLoading ? (
          <Skeleton className="h-24 w-full" />
        ) : attention.isError ? (
          <p role="alert" className="rounded-lg border border-danger/30 bg-danger/10 p-4 text-sm text-danger">
            {tx("Could not load the attention list:")} {attention.error instanceof Error ? attention.error.message : "unknown error"}
          </p>
        ) : problems.length ? (
          <AttentionList items={problems} />
        ) : (
          <div className="flex items-center gap-3 rounded-lg border border-border bg-surface p-4 text-sm">
            <CheckCircle2 className="h-5 w-5 text-success" aria-hidden="true" />
            <span>{tx("All good — nothing needs fixing.")}</span>
          </div>
        )}
        {unread > 0 ? (
          <p className="text-sm text-text-secondary">
            {fill(tx(unread === 1 ? "{n} unread alert" : "{n} unread alerts"), { n: unread })} · {tx("open the bell at the top right.")}
          </p>
        ) : null}
        {suggestions.length ? (
          <details className="group">
            <summary className="cursor-pointer py-1 text-sm text-text-secondary hover:text-text-primary">
              {fill(tx(suggestions.length === 1 ? "{n} optional suggestion" : "{n} optional suggestions"), { n: suggestions.length })}
            </summary>
            <AttentionList items={suggestions} />
          </details>
        ) : null}
      </section>

      <nav aria-label={tx("Shortcuts")} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {SHORTCUTS.map(({ to, icon: Icon, title, detail }) => (
          <Link key={to} to={to} className="group rounded-lg border border-border bg-surface p-4 transition-colors hover:border-accent/50 hover:bg-surface-2">
            <Icon className="mb-3 h-5 w-5 text-accent" aria-hidden="true" />
            <span className="block text-sm font-semibold text-text-primary">{tx(title)}</span>
            <span className="block text-xs text-text-muted">{tx(detail)}</span>
          </Link>
        ))}
      </nav>

      <AreaTiles />
    </div>
  );
}

function AreaTiles() {
  const tx = useTx();
  const model = useSettingsModel();
  const values = useSettingsValues();
  const family = useQuery({ queryKey: ["family-accounts"], queryFn: () => api<FamilyAccount[]>("/api/family/users") });
  const summaries = useMemo(
    () => (model ? pageSummaries(model, values.data, family.data, tx) : new Map<string, string>()),
    [model, values.data, family.data, tx],
  );

  if (!model) return <Skeleton className="h-64 w-full" />;
  return (
    <div className="columns-1 gap-4 md:columns-2" data-testid="area-tiles">
      {AREAS.map((area) => (
        <section key={area.id} aria-labelledby={`area-${area.id}`} className="mb-4 break-inside-avoid rounded-lg border border-border bg-surface p-4">
          <h3 id={`area-${area.id}`} className="mb-2 text-xs font-semibold uppercase tracking-wide text-text-muted">
            {tx(area.label)}
          </h3>
          <ul className="space-y-0.5">
            {model.pages
              .filter((page) => page.area === area.id)
              .map((page) => (
                <PageLink key={page.path} page={page} summary={summaries.get(page.path)} />
              ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

function PageLink({ page, summary }: { page: SettingsPageMeta; summary?: string }) {
  const tx = useTx();
  const Icon = PAGE_ICONS[page.path];
  return (
    <li>
      <Link to={`/settings/${page.path}`} className="group flex items-center gap-3 rounded-md px-2 py-2 hover:bg-surface-2">
        {Icon ? <Icon className="h-4 w-4 shrink-0 text-text-muted group-hover:text-accent" aria-hidden="true" /> : null}
        <span className="min-w-0 flex-1 truncate text-sm font-medium text-text-primary">{tx(page.label)}</span>
        {summary ? <span className="shrink-0 text-xs text-text-muted">{summary}</span> : null}
      </Link>
    </li>
  );
}

/** One short status per page; pages with nothing worth saying get none. */
function pageSummaries(
  model: SettingsModel,
  values: Parameters<typeof connectionStatus>[1],
  family: FamilyAccount[] | undefined,
  tx: (en: string) => string,
) {
  const catalog = Object.fromEntries(model.entries.map((entry) => [entry.key, entry]));
  const out = new Map<string, string>();
  for (const page of model.pages) {
    if (page.path === "status") continue;
    if (page.path === "family") {
      if (Array.isArray(family)) out.set(page.path, fill(tx(family.length === 1 ? "{n} account" : "{n} accounts"), { n: family.length }));
      continue;
    }
    const connections = model.connectionsForGroup(page.group);
    if (connections.length) {
      const states = connections.map((connection) => connectionStatus(connection, values, catalog).state);
      const connected = states.filter((state) => state === "working" || state === "untested").length;
      const failing = states.filter((state) => state === "failing").length;
      const count = fill(tx("{n} of {total} connected"), { n: connected, total: connections.length });
      out.set(page.path, failing ? `${count} · ${fill(tx("{n} failing"), { n: failing })}` : count);
      continue;
    }
    const entries = model.entriesForGroup(page.group).filter((entry) => !entry.sensitive);
    const changed = entries.filter((entry) => differsFromDefault(entry, values?.settings?.[entry.key] ?? entry.default)).length;
    if (changed) out.set(page.path, fill(tx("{n} changed"), { n: changed }));
  }
  return out;
}
