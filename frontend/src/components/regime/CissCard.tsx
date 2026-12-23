import { useQuery } from "@tanstack/react-query";
import { getCiss } from "../../lib/api";
import { formatNumber } from "../../lib/format";
import { useTx, fill } from "../../lib/pageText";

const WORD = { calm: "Calm", raised: "Raised", high: "High" } as const;

/** The ECB's euro-area stress index next to the jump model's state. Descriptive only: nothing trades on it. */
export function CissCard() {
  const tx = useTx();
  const { data, isError, isLoading } = useQuery({ queryKey: ["ciss"], queryFn: getCiss, retry: false, staleTime: 60 * 60 * 1000 });
  if (isLoading) return null;
  if (isError || !data || !data.available || data.value == null || data.percentile == null || !data.level) {
    return (
      <section data-testid="ciss-card" className="rounded-md bg-surface p-3 text-sm text-text-secondary">
        {tx("Euro-area stress (ECB CISS):")}{" "}{data?.reason ?? tx("not available right now.")}
      </section>
    );
  }
  const change = data.change_20d;
  return (
    <section data-testid="ciss-card" className="rounded-md bg-surface p-3 text-sm text-text-secondary">
      <p>
        <span className="font-semibold text-text-primary">{fill(tx("Euro-area stress (ECB CISS): {n}"), { n: tx(WORD[data.level]) })}</span>{" "}
        <span className="font-mono tabular-nums">{formatNumber(data.value, { digits: 3 })}</span>
        {" "}{fill(tx("on {n}"), { n: data.as_of ?? "" })}{tx(", at or above")}{" "}{Math.round(data.percentile * 100)}{" "}{tx("% of the last")}{" "}{fill(tx("{n} days"), { n: data.window_days ?? "" })}
        {change != null ? fill(tx("; {n} {n2} in 20 days"), { n: change >= 0 ? tx("up") : tx("down"), n2: formatNumber(Math.abs(change), { digits: 3 }) }) : ""}.
      </p>
      <p className="text-xs text-text-muted">{tx("A second opinion next to the jump model. A monitor only: nothing in the app acts on it.")}</p>
    </section>
  );
}
