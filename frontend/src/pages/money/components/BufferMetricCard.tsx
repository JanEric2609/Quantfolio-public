import { useQuery } from "@tanstack/react-query";
import { api } from "../../../lib/api";
import { formatCurrency } from "../../../lib/format";
import { Metric } from "../../../components/Metric";
import { useTx, fill } from "../../../lib/pageText";

interface BufferMetric {
  buffer_amount: number;
  avg_daily_spend: number;
  buffer_days: number | null;
}

export function BufferMetricCard() {
  const tx = useTx();
  const buffer = useQuery({
    queryKey: ["budget-buffer"],
    queryFn: () => api<BufferMetric>("/api/budget/buffer"),
  });

  const days = buffer.data?.buffer_days;
  const value = days == null ? formatCurrency(buffer.data?.buffer_amount) : fill(tx("{n} days"), { n: Math.round(days) });
  const tone = days == null ? "neutral" : days < 7 ? "bad" : days < 30 ? "warn" : "good";

  return (
    <Metric
      label={tx("Buffer (days of spending ahead)")}
      value={value}
      tone={tone}
    />
  );
}
