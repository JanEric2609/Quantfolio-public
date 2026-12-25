import { useCategoryName } from "../../../lib/categoryName";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { api } from "../../../lib/api";
import { formatCurrency } from "../../../lib/format";
import { SankeyChart } from "../../../components/charts/SankeyChart";
import { Button } from "../../../components/ui/button";
import { useTx, fill } from "../../../lib/pageText";

interface SankeyResponse {
  year: number;
  total_income: number;
  total_expense: number;
  links: { source: string; target: string; value: number }[];
}

export function AnnualSankeyChart() {
  const tx = useTx();
  const catName = useCategoryName();
  const [year, setYear] = useState(() => new Date().getFullYear());

  const sankey = useQuery({
    queryKey: ["budget-sankey", year],
    queryFn: () => api<SankeyResponse>(`/api/budget/reports/sankey?year=${year}`),
  });

  // "Shop · Groceries" and "Other · Groceries": each part is translated on its own.
  const nodeName = (name: string) => name.split(" · ").map(catName).join(" · ");

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-medium text-text-secondary">{tx("Annual cash flow")}</h3>
        <div className="flex items-center gap-1">
          <Button
            variant="ghost"
            size="sm"
            className="h-11 w-11 p-0 sm:h-7 sm:w-7"
            aria-label={tx("Previous year")}
            onClick={() => setYear((y) => y - 1)}
          >
            <ChevronLeft className="h-4 w-4" />
          </Button>
          <span className="w-12 text-center text-sm tabular-nums">{year}</span>
          <Button
            variant="ghost"
            size="sm"
            className="h-11 w-11 p-0 sm:h-7 sm:w-7"
            aria-label={tx("Next year")}
            disabled={year >= new Date().getFullYear()}
            onClick={() => setYear((y) => y + 1)}
          >
            <ChevronRight className="h-4 w-4" />
          </Button>
        </div>
      </div>
      {!sankey.isLoading && sankey.data && (sankey.data.links ?? []).length === 0 && (
        <p className="text-sm text-text-muted">{fill(tx("No transactions recorded for {year} yet."), { year })}</p>
      )}
      {(sankey.isLoading || (sankey.data?.links?.length ?? 0) > 0) && (
        <SankeyChart
          links={(sankey.data?.links ?? []).map((l) => ({ ...l, source: nodeName(l.source), target: nodeName(l.target) }))}
          valueFormatter={(v) => formatCurrency(v)}
          loading={sankey.isLoading}
          error={sankey.error ? "Failed to load annual cash flow" : null}
          height={420}
          ariaLabel={fill(tx("Annual income and spending flow for {year}"), { year })}
        />
      )}
    </div>
  );
}
