import { type ComponentType } from "react";
import { createBrowserRouter, Navigate, type RouteObject } from "react-router-dom";
import { AppShell } from "../components/layout/AppShell";
import { LoginPage } from "../pages/LoginPage";
import { SetupWizard } from "../pages/SetupWizard";
import { RouteErrorBoundary } from "../components/composed/ErrorBoundary";
import { withStaleBuildReload } from "./staleBuild";

// CSR-only app — no server-rendered HTML to hydrate.  React Router v7 warns
// when lazy routes lack a HydrateFallback; this helper silences the warning
// by providing a null fallback for every lazy route.
const _NullFallback = () => null;

function lazyRoute(loader: () => Promise<{ default: ComponentType }>) {
  return {
    lazy: async () => ({
      Component: (await withStaleBuildReload(loader)).default,
      HydrateFallback: _NullFallback,
    }),
  };
}
function lazyNamed(loader: () => Promise<Record<string, ComponentType>>, name: string) {
  return {
    lazy: async () => ({
      Component: (await withStaleBuildReload(loader))[name],
      HydrateFallback: _NullFallback,
    }),
  };
}

export const appChildren: RouteObject[] = [
  { index: true, ...lazyNamed(() => import("../pages/HomePage"), "HomePage"), handle: { title: "Home" } },
  { path: "decide", ...lazyNamed(() => import("../pages/decide/DecidePage"), "DecidePage"), handle: { title: "Decide" } },
  {
    path: "dashboard",
    ...lazyNamed(() => import("../pages/Dashboard"), "Dashboard"),
    handle: { title: "Overview" },
  },
  { path: "portfolio", ...lazyNamed(() => import("../pages/portfolio/PortfolioLayout"), "PortfolioLayout"), handle: { title: "Portfolio" }, children: [
    { index: true, element: <Navigate to="holdings" replace /> },
    { path: "holdings", ...lazyNamed(() => import("../pages/portfolio/HoldingsTab"), "HoldingsTab"), handle: { title: "Portfolio — Holdings" } },
    { path: "accounts", ...lazyNamed(() => import("../pages/portfolio/AccountsTab"), "AccountsTab"), handle: { title: "Portfolio — Accounts" } },
    { path: "activity", ...lazyNamed(() => import("../pages/portfolio/ActivityTab"), "ActivityTab"), handle: { title: "Portfolio — Activity" } },
    { path: "performance", ...lazyNamed(() => import("../pages/portfolio/PerformanceTab"), "PerformanceTab"), handle: { title: "Portfolio — Performance" } },
    { path: "risk", ...lazyNamed(() => import("../pages/portfolio/RiskTab"), "RiskTab"), handle: { title: "Portfolio — Risk" } },
    // /portfolio/paper redirects to /paper/portfolio (Paper books): the paper book is research, not your money.
    // Trades has no tab of its own; Activity links to it.
    { path: "trades", ...lazyNamed(() => import("../pages/portfolio/TradesTab"), "TradesTab"), handle: { title: "Portfolio — Trades" } },
    { path: "drift", ...lazyNamed(() => import("../pages/portfolio/DriftTab"), "DriftTab"), handle: { title: "Portfolio — Targets & drift" } },
    { path: "analysis", ...lazyNamed(() => import("../pages/research/PortfolioReportPage"), "PortfolioReportPage"), handle: { title: "Portfolio Analysis" } },
  ] },
  { path: "watchlist", element: <Navigate to="/discover?tab=watchlist" replace /> },
  { path: "transactions", element: <Navigate to="/portfolio/activity" replace /> },
  { path: "paper", ...lazyNamed(() => import("../pages/PaperBooksPage"), "PaperBooksPage"), handle: { title: "Paper books" } },
  // The paper portfolio is one of the paper books: its page sits under /paper, the old URL redirects.
  { path: "paper/portfolio", ...lazyNamed(() => import("../pages/portfolio/PaperPortfolioTab"), "PaperPortfolioTab"), handle: { title: "Paper books — Paper portfolio", noPageHeader: true } },
  { path: "portfolio/paper", element: <Navigate to="/paper/portfolio" replace /> },
  { path: "algo", ...lazyNamed(() => import("../pages/AlgoPage"), "AlgoPage"), handle: { title: "Algo trading (research)" } },
  { path: "desk", ...lazyNamed(() => import("../pages/DeskLayout"), "DeskLayout"), handle: { title: "Derivatives desk" }, children: [
    { index: true, ...lazyNamed(() => import("../pages/DeskPage"), "DeskPage"), handle: { title: "Derivatives desk" } },
    { path: "intraday", ...lazyNamed(() => import("../pages/IntradayPage"), "IntradayPage"), handle: { title: "Derivatives desk — Intraday CFD" } },
    { path: "signals", ...lazyNamed(() => import("../pages/SignalsPage"), "SignalsPage"), handle: { title: "Derivatives desk — Signals" } },
  ] },
  { path: "tax", ...lazyRoute(() => import("../pages/tax/TaxCockpitLayout")), handle: { title: "Tax Cockpit" }, children: [
    { index: true, element: <Navigate to="overview" replace /> },
    { path: "overview", ...lazyNamed(() => import("../pages/tax/OverviewTab"), "OverviewTab"), handle: { title: "Tax Cockpit — Overview" } },
    { path: "lots", ...lazyNamed(() => import("../pages/tax/LotsTab"), "LotsTab"), handle: { title: "Tax Cockpit — Lots & events" } },
    { path: "box3", ...lazyNamed(() => import("../pages/tax/Box3Tab"), "Box3Tab"), handle: { title: "Tax Cockpit — Box 3" } },
    { path: "settings", ...lazyNamed(() => import("../pages/tax/SettingsTab"), "SettingsTab"), handle: { title: "Tax Cockpit — Settings" } },
  ] },
  { path: "research", ...lazyNamed(() => import("../pages/research/ResearchLayout"), "ResearchLayout"), handle: { title: "Research" }, children: [
    // DiscoverHubPage (mounted at /discover) is a strict superset of the old
    // research/DiscoverTab — consolidated per unified-portfolio-engine Phase 8.
    { index: true, element: <Navigate to="/discover" replace /> },
    { path: "discover", element: <Navigate to="/discover" replace /> },
    { path: "watchlist", element: <Navigate to="/discover?tab=watchlist" replace /> },
    { path: "library", ...lazyNamed(() => import("../pages/research/LibraryTab"), "LibraryTab"), handle: { title: "Watchlist — Library" } },
    { path: "generate", ...lazyNamed(() => import("../pages/research/GenerateTab"), "GenerateTab"), handle: { title: "Watchlist — Generate" } },
    { path: "paste", ...lazyNamed(() => import("../pages/research/PasteTab"), "PasteTab"), handle: { title: "Watchlist — Paste" } },
    { path: "stocks/:ticker", ...lazyNamed(() => import("../pages/research/StockDetailPage"), "StockDetailPage"), handle: { title: "Stock Detail" } },
  ] },
  { path: "research/portfolio-analysis", element: <Navigate to="/portfolio/analysis" replace /> },
  { path: "discover", ...lazyNamed(() => import("../pages/DiscoverHubPage"), "DiscoverHubPage"), handle: { title: "Discover" } },
  { path: "recommendations", element: <Navigate to="/discover?tab=shortlist" replace /> },
  { path: "pipeline", element: <Navigate to="/discover?tab=track-record" replace /> },
  { path: "alphacrafter", element: <Navigate to="/discover" replace /> },
  { path: "verification", element: <Navigate to="/trust" replace /> },
  { path: "trust", ...lazyNamed(() => import("../pages/trust/TrustLayout"), "TrustLayout"), handle: { title: "Can I trust it?" }, children: [
    { index: true, element: <Navigate to="verdict" replace /> },
    { path: "verdict", ...lazyNamed(() => import("../pages/trust/VerdictTab"), "VerdictTab"), handle: { title: "Can I trust it? — Verdict" } },
    { path: "ideas", ...lazyNamed(() => import("../pages/trust/IdeasTab"), "IdeasTab"), handle: { title: "Can I trust it? — Ideas" } },
    { path: "advisor", ...lazyNamed(() => import("../pages/trust/AdvisorTab"), "AdvisorTab"), handle: { title: "Can I trust it? — Advisor" } },
    { path: "mandates", ...lazyNamed(() => import("../pages/trust/MandatesTab"), "MandatesTab"), handle: { title: "Can I trust it? — Mandates" }, children: [
      { index: true, ...lazyNamed(() => import("../pages/mandates/AccuracyTab"), "AccuracyTab") },
    ] },
    { path: "evidence", ...lazyNamed(() => import("../pages/trust/EvidenceTab"), "EvidenceTab"), handle: { title: "Can I trust it? — Evidence" } },
    { path: "calls", ...lazyNamed(() => import("../pages/trust/CallsTab"), "CallsTab"), handle: { title: "Can I trust it? — Calls" } },
  ] },
  { path: "profile", element: <Navigate to="/settings/profile" replace /> },
  { path: "news", ...lazyNamed(() => import("../pages/news/NewsPage"), "NewsPage"), handle: { title: "News" } },
  { path: "llm-portfolio", element: <Navigate to="/advisor" replace /> },
  // Report Phase 5: the Strategy lab. A pathless layout, so every tab keeps its URL.
  { path: "lab", element: <Navigate to="/evidence" replace /> },
  { ...lazyNamed(() => import("../pages/lab/StrategyLabLayout"), "StrategyLabLayout"), children: [
    { path: "evidence", ...lazyNamed(() => import("../pages/EvidencePage"), "EvidencePage"), handle: { title: "Strategy lab — Gate record" } },
    { path: "advisor", ...lazyNamed(() => import("../pages/advisor/PaperPortfoliosHub"), "PaperPortfoliosHub"), handle: { title: "Strategy lab — LLM advisor" }, children: [
      { index: true, element: <Navigate to="loop" replace /> },
      { path: "portfolios", element: <Navigate to="/advisor/loop" replace /> },
      { path: "advisor", element: <Navigate to="/advisor/loop" replace /> },
      { path: "loop", ...lazyNamed(() => import("../pages/advisor/AdvisorLoopTab"), "AdvisorLoopTab"), handle: { title: "Advisor — Loop" } },
      { path: "evolution", ...lazyNamed(() => import("../pages/advisor/EvolutionTab"), "EvolutionTab"), handle: { title: "Advisor — Evolution" } },
      { path: "diagnostics", ...lazyNamed(() => import("../pages/advisor/DiagnosticsTab"), "DiagnosticsTab"), handle: { title: "Advisor — Diagnostics" } },
      { path: "competition", element: <Navigate to="/advisor/evolution" replace /> },
      { path: "reviews", element: <Navigate to="/advisor/evolution" replace /> },
      { path: "divergence", ...lazyNamed(() => import("../pages/advisor/DivergenceTab"), "DivergenceTab"), handle: { title: "Advisor — What would change" } },
      { path: "learnings", element: <Navigate to="/advisor/evolution" replace /> },
    ] },
    { path: "mandates", ...lazyNamed(() => import("../pages/mandates/MandatesHub"), "MandatesHub"), handle: { title: "Strategy lab — Mandates" }, children: [
      { index: true, element: <Navigate to="overview" replace /> },
      { path: "overview", ...lazyNamed(() => import("../pages/mandates/OverviewTab"), "OverviewTab"), handle: { title: "Mandates — Overview" } },
      { path: "journal", ...lazyNamed(() => import("../pages/mandates/JournalTab"), "JournalTab"), handle: { title: "Mandates — Journal" } },
      { path: "accuracy", ...lazyNamed(() => import("../pages/mandates/AccuracyTab"), "AccuracyTab"), handle: { title: "Mandates — Accuracy" } },
      { path: "divergence", ...lazyNamed(() => import("../pages/mandates/DivergenceTab"), "DivergenceTab"), handle: { title: "Mandates — Divergence" } },
    ] },
    { path: "graduation", ...lazyNamed(() => import("../pages/GraduationPage"), "GraduationPage"), handle: { title: "Strategy lab — Capital ladder" } },
  ] },
  { path: "competition", element: <Navigate to="/advisor/evolution" replace /> },
  // Learn is a page of its own under Trust in the menu, not a Strategy-lab tab (plan 2026-11-12, WP13).
  { path: "learn", ...lazyNamed(() => import("../pages/learn/LearnPage"), "LearnPage"), handle: { title: "Learn" } },
  { path: "plan", ...lazyNamed(() => import("../pages/ThisMonthPage"), "ThisMonthPage"), handle: { title: "This month" } },
  { path: "money", ...lazyNamed(() => import("../pages/money/MoneyLayout"), "MoneyLayout"), handle: { title: "Budget" }, children: [
    { index: true, element: <Navigate to="overview" replace /> },
    { path: "overview", ...lazyNamed(() => import("../pages/money/OverviewTab"), "OverviewTab"), handle: { title: "Budget \u2014 Overview" } },
    { path: "envelopes", ...lazyNamed(() => import("../pages/money/EnvelopeBudgetsTab"), "EnvelopeBudgetsTab"), handle: { title: "Budget \u2014 Envelopes" } },
    { path: "income", ...lazyNamed(() => import("../pages/money/IncomeTab"), "IncomeTab"), handle: { title: "Budget \u2014 Income" } },
    { path: "expenses", ...lazyNamed(() => import("../pages/money/ExpensesTab"), "ExpensesTab"), handle: { title: "Budget \u2014 Expenses" } },
    { path: "subscriptions", ...lazyNamed(() => import("../pages/money/SubscriptionsTab"), "SubscriptionsTab"), handle: { title: "Budget \u2014 Subscriptions" } },
    { path: "invoices", ...lazyNamed(() => import("../pages/money/InvoicesTab"), "InvoicesTab"), handle: { title: "Budget \u2014 Invoices" } },
  ] },
  // Quant Lab has no PageHeader, so the shell supplies its h1 (see useRouteMeta).
  { path: "quantlab", ...lazyNamed(() => import("../pages/quantlab/QuantLabLayout"), "QuantLabLayout"), handle: { title: "Quant Lab" }, children: [
    { index: true, element: <Navigate to="risk" replace /> },
    { path: "overview", ...lazyNamed(() => import("../pages/quantlab/views/OverviewView"), "OverviewView"), handle: { title: "Quant Lab \u2014 Overview" } },
    { path: "risk", ...lazyNamed(() => import("../pages/quantlab/views/RiskView"), "RiskView"), handle: { title: "Quant Lab \u2014 Risk" } },
    { path: "allocator", ...lazyNamed(() => import("../pages/quantlab/views/AllocatorView"), "AllocatorView"), handle: { title: "Quant Lab \u2014 Allocator" } },
    { path: "optimisation", element: <Navigate to="/quantlab/allocator" replace />, handle: { title: "Quant Lab \u2014 Allocator" } },
    { path: "scenarios", ...lazyNamed(() => import("../pages/quantlab/views/ScenariosView"), "ScenariosView"), handle: { title: "Quant Lab \u2014 Monte Carlo" } },
    { path: "correlation", element: <Navigate to="/quantlab/analysis?tab=correlation" replace />, handle: { title: "Quant Lab \u2014 Analysis" } },
    { path: "backtest", ...lazyNamed(() => import("../pages/quantlab/views/BacktestView"), "BacktestView"), handle: { title: "Quant Lab \u2014 Backtest" } },
    { path: "runs", ...lazyNamed(() => import("../pages/quantlab/views/RunsAndExperimentsView"), "RunsAndExperimentsView"), handle: { title: "Quant Lab \u2014 Runs" } },
    { path: "analysis", ...lazyNamed(() => import("../pages/quantlab/views/AnalysisView"), "AnalysisView"), handle: { title: "Quant Lab \u2014 Analysis" } },
    { path: "experiments", element: <Navigate to="/quantlab/runs?tab=experiments" replace />, handle: { title: "Quant Lab \u2014 Runs" } },
    { path: "attribution", element: <Navigate to="/quantlab/analysis?tab=attribution" replace />, handle: { title: "Quant Lab \u2014 Analysis" } },
    { path: "holdings", ...lazyNamed(() => import("../pages/quantlab/views/RealHoldingsView"), "RealHoldingsView"), handle: { title: "Quant Lab \u2014 Holdings" } },
    { path: "regime", ...lazyNamed(() => import("../pages/quantlab/views/RegimeSignalsView"), "RegimeSignalsView"), handle: { title: "Quant Lab \u2014 Regime Signals" } },
    // Goals live inside Monte Carlo as presets; the old URL keeps working.
    { path: "goals", element: <Navigate to="/quantlab/scenarios" replace />, handle: { title: "Quant Lab \u2014 Monte Carlo" } },
    { path: "research", ...lazyNamed(() => import("../pages/quantlab/views/ResearchView"), "ResearchView"), handle: { title: "Quant Lab \u2014 Research Library" } },
    { path: "llm-research", ...lazyNamed(() => import("../pages/quantlab/views/LlmResearchView"), "LlmResearchView"), handle: { title: "Quant Lab \u2014 LLM Research" } },
    { path: "intelligence", ...lazyNamed(() => import("../pages/quantlab/views/MarketIntelligenceView"), "MarketIntelligenceView"), handle: { title: "Quant Lab \u2014 Market Intelligence" } },
    { path: "factors", element: <Navigate to="/quantlab/analysis?tab=factors" replace />, handle: { title: "Quant Lab \u2014 Analysis" } },
    { path: "verification", element: <Navigate to="/trust" replace /> },
  ]},
  { path: "imports", ...lazyNamed(() => import("../pages/imports/ImportsPage"), "ImportsPage"), handle: { title: "Imports & Reconciliation" } },
  { path: "settings", ...lazyNamed(() => import("../pages/settings/SettingsLayout"), "SettingsLayout"), handle: { title: "Control Center" }, children: [
    { index: true, ...lazyNamed(() => import("../pages/settings/OverviewPage"), "OverviewPage") },
    { path: "status", ...lazyNamed(() => import("../pages/settings/StatusPage"), "StatusPage"), handle: { title: "Control Center \u2014 Status" } },
    { path: "family", ...lazyNamed(() => import("../pages/settings/FamilyAccountsPage"), "FamilyAccountsPage"), handle: { title: "Control Center \u2014 Family accounts" } },
    { path: ":page", ...lazyNamed(() => import("../pages/settings/SettingsPage"), "SettingsPage") },
  ]},
  { path: "budget", element: <Navigate to="/money/overview" replace /> },
  { path: "expenses", element: <Navigate to="/money/expenses" replace /> },
  { path: "subscriptions", element: <Navigate to="/money/subscriptions" replace /> },
  { path: "invoices", element: <Navigate to="/money/invoices" replace /> },
  { path: "reports", element: <Navigate to="/research/library" replace /> },
  { path: "quant", element: <Navigate to="/quantlab/risk" replace /> },
  { path: "quant-portfolio", element: <Navigate to="/quantlab/risk" replace /> },
  { path: "review", element: <Navigate to="/" replace /> },
  { path: "inbox", element: <Navigate to="/" replace /> },
];

// The simple interface for family accounts. Outside AppShell on purpose: it makes none of the
// owner's requests (settings, attention list, news), which a family account may not call.
const familyRoutes: RouteObject = {
  path: "/family",
  ...lazyNamed(() => import("../pages/family/FamilyShell"), "FamilyShell"),
  errorElement: <RouteErrorBoundary />,
  handle: { title: "Family" },
  children: [
    { index: true, ...lazyNamed(() => import("../pages/family/FamilyPages"), "FamilyOverview"), handle: { title: "Overview" } },
    { path: "welcome", ...lazyNamed(() => import("../pages/family/FamilyWizard"), "FamilyWizard"), handle: { title: "Welcome" } },
    { path: "holdings", ...lazyNamed(() => import("../pages/family/FamilyPages"), "FamilyHoldings"), handle: { title: "Investments" } },
    { path: "dividends", ...lazyNamed(() => import("../pages/family/FamilyPages"), "FamilyDividends"), handle: { title: "Payouts" } },
    { path: "money", ...lazyNamed(() => import("../pages/money/MoneyLayout"), "MoneyLayout"), handle: { title: "Spending" }, children: [
      { index: true, element: <Navigate to="/family/money/overview" replace /> },
      { path: "overview", ...lazyNamed(() => import("../pages/money/OverviewTab"), "OverviewTab"), handle: { title: "Spending" } },
      { path: "envelopes", ...lazyNamed(() => import("../pages/money/EnvelopeBudgetsTab"), "EnvelopeBudgetsTab"), handle: { title: "Spending" } },
      { path: "income", ...lazyNamed(() => import("../pages/money/IncomeTab"), "IncomeTab"), handle: { title: "Spending" } },
      { path: "expenses", ...lazyNamed(() => import("../pages/money/ExpensesTab"), "ExpensesTab"), handle: { title: "Spending" } },
      { path: "subscriptions", ...lazyNamed(() => import("../pages/money/SubscriptionsTab"), "SubscriptionsTab"), handle: { title: "Spending" } },
      { path: "invoices", ...lazyNamed(() => import("../pages/money/InvoicesTab"), "InvoicesTab"), handle: { title: "Spending" } },
    ] },
    { path: "performance", ...lazyNamed(() => import("../pages/family/FamilyPerformance"), "FamilyPerformance"), handle: { title: "Performance" } },
    { path: "activity", ...lazyNamed(() => import("../pages/family/FamilyActivity"), "FamilyActivity"), handle: { title: "Activity" } },
    { path: "tax", ...lazyNamed(() => import("../pages/family/FamilyTax"), "FamilyTax"), handle: { title: "Tax estimate" } },
    { path: "news", ...lazyNamed(() => import("../pages/family/FamilyReading"), "FamilyNews"), handle: { title: "News" } },
    { path: "ideas", ...lazyNamed(() => import("../pages/family/FamilyReading"), "FamilyIdeas"), handle: { title: "Ideas" } },
    { path: "watchlist", ...lazyNamed(() => import("../pages/family/FamilyPages"), "FamilyWatchlist"), handle: { title: "Watchlist" } },
    { path: "risk", ...lazyNamed(() => import("../pages/family/FamilyRisk"), "FamilyRisk"), handle: { title: "Risk" } },
    { path: "goal", ...lazyNamed(() => import("../pages/family/FamilyGoal"), "FamilyGoal"), handle: { title: "My mix" } },
    { path: "analysis", ...lazyNamed(() => import("../pages/family/FamilyAnalysis"), "FamilyAnalysis"), handle: { title: "Analysis" } },
    { path: "quantlab", ...lazyNamed(() => import("../pages/family/FamilyQuantLab"), "FamilyQuantLab"), handle: { title: "Quant Lab" }, children: [
      { index: true, element: <Navigate to="/family/quantlab/risk" replace /> },
      { path: "overview", ...lazyNamed(() => import("../pages/quantlab/views/OverviewView"), "OverviewView"), handle: { title: "Quant Lab \u2014 Overview" } },
      { path: "holdings", ...lazyNamed(() => import("../pages/quantlab/views/RealHoldingsView"), "RealHoldingsView"), handle: { title: "Quant Lab \u2014 Holdings" } },
      { path: "analysis", ...lazyNamed(() => import("../pages/quantlab/views/AnalysisView"), "AnalysisView"), handle: { title: "Quant Lab \u2014 Analysis" } },
      { path: "runs", ...lazyNamed(() => import("../pages/quantlab/views/RunsAndExperimentsView"), "RunsAndExperimentsView"), handle: { title: "Quant Lab \u2014 Runs" } },
      { path: "intelligence", ...lazyNamed(() => import("../pages/quantlab/views/MarketIntelligenceView"), "MarketIntelligenceView"), handle: { title: "Quant Lab \u2014 Market Intelligence" } },
      { path: "risk", ...lazyNamed(() => import("../pages/quantlab/views/RiskView"), "RiskView"), handle: { title: "Quant Lab \u2014 Risk" } },
      { path: "allocator", ...lazyNamed(() => import("../pages/quantlab/views/AllocatorView"), "AllocatorView"), handle: { title: "Quant Lab \u2014 Allocator" } },
      { path: "scenarios", ...lazyNamed(() => import("../pages/quantlab/views/ScenariosView"), "ScenariosView"), handle: { title: "Quant Lab \u2014 Monte Carlo" } },
      { path: "backtest", ...lazyNamed(() => import("../pages/quantlab/views/BacktestView"), "BacktestView"), handle: { title: "Quant Lab \u2014 Backtest" } },
      { path: "regime", ...lazyNamed(() => import("../pages/quantlab/views/RegimeSignalsView"), "RegimeSignalsView"), handle: { title: "Quant Lab \u2014 Regime Signals" } },
    ] },
    { path: "learn", ...lazyNamed(() => import("../pages/family/FamilyPages"), "FamilyLearn"), handle: { title: "Explained" } },
    { path: "settings", ...lazyNamed(() => import("../pages/family/FamilyPages"), "FamilySettings"), handle: { title: "Settings" } },
    { path: "help", ...lazyNamed(() => import("../pages/family/FamilyHelp"), "FamilyHelp"), handle: { title: "Help" } },
  ],
};

export const routes: RouteObject[] = [
  familyRoutes,
  { path: "/login", element: <LoginPage />, errorElement: <RouteErrorBoundary /> },
  { path: "/invite", ...lazyNamed(() => import("../pages/InvitePage"), "InvitePage"), handle: { title: "Create account", noPageHeader: true }, errorElement: <RouteErrorBoundary /> },
  { path: "/invite/:token", ...lazyNamed(() => import("../pages/InvitePage"), "InvitePage"), handle: { title: "Create account", noPageHeader: true }, errorElement: <RouteErrorBoundary /> },
  { path: "/setup", element: <SetupWizard />, errorElement: <RouteErrorBoundary /> },
  // The pathless child catches page errors inside the shell, so a crashing page
  // keeps the nav (on a phone, the only way out); the outer one covers AppShell.
  { path: "/", element: <AppShell />, errorElement: <RouteErrorBoundary />, HydrateFallback: () => null, children: [
    { errorElement: <RouteErrorBoundary />, children: appChildren },
  ] },
  { path: "*", element: <Navigate to="/" replace /> },
];

export const router = createBrowserRouter(routes, {
  future: { v7_startTransition: true },
});
