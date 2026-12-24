import { useSavePreferences } from "../../lib/i18n";
import { Eye, EyeOff, Search } from "lucide-react";
import { useTx } from "../../lib/pageText";
import { useUiStore } from "../../lib/store";
import { cn } from "../../lib/utils";
import { DensityToggle } from "../composed/DensityToggle";
import { NotificationCenter } from "../composed/NotificationCenter";
import { UserMenu } from "../composed/UserMenu";
import { RegimeChip } from "../regime/RegimeChip";
import { useRouteMeta } from "./useRouteMeta";

/**
 * The page's h1 belongs to its `PageHeader`, never to this bar. The bar shows
 * the route title as plain text on tablets, and on phones and desktop only for
 * pages that have no `PageHeader` of their own (on a phone it truncated to one letter).
 */
export function TopBar() {
  const { title, noPageHeader } = useRouteMeta();
  const setSearchOpen = useUiStore((s) => s.setSearchOpen);
  const privacyMode = useUiStore((s) => s.privacyMode);
  const setPrivacyMode = useUiStore((s) => s.setPrivacyMode);
  const lang = useUiStore((s) => s.lang);
  const setLang = useUiStore((s) => s.setLang);
  const tx = useTx();
  const savePreferences = useSavePreferences();
  const switchLanguage = () => {
    const next = lang === "de" ? "en" : "de";
    setLang(next);
    // Remembered on the account so every device opens in the same language.
    void savePreferences({ language: next }).catch(() => undefined);
  };

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-3 bg-bg/85 backdrop-blur pl-[max(1rem,env(safe-area-inset-left))] pr-[max(1rem,env(safe-area-inset-right))]">
      <p
        className={cn(
          "min-w-0 truncate font-display text-sm font-semibold text-text-primary lg:text-[1rem]",
          // On a narrow phone the buttons leave room for one letter only, and the h1 sits right below.
          !noPageHeader && "sr-only sm:not-sr-only sm:truncate lg:hidden",
        )}
        data-testid="topbar-title"
      >
        {title}
      </p>
      <div className="flex-1" />
      <div className="shrink-0" data-testid="topbar-regime"><RegimeChip /></div>
      <button
        type="button"
        onClick={switchLanguage}
        className="h-8 rounded-full bg-surface-2 px-3 text-sm font-medium text-text-secondary hover:text-text-primary"
        aria-label={lang === "de" ? "EN: Switch language to English" : "DE: Sprache auf Deutsch umstellen"}
      >
        {lang === "de" ? "EN" : "DE"}
      </button>
      <button
        type="button"
        onClick={() => setSearchOpen(true)}
        className="hidden lg:flex items-center gap-2 h-8 px-3 rounded-full border-0 bg-surface-2 text-sm text-text-secondary hover:text-text-primary"
        aria-keyshortcuts="Meta+K Control+K"
      >
        <Search size={14} />
        <span>{tx("Search…")}</span>
        <kbd aria-hidden="true" className="ml-2 text-[10px] font-mono px-1.5 py-0.5 rounded border border-border text-text-muted">⌘K</kbd>
      </button>
      <button
        type="button"
        onClick={() => setSearchOpen(true)}
        className="lg:hidden flex h-11 w-11 items-center justify-center rounded-md hover:bg-surface-2"
        aria-label={tx("Search")}
      >
        <Search size={18} className="text-text-secondary" />
      </button>
      <button
        type="button"
        onClick={() => setPrivacyMode(!privacyMode)}
        className="flex h-11 w-11 lg:h-8 lg:w-8 items-center justify-center rounded-md hover:bg-surface-2"
        aria-label={tx(privacyMode ? "Show amounts" : "Hide amounts")}
        aria-pressed={privacyMode}
        title={tx(privacyMode ? "Show amounts" : "Hide amounts (privacy mode)")}
        data-testid="privacy-toggle"
      >
        {privacyMode ? <EyeOff size={18} className="text-accent" /> : <Eye size={18} className="text-text-secondary" />}
      </button>
      <div className="hidden lg:block">
        <DensityToggle />
      </div>
      <NotificationCenter />
      <UserMenu />
    </header>
  );
}
