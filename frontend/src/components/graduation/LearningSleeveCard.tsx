import { useEffect, useState } from "react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { formatCurrency, formatNumber } from "../../lib/format";
import { getLearningSleeve, setLearningFillPrice, type LearningSleeve } from "../../lib/api";
import { Table } from "../ui/table";
import { useTx, fill } from "../../lib/pageText";
import { decimal } from "../../lib/formInput";

/** The learning sleeve: what you bought, the same amounts in the world ETF, and the fills against paper prices. */
export function LearningSleeveCard() {
  const tx = useTx();
  const [data, setData] = useState<LearningSleeve | null>(null);
  const [prices, setPrices] = useState<Record<string, string>>({});
  useEffect(() => {
    getLearningSleeve().then(setData).catch(() => setData(null));
  }, []);
  if (!data || data.count_planned === 0) return null;
  const save = (id: string) => {
    const v = decimal(prices[id] ?? "");
    if (Number.isFinite(v) && v > 0) setLearningFillPrice(id, v).then(setData).catch(() => undefined);
  };
  return (
    <Card data-testid="learning-sleeve">
      <CardHeader className="pb-3">
        <CardTitle className="text-base">{tx("Learning sleeve")}</CardTitle>
        <CardDescription>{data.note}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <p>{fill(tx("{count_filled} of {count_planned} planned purchases made. Put in {invested_eur}; worth {real_value_eur} now. The same amounts in the world ETF would be worth {shadow_value_eur}."), { count_filled: data.count_filled, count_planned: data.count_planned, invested_eur: formatCurrency(data.invested_eur), real_value_eur: formatCurrency(data.real_value_eur), shadow_value_eur: formatCurrency(data.shadow_value_eur) })}</p>
        <div className="overflow-x-auto">
          <Table className="w-full text-left text-xs">
            <thead className="text-text-muted">
              <tr><th className="py-1 pr-3">{tx("Month")}</th><th className="pr-3">{tx("Pick")}</th><th className="pr-3">{tx("Amount")}</th>
                <th className="pr-3">{tx("Status")}</th><th className="pr-3">{tx("Fill vs paper")}</th><th>{tx("Real fill price")}</th></tr>
            </thead>
            <tbody>
              {data.purchases.map((p) => (
                <tr key={p.id} className="border-t border-border">
                  <td className="py-1 pr-3">{p.month.slice(0, 7)}</td>
                  <td className="pr-3">{p.ticker}</td>
                  <td className="pr-3">{formatCurrency(p.amount_eur)}</td>
                  <td className="pr-3">{p.status}</td>
                  <td className="pr-3">{p.fill_vs_paper_pct == null ? "—" : `${formatNumber(p.fill_vs_paper_pct, { digits: 2 })} %`}</td>
                  <td>
                    {p.status === "filled" ? (
                      <span className="flex items-center gap-1">
                        <input aria-label={fill(tx("Real fill price for {ticker}"), { ticker: p.ticker })} inputMode="decimal"
                          className="w-20 rounded border border-border bg-transparent px-1"
                          placeholder={p.fill_price_eur == null ? "" : `${formatNumber(p.fill_price_eur, { digits: 2 })}${p.fill_price_is_implied ? " (implied)" : ""}`}
                          value={prices[p.id] ?? ""} onChange={(e) => setPrices({ ...prices, [p.id]: e.target.value })} />
                        <button type="button" className="underline" onClick={() => save(p.id)}>{tx("Save")}</button>
                      </span>
                    ) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        </div>
      </CardContent>
    </Card>
  );
}
