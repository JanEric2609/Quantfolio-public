import { Link, useLocation } from "react-router-dom";
import { cn } from "../../lib/utils";
import { isEntryActive, isResearchToolPath, sidebarGroups, type RouteEntry } from "../../lib/routeManifest";
import { useUiStore } from "../../lib/store";
import { groupLabel, navLabel } from "../../lib/navLabels";
import { Switch } from "../ui/switch";
import { useTx } from "../../lib/pageText";

const GROUPS = sidebarGroups();
const ADMIN_ENTRIES = GROUPS.find((g) => g.id === "admin")?.items ?? [];
const MAIN_GROUPS = GROUPS.filter((g) => g.id !== "admin");

function NavItem({ entry, pathname }: { entry: RouteEntry; pathname: string }) {
  const lang = useUiStore((s) => s.lang);
  const active = isEntryActive(entry, pathname);
  return (
    <li>
      <Link
        to={entry.to}
        aria-current={active ? "page" : undefined}
        className={cn(
          "flex min-h-11 items-center gap-2 rounded-full px-3.5 py-2 text-sm font-medium lg:min-h-0 lg:py-2",
          active
            ? "bg-accent/15 text-accent"
            : "text-text-secondary hover:bg-surface-2 hover:text-text-primary",
        )}
      >
        <entry.icon size={18} aria-hidden="true" />
        <span className="min-w-0 truncate">{navLabel(entry.id, entry.label, lang)}</span>
      </Link>
    </li>
  );
}

const GROUP_LABEL = "px-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-text-muted";

function PrimaryNav({ pathname }: { pathname: string }) {
  const tx = useTx();
  const lang = useUiStore((s) => s.lang);
  const showResearchTools = useUiStore((s) => s.showResearchTools);
  const setShowResearchTools = useUiStore((s) => s.setShowResearchTools);
  // Standing on a research tool keeps the group open: hiding the item you are
  // on would leave the nav with nothing highlighted.
  const onToolRoute = isResearchToolPath(pathname);
  const toolsOpen = showResearchTools || onToolRoute;

  return (
    <nav aria-label={tx("Primary")} className="flex-1 overflow-y-auto py-3">
      {MAIN_GROUPS.map((group) => {
        const isTools = group.id === "tools";
        const labelId = `nav-group-${group.id}`;
        return (
          <div key={group.id} className="px-3 py-2">
            {isTools ? (
              <div className="flex items-center justify-between pb-1 pr-1">
                <span id={labelId} className={cn(GROUP_LABEL, "pb-0")}>{groupLabel(group.id, group.label, lang)}</span>
                <Switch
                  aria-label={tx("Show research tools")}
                  title={onToolRoute ? tx("Open while you are in a research tool") : undefined}
                  checked={toolsOpen}
                  disabled={onToolRoute}
                  onCheckedChange={setShowResearchTools}
                />
              </div>
            ) : (
              <div id={labelId} className={GROUP_LABEL}>{groupLabel(group.id, group.label, lang)}</div>
            )}
            {(!isTools || toolsOpen) && (
              <ul aria-labelledby={labelId} className="space-y-0.5">
                {group.items.map((entry) => <NavItem key={entry.id} entry={entry} pathname={pathname} />)}
              </ul>
            )}
          </div>
        );
      })}
    </nav>
  );
}

/**
 * Wordmark, the grouped primary nav, Control Center and the regime chip.
 * The desktop sidebar and the phone's "More" sheet render the same body.
 */
export function SidebarBody() {
  const { pathname } = useLocation();
  return (
    <div className="flex h-full min-h-0 flex-1 flex-col">
      <div className="flex h-14 shrink-0 items-center px-6">
        <span className="font-display text-lg font-semibold text-text-primary">Quantfolio</span>
      </div>
      <PrimaryNav pathname={pathname} />
      <div className="shrink-0 space-y-2 px-3 py-3">
        <ul>
          {ADMIN_ENTRIES.map((entry) => <NavItem key={entry.id} entry={entry} pathname={pathname} />)}
        </ul>
        <div className="pb-[env(safe-area-inset-bottom)]" />
      </div>
    </div>
  );
}

export function Sidebar() {
  return (
    <aside className="hidden lg:sticky lg:top-0 lg:flex lg:h-dvh lg:self-start flex-col w-[260px] bg-bg">
      <SidebarBody />
    </aside>
  );
}
