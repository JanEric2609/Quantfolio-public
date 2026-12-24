import { useAccountLanguage } from "../../lib/useAccountLanguage";
import { useEffect } from "react";
import { Navigate, NavLink, Outlet, useLocation, useNavigate, useNavigationType } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { BookOpen, CircleHelp, Eye, ShieldAlert, Target, Home, LogOut, Settings, Wallet } from "lucide-react";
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
  { id: "dividends", to: "/family/dividends", key: "navDividends", icon: Wallet },
  { id: "watchlist", to: "/family/watchlist", key: "navWatchlist", icon: Eye },
  { id: "risk", to: "/family/risk", key: "navRisk", icon: ShieldAlert },
  { id: "goal", to: "/family/goal", key: "navGoal", icon: Target },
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

  return (
    <div className="min-h-dvh bg-bg text-text-primary">
      <header className="sticky top-0 z-10 border-b border-border bg-bg/95 backdrop-blur">
        <div className="mx-auto flex max-w-5xl items-center gap-2 py-3 pl-4 pr-2 sm:gap-4 sm:pr-4">
          {/* On a narrow phone the name breaks into two lines, so that the buttons never leave the screen. */}
          <span className="min-w-0 font-display text-base font-semibold leading-tight sm:whitespace-nowrap sm:text-lg">{t("appName")}</span>
          <nav aria-label={tx("Main")} className="hidden flex-1 gap-1 md:flex">
            {shown.map((n) => (
              <NavLink
                key={n.id}
                to={n.to}
                end={n.to === "/family"}
                className={({ isActive }) =>
                  cn("rounded-md px-3 py-2 text-base", isActive ? "bg-surface-2 font-medium" : "text-text-secondary hover:text-text-primary")
                }
              >
                {t(n.key)}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex shrink-0 items-center sm:gap-1">
            <button
              type="button"
              className="mr-1 inline-flex min-h-11 min-w-11 items-center justify-center rounded-md border border-border px-2 text-base sm:mr-0 sm:px-3"
              aria-label={t("language")}
              onClick={() => void save({ language: lang === "de" ? "en" : "de" })}
            >
              {lang === "de" ? "EN" : "DE"}
            </button>
            <button
              type="button"
              className="mr-1 inline-flex min-h-11 min-w-11 items-center justify-center rounded-md border border-border px-2 text-base sm:mr-0 sm:px-3 font-semibold"
              aria-label={t("textSize")}
              aria-pressed={textSize === "large"}
              onClick={() => setTextSize(textSize === "large" ? "normal" : "large")}
            >
              A+
            </button>
            {onboarded && (
              <>
                <NavLink to="/family/help" aria-label={t("helpTitle")} className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-md text-text-secondary hover:text-text-primary">
                  <CircleHelp className="h-5 w-5" aria-hidden="true" />
                </NavLink>
                <NavLink to="/family/settings" aria-label={t("navSettings")} className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-md text-text-secondary hover:text-text-primary">
                  <Settings className="h-5 w-5" />
                </NavLink>
              </>
            )}
            <button type="button" aria-label={t("logout")} onClick={() => void logout()} className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-md text-text-secondary hover:text-text-primary">
              <LogOut className="h-5 w-5" />
            </button>
          </div>
        </div>
        <nav aria-label={tx("Main (mobile)")} className={cn("flex flex-wrap gap-1 px-4 md:hidden", shown.length > 0 && "pb-2")}>
          {shown.map((n) => (
            <NavLink
              key={n.id}
              to={n.to}
              end={n.to === "/family"}
              className={({ isActive }) => cn("inline-flex min-h-11 items-center whitespace-nowrap rounded-md px-4 text-base", isActive ? "bg-surface-2 font-medium" : "text-text-secondary")}
            >
              {t(n.key)}
            </NavLink>
          ))}
        </nav>
      </header>
      {/* Only on the first page: it is large and would push every other page down. */}
      {onboarded && pathname === "/family" && <div className="px-4"><PasskeyOffer /></div>}
      {/* The explanation buttons in card titles get a finger-sized tap area without moving the layout. */}
      <main className="mx-auto max-w-5xl space-y-6 px-4 py-6 text-base [&_h2_button]:relative [&_h2_button]:after:absolute [&_h2_button]:after:-inset-3 [&_h2_button]:after:content-['']">
        <Outlet />
      </main>
    </div>
  );
}
