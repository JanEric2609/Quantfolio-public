import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { Badge } from "../components/ui/badge";
import { Card } from "../components/ui/card";
import { DeltaText } from "../components/composed/DeltaText";
import { PageHeader } from "../components/composed/PageHeader";
import { BookCurves } from "../components/paper/BookCurves";
import { getBooks, type BookCardDto } from "../lib/api";
import { formatSignedDelta } from "../lib/format";
import { useTx } from "../lib/pageText";

type Tone = BookCardDto["tone"];

const TONE_BADGE: Record<Tone, "success" | "warning" | "secondary"> = { good: "success", watch: "warning", off: "secondary" };

/** The one number a card leads with, drawn from the server's value by its kind. */
function statValue(stat: NonNullable<BookCardDto["stat"]>): ReactNode {
  if (stat.kind === "percent_delta") {
    return <DeltaText delta={formatSignedDelta(Number(stat.value), "percent", { digits: 1 })} arrow={false} />;
  }
  if (stat.kind === "percent_points") return `${stat.value} %`;
  return String(stat.value);
}

/** Every paper book looks the same: a name, a status word, one number, one line, one link. */
function BookCard({ book }: { book: BookCardDto | null }) {
  const tx = useTx();
  if (!book) return <Card className="h-32 animate-pulse p-4" aria-busy="true" />;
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
            <p className="font-mono text-2xl font-semibold tabular-nums text-text-primary">{statValue(book.stat)}</p>
          </>
        ) : null}
        {book.line && <p className="text-xs text-text-secondary">{book.line}</p>}
      </div>
      <Link to={book.to} className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline">
        {tx("Open")}{" "}<ArrowRight className="h-3 w-3" aria-hidden="true" />
      </Link>
    </Card>
  );
}

const PLACEHOLDERS = [0, 1, 2, 3, 4, 5];

/** One list of every paper book, same card each, all from the one books endpoint (roadmap C1). */
export function PaperBooksPage() {
  const tx = useTx();
  const books = useQuery({ queryKey: ["books"], queryFn: getBooks, retry: false });

  return (
    <div className="space-y-5">
      <PageHeader title={tx("Paper books")} subtitle={tx("Everything tested with fake money, in one list. None of it touches your real holdings.")} />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3" data-testid="paper-books">
        {books.isLoading && PLACEHOLDERS.map((i) => <BookCard key={i} book={null} />)}
        {books.data?.books.map((b) => <BookCard key={b.key} book={b} />)}
        {books.isError && <p className="text-sm text-text-secondary">{tx("The books could not be loaded right now.")}</p>}
      </div>
      <BookCurves />
      <p className="text-xs text-text-muted">
        {tx("Whether any of it may move real money is decided on")}{" "}<Link className="underline" to="/evidence">{tx("Evidence")}</Link>.
      </p>
    </div>
  );
}
