import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { api, type Holding, type WealthSummary } from "../../../lib/api";
import { formatCurrency, formatNumber, formatPercent, formatSignedDelta } from "../../../lib/format";
import { DeltaText } from "../../../components/composed/DeltaText";
import { DataTable } from "../../../components/composed/DataTable";
import { Card, CardContent } from "../../../components/ui/card";
import { Skeleton } from "../../../components/ui/skeleton";
import { Badge } from "../../../components/ui/badge";
import { Button } from "../../../components/ui/button";
import { useQuotes } from "../../../hooks/useQuotes";
import { usePriceMoves } from "../../../hooks/usePriceMoves";
import { HoldingDetailSheet } from "./HoldingDetailSheet";
import { BrokerBadge, brokerOf } from "../../../components/portfolio/BrokerFilter";
import { useTx } from "../../../lib/pageText";

// Scalable and Trading 212 both write "broker_sync", so only a synced position can name its depot.
const SYNC_SOURCES: Record<string, string | null> = { dkb_sync: "dkb", broker_sync: null };

/**
 * Where a holding sits: the depots of the synced positions with its ISIN (a
 * synced holding sums every depot), else what its own source says (nothing for
 * "broker_sync"). A hand-entered holding is "manual" even when a depot holds the same ISIN.
 */
export function heldAt(holding: Pick<Holding, "isin" | "source">, depotsByIsin: Map<string, string[]>): string[] {
  const synced = holding.source ? SYNC_SOURCES[holding.source] : undefined;
  if (synced === undefined) return ["manual"];
  return (holding.isin && depotsByIsin.get(holding.isin)) || (synced ? [synced] : []);
}

export function resolveLatestPrice(quotePrice: number | undefined, avgBuyPriceRaw: string | null): number | null {
  if (quotePrice != null) return quotePrice;
  if (avgBuyPriceRaw == null) return null;
  const parsed = Number(avgBuyPriceRaw);
  return Number.isFinite(parsed) ? parsed : null;
}

export type HoldingRow = Holding & {
  latestPrice: number | null;
  marketValue: number | null;
  // Currency the market value is actually in: the live quote's currency when a
  // quote drove the price, else the holding's own currency. No FX conversion
  // exists, so labelling a USD-quote value with the holding's EUR symbol would
  // be a silent mislabel.
  valueCurrency: string;
  quoteStale: boolean;
  dayPnlPct?: number;
  weight: number;
  heldAt: string[];
  /** Yearly fund cost in the value's currency: market value x TER; null when either is unknown. */
  costPerYear: number | null;
};

export function yearlyFundCost(marketValue: number | null, terPct: number | null | undefined): number | null {
  if (marketValue == null || terPct == null || !Number.isFinite(terPct)) return null;
  return (marketValue * terPct) / 100;
}

/**
 * Weight of each row in the book, in euros. A row's market value is in its quote currency (USD, CAD ...), so
 * summing those would overweight every CAD line by about 1.5x; the synced positions already carry a euro value
 * per ISIN, which is used when there is one. Without it a euro-quoted row falls back to its own market value and
 * a foreign one to nothing (it is left out rather than counted at the wrong rate).
 */
export function euroWeights(
  rows: { isin?: string | null; marketValue: number | null; valueCurrency: string }[],
  eurByIsin: Map<string, number>,
): number[] {
  const basis = rows.map((row) => {
    const synced = row.isin ? eurByIsin.get(row.isin) : undefined;
    if (synced != null) return synced;
    return row.valueCurrency === "EUR" && row.marketValue != null ? row.marketValue : 0;
  });
  const total = basis.reduce((sum, value) => sum + value, 0);
  return basis.map((value) => (total ? value / total : 0));
}

export function HoldingsTable({ rightSlot }: { rightSlot?: React.ReactNode }) {
  const tx = useTx();
  const [selected, setSelected] = useState<Holding | null>(null);
  const holdings = useQuery({ queryKey: ["holdings"], queryFn: () => api<Holding[]>("/api/portfolio/holdings") });
  // Shares the Overview's cache; only the depot of each synced position is read.
  const wealth = useQuery({ queryKey: ["wealth"], queryFn: () => api<WealthSummary>("/api/portfolio/wealth") });
  const quotes = useQuotes((holdings.data ?? []).map((holding) => holding.ticker));
  const moves = usePriceMoves((holdings.data ?? []).map((holding) => holding.ticker));
  const rows = useMemo(() => {
    const depotsByIsin = new Map<string, string[]>();
    for (const position of wealth.data?.positions ?? []) {
      if (!position.isin || !brokerOf(position.source)) continue;
      const depots = depotsByIsin.get(position.isin) ?? [];
      if (!depots.includes(position.source)) depots.push(position.source);
      depotsByIsin.set(position.isin, depots.sort());
    }
    const valued = (holdings.data ?? []).map((holding) => {
      const quote = holding.ticker ? quotes.data?.[holding.ticker] : undefined;
      const latestPrice = resolveLatestPrice(quote?.price, holding.avg_buy_price);
      const marketValue = latestPrice != null ? Number(holding.quantity) * latestPrice : null;
      return { ...holding, latestPrice, marketValue, valueCurrency: quote?.currency ?? holding.currency, quoteStale: quote?.stale ?? true, dayPnlPct: holding.ticker ? moves.data?.[holding.ticker]?.deltaPct : undefined, weight: 0, costPerYear: yearlyFundCost(marketValue, holding.ter_pct), heldAt: heldAt(holding, depotsByIsin) };
    });
    // Each synced position carries its euro value; summing quote-currency values would overweight USD/CAD lines.
    const eurByIsin = new Map<string, number>();
    for (const position of wealth.data?.positions ?? []) {
      if (position.isin && brokerOf(position.source)) eurByIsin.set(position.isin, (eurByIsin.get(position.isin) ?? 0) + position.current_value);
    }
    const weights = euroWeights(valued.map((row) => ({ isin: row.isin, marketValue: row.marketValue, valueCurrency: row.valueCurrency })), eurByIsin);
    return valued.map((row, i) => ({ ...row, weight: weights[i] }));
  }, [holdings.data, moves.data, quotes.data, wealth.data]);
  const columns: ColumnDef<HoldingRow>[] = [
    { accessorKey: "ticker", header: tx("Ticker"), cell: ({ row }) => <span className="font-mono">{row.original.ticker}</span> },
    { accessorKey: "name", header: tx("Name"), cell: ({ row }) => <span className="block max-w-[10rem] truncate" title={`${row.original.name ?? ""} (${row.original.asset_type})`}>{row.original.name}</span> },
    { id: "heldAt", accessorFn: (row) => row.heldAt.join(" "), header: tx("Held at"), cell: ({ row }) => <span className="inline-flex gap-1">{row.original.heldAt.map((source) => <BrokerBadge key={source} source={source} />)}</span> },
    { accessorKey: "quantity", header: tx("Quantity"), cell: ({ row }) => <span className="font-mono tabular-nums">{formatNumber(Number(row.original.quantity), { digits: 4, minDigits: 0 })}</span> },
    { accessorKey: "avg_buy_price", header: tx("Avg buy"), cell: ({ row }) => row.original.avg_buy_price != null ? formatCurrency(Number(row.original.avg_buy_price), { currency: row.original.currency }) : <span className="text-text-muted">{tx("Unknown")}</span> },
    { accessorKey: "marketValue", header: tx("Market value"), cell: ({ row }) => <span className="inline-flex items-center gap-1 font-mono">{formatCurrency(row.original.marketValue, { currency: row.original.valueCurrency })}{row.original.quoteStale && <Badge variant="warning">stale</Badge>}</span> },
    { accessorKey: "dayPnlPct", header: tx("Day P&L %"), cell: ({ row }) => row.original.dayPnlPct == null ? "—" : <DeltaText delta={formatSignedDelta(row.original.dayPnlPct, "percent")} /> },
    { accessorKey: "costPerYear", header: tx("Fund cost / yr"), cell: ({ row }) => row.original.costPerYear == null ? "—" : <span className="font-mono tabular-nums" title={`TER ${row.original.ter_pct} %`}>{formatCurrency(row.original.costPerYear, { currency: row.original.valueCurrency })}</span> },
    { accessorKey: "weight", header: tx("Weight %"), cell: ({ row }) => formatPercent(row.original.weight) },
    { accessorKey: "isin", header: "ISIN", cell: ({ row }) => <span className="font-mono text-xs text-text-secondary">{row.original.isin ?? "-"}</span> },
  ];
  // One card per holding below sm: the nine-column table would truncate every cell on a phone.
  const mobileCard = (row: HoldingRow) => (
    <span className="block space-y-1.5">
      <span className="flex items-start justify-between gap-3">
        <span className="min-w-0">
          <span className="flex items-center gap-1">
            <span className="truncate font-mono text-sm font-semibold text-text-primary">{row.ticker ?? row.isin ?? "—"}</span>
            {row.heldAt.map((source) => <BrokerBadge key={source} source={source} />)}
          </span>
          <span className="block truncate text-xs text-text-secondary">{row.name}</span>
        </span>
        <span className="shrink-0 text-right">
          <span className="block font-mono text-sm tabular-nums text-text-primary">{formatCurrency(row.marketValue, row.valueCurrency)}</span>
          {row.quoteStale && <span className="mt-0.5 inline-block rounded-full bg-warn/15 px-1.5 text-[10px] font-medium text-warn">stale</span>}
        </span>
      </span>
      <span className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-xs text-text-secondary">
        <span className="tabular-nums">
          {formatNumber(Number(row.quantity), { digits: 4, minDigits: 0 })} × {row.avg_buy_price != null ? formatCurrency(Number(row.avg_buy_price), row.currency) : tx("avg buy unknown")}
        </span>
        <span className="flex items-center gap-2 tabular-nums">
          {row.costPerYear != null && <span title={`TER ${row.ter_pct} %`}>{formatCurrency(row.costPerYear, row.valueCurrency)}{tx(" / yr")}</span>}
          <span>{formatPercent(row.weight, { digits: 1 })}</span>
          {row.dayPnlPct != null && <DeltaText delta={formatSignedDelta(row.dayPnlPct, "percent")} />}
        </span>
      </span>
    </span>
  );
  return (
    <>
      <Card><CardContent className="pt-6">
        {holdings.isLoading ? (
          <div className="space-y-3">
            {[...Array(5)].map((_, i) => <Skeleton key={i} className="h-8 w-full" />)}
          </div>
        ) : holdings.isError ? (
          <div className="flex items-center justify-between gap-3">
            <div className="text-sm text-danger">{tx("Failed to load holdings data.")}</div>
            <Button variant="outline" size="sm" onClick={() => holdings.refetch()}>{tx("Retry")}</Button>
          </div>
        ) : (
          <DataTable data={rows} columns={columns} onRowClick={(row) => setSelected(row)} mobileCard={mobileCard} enableFilter csvFilename="portfolio-holdings.csv" rightSlot={rightSlot} emptyState={tx("No manual holdings yet.")} />
        )}
      </CardContent></Card>
      <HoldingDetailSheet holding={selected} onOpenChange={(open) => !open && setSelected(null)} />
    </>
  );
}
