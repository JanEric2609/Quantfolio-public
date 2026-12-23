import { useQuery } from "@tanstack/react-query";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { Skeleton } from "../ui/skeleton";
import { getIngredientAttribution } from "../../lib/api";
import { formatNumber } from "../../lib/format";
import { Table } from "../ui/table";
import { useTx, fill } from "../../lib/pageText";

function cell(value: number | null, digits = 2): string {
  return value == null ? "—" : formatNumber(value, { digits });
}

export function IngredientAttributionCard() {
  const tx = useTx();
  const { data, isLoading, error } = useQuery({
    queryKey: ["ingredient-attribution"],
    queryFn: getIngredientAttribution,
  });

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{tx("Ranking ingredients on live data")}</CardTitle>
        <CardDescription>
          {tx("Per-ingredient rank IC from the shadow ledger against resolved forward excess returns (21 trading days). Information only — it feeds no score and changes no gate. Correlated stocks count as fewer independent voices than the names suggest.")}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <Skeleton className="h-40 w-full" />
        ) : error ? (
          <p className="text-sm text-danger">{tx("Failed to load ingredient attribution.")}</p>
        ) : !data || data.n_runs === 0 ? (
          <p className="text-sm text-text-secondary">
            {tx("No resolved ranking cohorts yet — this table fills in once Discover runs resolve.")}
          </p>
        ) : (
          <div className="space-y-2">
            <p className="text-xs text-text-secondary">
              {data.n_runs}{" "}{tx("runs ·")}{" "}{data.n_stocks} stocks
              {data.effective_n_stocks != null && (
                <>{" "}{fill(tx("· {effective_n_stocks} effective independent voices"), { effective_n_stocks: formatNumber(data.effective_n_stocks, { digits: 0 }) })}</>
              )}
              {data.rho_bar != null && <>{" "}{fill(tx("· mean pairwise correlation {rho_bar}"), { rho_bar: formatNumber(data.rho_bar, { digits: 2 }) })}</>}
              .
            </p>
            <div className="overflow-x-auto"><Table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left text-xs text-text-secondary">
                  <th className="py-1 pr-3 font-medium">{tx("Ingredient")}</th>
                  <th className="py-1 pr-3 text-right font-medium">{tx("Runs")}</th>
                  <th className="py-1 pr-3 text-right font-medium">{tx("Mean IC")}</th>
                  <th className="py-1 pr-3 text-right font-medium">NW t</th>
                  <th className="py-1 text-right font-medium">p (Holm)</th>
                </tr>
              </thead>
              <tbody>
                {data.ingredients.map((row) => (
                  <tr key={row.signal} className="border-b border-border align-top last:border-0">
                    <td className="py-2 pr-3 font-medium text-text-primary">{row.signal}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{row.n_runs}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{cell(row.mean_ic, 3)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{cell(row.t_stat)}</td>
                    <td className="py-2 text-right tabular-nums">{cell(row.p_holm, 3)}</td>
                  </tr>
                ))}
              </tbody>
            </Table></div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
