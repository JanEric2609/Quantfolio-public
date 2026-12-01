import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { Badge } from "../components/ui/badge";
import { Card } from "../components/ui/card";
import { DeltaText } from "../components/composed/DeltaText";
import { PageHeader } from "../components/composed/PageHeader";
import { SignalsCard } from "../components/signals/SignalsCard";
import {
  api, getAlgoOverview, getDeskStatus, getDeskScorecard, getLadderState,
  type PaperPortfolioSummary,
} from "../lib/api";
import { formatCurrency, formatNumber, formatSignedDelta } from "../lib/format";

type Tone = "good" | "watch" | "off";

interface Book {
  key: string;
  title: string;
  to: string;
  tone: Tone;
  status: string;
  /** The one number the card leads with. */
  stat?: { label: string; value: ReactNode };
  line?: string;
}

const TONE_BADGE: Record<Tone, "success" | "warning" | "secondary"> = { good: "success", watch: "warning", off: "secondary" };

/** Every paper book looks the same: a name, a status word, one number, one line, one link. */
function BookCard({ book, loading }: { book: Book | null; loading?: boolean }) {
  if (loading || !book) return <Card className="h-32 animate-pulse p-4" aria-busy="true" />;
  return (
    <Card className="flex flex-col justify-between gap-3 p-4" data-testid="paper-book">
      <div className="flex items-start justify-between gap-2">
        <Link to={book.to} className="text-sm font-semibold text-text-primary hover:text-accent">{book.title}</Link>
        <Badge variant={TONE_BADGE[book.tone]} className="text-[10px]">{book.status}</Badge>
      </div>
      <div className="min-h-[3rem]">
        {book.stat ? (
          <>
            <p className="text-[11px] uppercase tracking-wide text-text-muted">{book.stat.label}</p>
            <p className="font-mono text-2xl font-semibold tabular-nums text-text-primary">{book.stat.value}</p>
          </>
        ) : null}
        {book.line && <p className="text-xs text-text-secondary">{book.line}</p>}
      </div>
      <Link to={book.to} className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline">
        Open <ArrowRight className="h-3 w-3" aria-hidden="true" />
      </Link>
    </Card>
  );
}

const unavailable = (title: string, to: string): Book => ({ key: to, title, to, tone: "off", status: "Unavailable", line: "Could not be loaded right now." });

/** One list of every paper book, same card each, from the endpoints that already exist. */
export function PaperBooksPage() {
  const paper = useQuery({ queryKey: ["paper-portfolio"], queryFn: () => api<PaperPortfolioSummary>("/api/paper-portfolio/"), retry: false });
  const desk = useQuery({ queryKey: ["desk-status"], queryFn: getDeskStatus, retry: false });
  const score = useQuery({ queryKey: ["desk-scorecard"], queryFn: getDeskScorecard, retry: false });
  const algo = useQuery({ queryKey: ["algo-overview"], queryFn: getAlgoOverview, retry: false });
  const ladder = useQuery({ queryKey: ["ladder-state"], queryFn: getLadderState, retry: false });

  const books: { loading: boolean; book: Book | null }[] = [];

  const p = paper.data;
  books.push({
    loading: paper.isLoading,
    book: paper.isError || !p ? unavailable("Paper portfolio", "/portfolio/paper") : {
      key: "paper", title: "Paper portfolio", to: "/portfolio/paper", tone: "good", status: "Running",
      stat: { label: "Since start", value: <DeltaText delta={formatSignedDelta(p.total_return_pct, "percent", { digits: 1 })} arrow={false} /> },
      line: p.benchmark?.available && p.benchmark.excess_return_pct != null
        ? `${formatCurrency(p.total_value, { currency: p.currency })}, ${p.benchmark.excess_return_pct >= 0 ? "ahead of" : "behind"} MSCI World by ${formatNumber(Math.abs(p.benchmark.excess_return_pct) * 100, { digits: 1 })} pts`
        : `${formatCurrency(p.total_value, { currency: p.currency })}, ${p.holding_count} holdings`,
    },
  });

  const l = ladder.data;
  const llm = l?.candidates.find((c) => c.slot === "llm");
  books.push({
    loading: ladder.isLoading,
    book: ladder.isError || !l ? unavailable("LLM advisor", "/advisor") : {
      key: "llm", title: "LLM advisor", to: "/advisor", tone: llm && llm.stage > 0 ? "good" : "watch",
      status: llm?.stage_name ?? "Collecting evidence",
      stat: { label: "Real weight earned", value: l.funding?.slot === "llm" ? `${l.satellite_weight_pct} %` : "0 %" },
      line: "Daily paper decisions, scored against MSCI World.",
    },
  });

  books.push({
    loading: false,
    book: { key: "mandates", title: "Mandates", to: "/mandates", tone: "watch", status: "Comparing", line: "Rule sets side by side on paper. Not advice." },
  });

  const d = desk.data;
  const cells = score.data ? Object.keys(score.data.cells).length : null;
  books.push({
    loading: desk.isLoading,
    book: desk.isError || !d ? unavailable("Derivatives desk", "/desk") : {
      key: "desk", title: "Derivatives desk", to: "/desk",
      tone: d.halt.halted ? "off" : "good", status: d.halt.halted ? "Halted" : "Running",
      stat: { label: "Open now", value: `${d.usage_today.open_live} / ${d.usage_today.max_open_live}` },
      line: cells != null ? `${cells} paper cells collecting evidence.` : undefined,
    },
  });

  const a = algo.data;
  books.push({
    loading: algo.isLoading,
    book: algo.isError || !a ? unavailable("Algo (research)", "/algo") : {
      key: "algo", title: "Algo (research)", to: "/algo",
      tone: a.funded_candidates > 0 ? "good" : "watch", status: a.funded_candidates > 0 ? "Funded" : "Paper only",
      stat: { label: "Paper cells", value: String(a.paper_cells.length) },
      line: a.funded_candidates === 0 ? "No rule has earned real money yet." : `${a.funded_candidates} rule(s) funded.`,
    },
  });

  return (
    <div className="space-y-5">
      <PageHeader title="Paper books" subtitle="Everything tested with fake money, in one list. None of it touches your real holdings." />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3" data-testid="paper-books">
        {books.map((b, i) => <BookCard key={b.book?.key ?? i} book={b.book} loading={b.loading} />)}
      </div>
      <SignalsCard title="Latest signals from every book" />
      <p className="text-xs text-text-muted">
        Whether any of it may move real money is decided on <Link className="underline" to="/evidence">Evidence</Link>.
      </p>
    </div>
  );
}
