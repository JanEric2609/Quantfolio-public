import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { formatCurrency, formatPercent } from "../../lib/format";
import { useTx, fill } from "../../lib/pageText";

export interface PositionShare {
  held: boolean;
  name: string | null;
  value_eur: number;
  share: number;
  quantity: number;
}

/** "In your book: 4 % (1.234 €)" on an asset page, linking to the X-ray; nothing when the real book does not hold it. */
export function InBookChip({ ticker, isin }: { ticker?: string; isin?: string }) {
  const tx = useTx();
  const q = useQuery({
    queryKey: ["portfolio", "position-share", ticker ?? "", isin ?? ""],
    queryFn: () => {
      const params = new URLSearchParams();
      if (ticker) params.set("ticker", ticker);
      if (isin) params.set("isin", isin);
      return api<PositionShare>(`/api/portfolio/position-share?${params.toString()}`);
    },
    enabled: Boolean(ticker || isin),
    staleTime: 600_000,
  });
  if (!q.data?.held) return null;
  return (
    <Link
      to="/portfolio/risk"
      className="inline-flex items-center gap-1 rounded-full bg-accent/10 px-3 py-1 text-xs font-medium text-accent hover:bg-accent/15"
      data-testid="in-book-chip"
    >{fill(tx("In your book: {share} ({value_eur})"), { share: formatPercent(q.data.share, { digits: 1 }), value_eur: formatCurrency(q.data.value_eur, "EUR") })}</Link>
  );
}
