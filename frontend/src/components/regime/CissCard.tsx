import { useQuery } from "@tanstack/react-query";
import { getCiss } from "../../lib/api";
import { formatNumber } from "../../lib/format";

const WORD = { calm: "Calm", raised: "Raised", high: "High" } as const;

/** The ECB's euro-area stress index next to the jump model's state. Descriptive only: nothing trades on it. */
export function CissCard() {
  const { data, isError, isLoading } = useQuery({ queryKey: ["ciss"], queryFn: getCiss, retry: false, staleTime: 60 * 60 * 1000 });
  if (isLoading) return null;
  if (isError || !data || !data.available || data.value == null || data.percentile == null || !data.level) {
    return (
      <section data-testid="ciss-card" className="rounded-md bg-surface p-3 text-sm text-text-secondary">
        Euro-area stress (ECB CISS): {data?.reason ?? "not available right now."}
      </section>
    );
  }
  const change = data.change_20d;
  return (
    <section data-testid="ciss-card" className="rounded-md bg-surface p-3 text-sm text-text-secondary">
      <p>
        <span className="font-semibold text-text-primary">Euro-area stress (ECB CISS): {WORD[data.level]}</span>{" "}
        <span className="font-mono tabular-nums">{formatNumber(data.value, { digits: 3 })}</span>
        {" "}on {data.as_of}, at or above {Math.round(data.percentile * 100)} % of the last {data.window_days} days
        {change != null ? `; ${change >= 0 ? "up" : "down"} ${formatNumber(Math.abs(change), { digits: 3 })} in 20 days` : ""}.
      </p>
      <p className="text-xs text-text-muted">A second opinion next to the jump model. A monitor only: nothing in the app acts on it.</p>
    </section>
  );
}
