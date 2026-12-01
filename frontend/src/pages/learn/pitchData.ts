import { Banknote, FlaskConical, Layers, ShieldCheck, type LucideIcon } from "lucide-react";

export interface Fact { value: string; label: string }

/** Size of the codebase, rounded. Counted from the repository on 2026-12-01. */
export const FACTS: Fact[] = [
  { value: "160k", label: "lines of Python" },
  { value: "43k", label: "lines of TypeScript" },
  { value: "5,000+", label: "automated tests" },
  { value: "430", label: "API operations" },
  { value: "29", label: "written design decisions (ADRs)" },
  { value: "11", label: "enforced architecture rules" },
];

export const PITCH = {
  oneLine: "A personal portfolio and research platform that treats every investment idea as a hypothesis, and makes it earn real weight with out-of-sample evidence.",
  problem: "Most retail tools show a backtest and call it a day. Backtests are cheap to overfit, so a good-looking curve says very little.",
  answer: "Quantfolio runs every idea on paper first, against a passive MSCI World benchmark, and only moves real weight when forward results beat chance by a pre-registered rule.",
};

export interface Pillar { icon: LucideIcon; title: string; text: string }

export const PILLARS: Pillar[] = [
  { icon: Banknote, title: "One real book", text: "DKB, Scalable and Trading 212 sync read-only into one portfolio, with a German tax cockpit on top." },
  { icon: FlaskConical, title: "Paper before capital", text: "Advisor, LLM portfolio, derivatives desk and algo cells all trade with fake money, each judged against the same benchmark." },
  { icon: ShieldCheck, title: "Evidence gates", text: "Walk-forward tests, deflated Sharpe, e-processes and a trial ledger decide what is allowed to matter." },
  { icon: Layers, title: "Layered code", text: "Four layers with import rules checked in CI, and one owner for every calculation." },
];

export const CV_BULLETS = [
  "Built a full-stack portfolio and quant research platform (FastAPI, SQLAlchemy, React, TypeScript) with about 160k lines of Python and 5,000+ tests.",
  "Designed a four-layer architecture enforced by 11 import-linter contracts and an import-cycle ledger; one calculation has one owner module.",
  "Implemented an evidence pipeline: purged walk-forward validation, Newey-West and Harvey-Liu-Zhu thresholds, deflated Sharpe, CSCV/PBO and anytime-valid e-processes.",
  "Ran strategies as paper books against an MSCI World benchmark, with promotion by a paired Diebold-Mariano test and a staged capital ladder.",
  "Integrated brokers read-only (DKB FinTS, Scalable, Trading 212) and Interactive Brokers paper trading behind code-level safety limits.",
  "Built a German tax estimator (Vorabpauschale, Teilfreistellung, Guenstigerpruefung) that labels every output as an estimate.",
];

export interface QA { q: string; a: string }

export const INTERVIEW: QA[] = [
  { q: "What is Quantfolio in one minute?", a: "A personal investing platform I built end to end. It syncs my real accounts read-only, runs strategies on paper, and promotes an idea to real weight only after forward evidence beats chance. The point is honest measurement, not a clever signal." },
  { q: "Why not just trust a backtest?", a: "Search over many ideas guarantees some look good by luck. So I count every trial per family, use purged walk-forward splits, deflate the Sharpe for the number of trials, and require a Newey-West t of at least 3 (Harvey, Liu and Zhu) before anything graduates." },
  { q: "What is an e-process and why use one?", a: "A running evidence score that stays valid however often you look at it. A plain p-value breaks if you peek every day; an e-value does not. I track skill and harm separately for each candidate, and capital moves one rung at a time on those." },
  { q: "How did you structure the code?", a: "Four layers: foundation, lab, decision, interface. Each may import only the ones below. Eleven import-linter contracts enforce that in CI, plus a golden ledger so cycles can only shrink. Cross-context imports go through package roots." },
  { q: "Where does shared maths live?", a: "One owner per calculation: returns metrics and drawdown in quant_metrics, indicators in technical, fees and spreads in broker_fees. A CI script fails on a second copy of a kernel, so the backtest and the live desk cannot drift apart." },
  { q: "What do the results actually say?", a: "No edge yet, and the system says so. As of 29 Nov 2026 the paper desk had 32 closed trades, all small losses, the advisor's Sharpe was negative, and nine ML runs were rejected by the gate. That is the gate working. One week is also too little to call anything bad." },
  { q: "How do you keep it safe with real money?", a: "Brokers are read-only by construction: the clients only build allow-listed GET requests. Derivatives are paper-only with limits as code constants, not settings. IBKR is paper-account-only with a ledger row written before any send, and tests fail if an order API name appears elsewhere." },
  { q: "Why a local LLM?", a: "Privacy and cost. It rates news and writes dossiers on my own server (Qwen 9B). It never decides a trade: the LLM output is text, the gates are numbers." },
  { q: "What was hardest?", a: "Data quality and leakage. Point-in-time joins, listing currencies, missing bars and survivorship all silently flatter results. Most of the work was making measurement trustworthy, then fixing the data underneath it." },
  { q: "What would you do next?", a: "Wait for roughly twelve weeks of forward record on the pooled ML signal before adding models, add a cost-aware target for the monthly plan, and mirror IBKR paper fills into the paper portfolio ledger." },
];
