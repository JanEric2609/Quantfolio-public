import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Eye, TrendingUp } from "lucide-react";
import { toast } from "sonner";
import { api, type WatchlistItem } from "../../lib/api";
import { Button } from "../ui/button";
import { cn } from "../../lib/utils";
import { useTx, fill } from "../../lib/pageText";

/** Watchlist horizon tag for a discovery horizon in months. */
export function horizonTag(months: number | null | undefined): "short" | "mid" | "long" {
  if (months == null) return "mid";
  if (months <= 3) return "short";
  if (months <= 12) return "mid";
  return "long";
}

/** An ETF, bond or other fund (its page says "Open fund", not "Open stock"). */
export function isFundType(type: unknown): boolean {
  return typeof type === "string" && ["etf", "bond", "money_market", "fund", "etc"].includes(type.toLowerCase());
}

/**
 * What to do with a dossier besides reading it: put the symbol on the watchlist
 * (existing `/api/portfolio/watchlist`) or open its stock page. There is no
 * dismiss endpoint for dossiers/candidates in the API, so none is offered here.
 */
export function DossierActions({
  symbol,
  name,
  horizonMonths,
  kind = "stock",
  className,
}: {
  symbol: string;
  name?: string | null;
  horizonMonths?: number | null;
  kind?: "stock" | "fund";
  className?: string;
}) {
  const tx = useTx();
  const queryClient = useQueryClient();
  // Same key as the Research → Watchlist page, so both share one cached list.
  const watchlist = useQuery({ queryKey: ["watchlist"], queryFn: () => api<WatchlistItem[]>("/api/portfolio/watchlist") });
  const ticker = symbol.toUpperCase();
  const watched = (Array.isArray(watchlist.data) ? watchlist.data : []).some((item) => item.ticker?.toUpperCase() === ticker);

  const watch = useMutation({
    mutationFn: () =>
      api<WatchlistItem>("/api/portfolio/watchlist", {
        method: "POST",
        body: JSON.stringify({
          ticker,
          name: name && name !== symbol ? name : ticker,
          horizon_tag: horizonTag(horizonMonths),
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["watchlist"] });
      toast.success(fill(tx("{ticker} added to your watchlist"), { ticker }));
    },
    onError: (error: Error) => toast.error(error.message),
  });

  return (
    <div
      className={cn("flex flex-wrap items-center gap-2", className)}
      // Shortlist cards are clickable as a whole; these controls must not also open the dossier.
      onClick={(event) => event.stopPropagation()}
    >
      <Button
        type="button"
        variant="outline"
        size="sm"
        disabled={watched || watch.isPending || watchlist.isLoading}
        aria-label={watched ? fill(tx("Watching {ticker}"), { ticker }) : fill(tx("Watch {ticker}"), { ticker })}
        onClick={() => watch.mutate()}
      >
        {watched ? <Check className="mr-1.5 h-4 w-4" aria-hidden /> : <Eye className="mr-1.5 h-4 w-4" aria-hidden />}
        {watched ? tx("Watching") : tx("Watch")}
      </Button>
      <Button asChild variant="outline" size="sm">
        <Link to={`/research/stocks/${encodeURIComponent(ticker)}`} aria-label={fill(tx("Open {kind} {ticker}"), { kind, ticker })}>
          <TrendingUp className="mr-1.5 h-4 w-4" aria-hidden />
          {tx("Open")}{" "}{kind}
        </Link>
      </Button>
    </div>
  );
}
