import { useQuery } from "@tanstack/react-query";
import { Badge } from "../ui/badge";
import { Card } from "../ui/card";
import { api } from "../../lib/api";
import { formatDate } from "../../lib/format";
import { useTx, fill } from "../../lib/pageText";

export interface BookCurve {
  id: string;
  name: string;
  mandate: string;
  managed_by: string;
  start: string;
  days: number;
  book_index: number | null;
  benchmark_index: number | null;
  excess_pts: number | null;
  mix_index?: number | null;
  calm_mix_index?: number | null;
  word: string;
  series: { date: string; book: number; benchmark: number | null; mix?: number | null }[];
}
export interface BooksOverview { min_days: number; books: BookCurve[]; retired_hidden?: number }

function path(values: (number | null)[], lo: number, hi: number, w: number, h: number): string {
  const span = hi - lo || 1;
  return values
    .map((v, i) => (v === null ? null : `${(i / Math.max(1, values.length - 1)) * w},${h - ((v - lo) / span) * h}`))
    .filter((p): p is string => p !== null)
    .join(" ");
}

const signed = (v: number) => `${v >= 0 ? "+" : ""}${v.toFixed(1)}`;

/** The book's value and MSCI World's, both indexed to 100 at the start of the run. */
export function CurveSpark({ series }: { series: BookCurve["series"] }) {
  const tx = useTx();
  if (series.length < 2) return <p className="py-6 text-center text-xs text-text-muted">{tx("Not enough days yet.")}</p>;
  const all = series.flatMap((s) => [s.book, s.benchmark, s.mix].filter((v): v is number => v != null));
  const lo = Math.min(...all);
  const hi = Math.max(...all);
  return (
    <svg viewBox="0 0 200 60" className="h-16 w-full" role="img" aria-label={tx("Value of the book and of MSCI World, indexed to 100")} preserveAspectRatio="none">
      <polyline fill="none" stroke="currentColor" strokeOpacity="0.35" strokeWidth="1.5" vectorEffect="non-scaling-stroke"
        points={path(series.map((s) => s.benchmark), lo, hi, 200, 60)} />
      <polyline fill="none" stroke="currentColor" strokeOpacity="0.35" strokeWidth="1.5" strokeDasharray="4 3" vectorEffect="non-scaling-stroke"
        points={path(series.map((s) => s.mix ?? null), lo, hi, 200, 60)} />
      <polyline fill="none" className="text-accent" stroke="currentColor" strokeWidth="2" vectorEffect="non-scaling-stroke"
        points={path(series.map((s) => s.book), lo, hi, 200, 60)} />
    </svg>
  );
}

/** Every paper portfolio against the same start in MSCI World. A plain word, not a verdict: evidence is on its own page. */
export function BookCurves() {
  const tx = useTx();
  const q = useQuery({ queryKey: ["paper-books-curves"], queryFn: () => api<BooksOverview>("/api/paper-portfolio/books"), retry: false });
  const books = q.data?.books ?? [];
  if (q.isLoading || books.length === 0) return null;
  return (
    <section aria-label={tx("Paper portfolios against MSCI World")} className="space-y-3">
      <h2 className="text-sm font-medium text-text-secondary">{tx("Paper portfolios against MSCI World")}</h2>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3" data-testid="book-curves">
        {books.map((b) => (
          <Card key={b.id} className="space-y-2 p-4">
            <div className="flex items-start justify-between gap-2">
              <span className="text-sm font-semibold text-text-primary">{b.name}</span>
              <Badge variant={b.word.startsWith("Ahead") ? "success" : b.word.startsWith("Behind") ? "warning" : "secondary"} className="text-[10px]">{tx(b.word)}</Badge>
            </div>
            <CurveSpark series={b.series} />
            <p className="text-xs text-text-secondary">
              {b.excess_pts === null ? tx("No benchmark yet") : fill(tx("{n}{n2} pts vs MSCI World"), { n: b.excess_pts >= 0 ? "+" : "", n2: b.excess_pts.toFixed(1) })}
              {" · "}{tx("since")} {formatDate(b.start)} ({b.days}{" "}{tx("days)")}
            </p>
            {b.book_index != null && b.mix_index != null && b.calm_mix_index != null && (
              <p className="text-[11px] text-text-muted">{fill(tx("{n} pts vs a simple mix (dashed), {n2} vs a calmer one"), { n: signed(b.book_index - b.mix_index), n2: signed(b.book_index - b.calm_mix_index) })}</p>
            )}
            {b.days < (q.data?.min_days ?? 30) && <p className="text-[11px] text-text-muted">{fill(tx("Under {n} days: too short to say anything."), { n: q.data?.min_days ?? 30 })}</p>}
          </Card>
        ))}
      </div>
      {(q.data?.retired_hidden ?? 0) > 0 && (
        <p className="text-[11px] text-text-muted">{q.data?.retired_hidden}{" "}{tx("retired book(s) are not listed; their final runs are kept in the archive.")}</p>
      )}
    </section>
  );
}
