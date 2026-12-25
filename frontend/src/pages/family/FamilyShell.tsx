import { useAccountLanguage } from "../../lib/useAccountLanguage";
import { useEffect, useState } from "react";
import { Navigate, NavLink, Outlet, useLocation, useNavigate, useNavigationType } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { BookOpen, CircleHelp, Eye, FlaskConical, LineChart, Menu, Receipt, ShieldAlert, ArrowLeftRight, Landmark, Lightbulb, Newspaper, Target, TrendingUp, Home, Coins, LogOut, Settings, Wallet } from "lucide-react";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "../../components/ui/sheet";
import { api } from "../../lib/api";
import { clearApiCache } from "../../lib/pwa";
import { useMe, useSavePreferences, useT, type TextKey } from "../../lib/i18n";
import { PasskeyOffer } from "./PasskeyOffer";
import { cn } from "../../lib/utils";
import { useUiStore } from "../../lib/store";
import { useTx } from "../../lib/pageText";

const NAV: { id: string; to: string; key: TextKey; icon: typeof Home }[] = [
  { id: "overview", to: "/family", key: "navOverview", icon: Home },
  { id: "holdings", to: "/family/holdings", key: "navHoldings", icon: Wallet },
  { id: "dividends", to: "/family/dividends", key: "navDividends", icon: Coins },
  { id: "spending", to: "/family/money", key: "navSpending", icon: Receipt },
  { id: "performance", to: "/family/performance", key: "navPerformance", icon: TrendingUp },
  { id: "activity", to: "/family/activity", key: "navActivity", icon: ArrowLeftRight },
  { id: "tax", to: "/family/tax", key: "navTax", icon: Landmark },
  { id: "news", to: "/family/news", key: "navNews", icon: Newspaper },
  { id: "ideas", to: "/family/ideas", key: "navIdeas", icon: Lightbulb },
  { id: "watchlist", to: "/family/watchlist", key: "navWatchlist", icon: Eye },
  { id: "risk", to: "/family/risk", key: "navRisk", icon: ShieldAlert },
  { id: "goal", to: "/family/goal", key: "navGoal", icon: Target },
  { id: "analysis", to: "/family/analysis", key: "navAnalysis", icon: LineChart },
  // Quant Lab goes with the Analysis section.
  { id: "analysis", to: "/family/quantlab", key: "navQuantLab", icon: FlaskConical },
  { id: "learn", to: "/family/learn", key: "navLearn", icon: BookOpen },
];

/** Simple interface for family accounts: few sections, big text, German or English. */
export function FamilyShell() {
  const tx = useTx();
  const { data, isLoading, isError } = useMe();
  const { t, lang } = useT();
  const save = useSavePreferences();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { pathname } = useLocation();
  const goingBack = useNavigationType() === "POP";
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => setMenuOpen(false), [pathname]);
  // A new section starts at its top; the browser itself returns to the old place on "back".
  useEffect(() => {
    if (!goingBack) window.scrollTo(0, 0);
  }, [pathname, goingBack]);

  const level = data?.preferences.knowledge_level;
  const setLevel = useUiStore((s) => s.setLevel);
  useAccountLanguage(data?.role === "family" ? data.preferences : undefined);
  const textSize = useUiStore((s) => s.textSize);
  const setTextSize = useUiStore((s) => s.setTextSize);
  useEffect(() => {
    if (level) setLevel(level);
  }, [level, setLevel]);

  useEffect(() => {
    document.title = t("appName");
  }, [t]);

  if (isLoading) return <div className="flex min-h-dvh items-center justify-center text-text-secondary">{t("loading")}</div>;
  if (isError || !data) return <Navigate to="/login" replace />;
  // The owner has the full interface; only family accounts live here.
  if (data.role !== "family") return <Navigate to="/" replace />;
  if (!data.preferences.onboarded && pathname !== "/family/welcome") return <Navigate to="/family/welcome" replace />;

  // Before set-up is finished every link would only lead back to it, so none is shown.
  const onboarded = data.preferences.onboarded;
  const shown = onboarded ? NAV.filter((n) => data.preferences.sections.includes(n.id)) : [];
  const logout = async () => {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch {
      /* the cookie is cleared on the next 401 anyway */
    }
    await clearApiCache();
    queryClient.clear();
    navigate("/login", { replace: true });
  };

  const current = (n: (typeof NAV)[number]) => (n.to === "/family" ? pathname === n.to : pathname.startsWith(n.to));
  const link = (n: { to: string; key: TextKey; icon: typeof Home }) => (
    <li key={n.to}>
      <NavLink
        to={n.to}
        end={n.to === "/family"}
        className={({ isActive }) =>
          cn(
            "flex min-h-11 items-center gap-2 rounded-full px-3.5 py-2 text-base font-medium",
            isActive ? "bg-accent/15 text-accent" : "text-text-secondary hover:bg-surface-2 hover:text-text-primary",
          )
        }
      >
        <n.icon size={18} aria-hidden="true" />
        <span className="min-w-0 truncate">{t(n.key)}</span>
      </NavLink>
    </li>
  );
  const extras: { to: string; key: TextKey; icon: typeof Home }[] = [
    { to: "/family/settings", key: "navSettings", icon: Settings },
    { to: "/family/help", key: "helpTitle", icon: CircleHelp },
  ];
  // The same body in the sidebar (wide screens) and in the "More" sheet, as in the owner's app.
  const menu = (
    <div className="flex h-full min-h-0 flex-1 flex-col">
      <div className="flex h-14 shrink-0 items-center px-6 font-display text-lg font-semibold">{t("appName")}</div>
      <nav aria-label={tx("Primary")} className="flex-1 overflow-y-auto px-3 py-3">
        <ul className="space-y-0.5">{shown.map(link)}</ul>
      </nav>
      {onboarded && <ul className="shrink-0 space-y-0.5 px-3 py-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">{extras.map(link)}</ul>}
    </div>
  );
  const tabs = shown.slice(0, 4);
  const inTabs = tabs.some(current);
  const tabClass = "flex min-h-12 w-full flex-col items-center justify-center gap-0.5 px-1 py-1.5";

  return (
    <div className="grid min-h-dvh grid-cols-1 bg-bg text-text-primary lg:grid-cols-[260px_1fr]">
      <aside className="hidden w-[260px] flex-col bg-bg lg:sticky lg:top-0 lg:flex lg:h-dvh lg:self-start">{menu}</aside>
      <div className="flex min-w-0 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-2 bg-bg/85 pl-[max(1rem,env(safe-area-inset-left))] pr-[max(0.5rem,env(safe-area-inset-right))] backdrop-blur">
          {/* On a narrow phone the name breaks into two lines, so that the buttons never leave the screen. */}
          <span className="min-w-0 font-display text-base font-semibold leading-tight lg:hidden">{t("appName")}</span>
          <div className="ml-auto flex shrink-0 items-center gap-1">
            <button
              type="button"
              className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-full bg-surface-2 px-3 text-sm font-medium text-text-secondary hover:text-text-primary"
              aria-label={t("language")}
              onClick={() => void save({ language: lang === "de" ? "en" : "de" })}
            >
              {lang === "de" ? "EN" : "DE"}
            </button>
            <button
              type="button"
              className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-full bg-surface-2 px-3 text-sm font-semibold text-text-secondary hover:text-text-primary"
              aria-label={t("textSize")}
              aria-pressed={textSize === "large"}
              onClick={() => setTextSize(textSize === "large" ? "normal" : "large")}
            >
              A+
            </button>
            <button type="button" aria-label={t("logout")} onClick={() => void logout()} className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-md text-text-secondary hover:bg-surface-2 hover:text-text-primary">
              <LogOut className="h-5 w-5" />
            </button>
          </div>
        </header>
        {/* Only on the first page: it is large and would push every other page down. */}
        {onboarded && pathname === "/family" && <div className="px-4 lg:px-6"><PasskeyOffer /></div>}
        {/* The explanation buttons in card titles get a finger-sized tap area without moving the layout. */}
        <main className="w-full max-w-6xl flex-1 space-y-6 overflow-x-clip p-4 pb-[calc(5rem+env(safe-area-inset-bottom))] text-base lg:p-6 [&_h2_button]:relative [&_h2_button]:after:absolute [&_h2_button]:after:-inset-3 [&_h2_button]:after:content-[''] [&_dt_button]:relative [&_dt_button]:after:absolute [&_dt_button]:after:-inset-3 [&_dt_button]:after:content-['']">
          <Outlet />
        </main>
      </div>
      {onboarded && (
        <nav aria-label={tx("Quick navigation")} className="fixed inset-x-0 bottom-0 z-40 border-t border-border bg-surface pb-[env(safe-area-inset-bottom)] lg:hidden">
          <ul className="grid auto-cols-fr grid-flow-col">
            {tabs.map((n) => (
              <li key={n.to}>
                <NavLink to={n.to} end={n.to === "/family"} className={({ isActive }) => cn(tabClass, isActive ? "text-accent" : "text-text-secondary")}>
                  <n.icon className="h-5 w-5" aria-hidden="true" />
                  <span className="max-w-full truncate text-[11px] font-medium leading-tight">{t(n.key)}</span>
                </NavLink>
              </li>
            ))}
            <li>
              <button type="button" onClick={() => setMenuOpen(true)} aria-haspopup="dialog" aria-expanded={menuOpen} className={cn(tabClass, menuOpen || !inTabs ? "text-accent" : "text-text-secondary")}>
                <Menu className="h-5 w-5" aria-hidden="true" />
                <span className="text-[11px] font-medium leading-tight">{tx("More")}</span>
              </button>
            </li>
          </ul>
        </nav>
      )}
      <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
        <SheetContent side="left" className="w-[260px] p-0">
          <SheetTitle className="sr-only">{tx("Menu")}</SheetTitle>
          <SheetDescription className="sr-only">{tx("All pages and settings")}</SheetDescription>
          {menu}
        </SheetContent>
      </Sheet>
    </div>
  );
}
