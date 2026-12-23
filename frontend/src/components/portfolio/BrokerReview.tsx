import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "../ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { ToggleGroup, ToggleGroupItem } from "../ui/toggle-group";
import { applyBrokerReconcile, previewBrokerReconcile, type ReconcileBroker, type ScalableDecision } from "../../lib/api";
import { formatCurrency } from "../../lib/format";
import { BROKER_SHORT } from "./BrokerFilter";
import { useTx, fill } from "../../lib/pageText";

/**
 * Synced positions at one broker that are also entered by hand. They are held
 * back until the owner decides, so nothing counts twice. Renders nothing when
 * there is nothing to decide. `enabled` is false until the broker holds positions.
 */
export function BrokerReview({ source, enabled }: { source: ReconcileBroker; enabled: boolean }) {
  const tx = useTx();
  const queryClient = useQueryClient();
  const label = BROKER_SHORT[source];
  const anchor = `${source}-review`;
  const rows = useQuery({ queryKey: [`${source}-reconcile`], queryFn: () => previewBrokerReconcile(source), enabled });
  const [choices, setChoices] = useState<Record<string, ScalableDecision>>({});
  const apply = useMutation({
    mutationFn: () => applyBrokerReconcile(source, choices),
    onSuccess: (result) => {
      toast.success(fill(tx("Replaced {replaced}, kept {kept}"), { replaced: result.replaced, kept: result.kept }));
      setChoices({});
    },
    onError: (error: Error) => toast.error(error.message),
    onSettled: () => queryClient.invalidateQueries(),
  });

  const open = (rows.data ?? []).filter((row) => row.decision !== "keep_both");
  useEffect(() => {
    if (open.length && window.location.hash === `#${anchor}`) {
      document.getElementById(anchor)?.scrollIntoView({ block: "start" });
    }
  }, [open.length, anchor]);
  if (!open.length) return null;

  const chosen = Object.keys(choices).length;
  return (
    <Card id={anchor} className="scroll-mt-20 border-warn/40">
      <CardHeader>
        <CardTitle>{fill(tx("{label} positions you also entered by hand"), { label })}</CardTitle>
        <CardDescription>
          {tx("These")}{" "}{label}{" "}{tx("positions are not counted yet, so nothing is counted twice. Choose per holding:")}
          <strong className="font-medium text-text-primary">{" "}{tx("Replace")}</strong>{" "}{tx("deletes your hand-entered row and counts the synced one;")}
          <strong className="font-medium text-text-primary">{" "}{tx("Keep both")}</strong>{" "}{tx("counts both (for example the same ETF at another broker).")}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <ul className="divide-y divide-border rounded-md border border-border">
          {open.map((row) => {
            const quantity = row.broker_quantity ?? row.scalable_quantity;
            const value = row.broker_value !== undefined ? row.broker_value : row.scalable_value;
            return (
              <li key={row.holding_id} className="flex flex-col gap-3 p-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0">
                  <div className="truncate font-medium">{row.name}</div>
                  <div className="text-xs text-text-muted">
                    <span className="font-mono">{row.isin}</span>
                    {" · "}{tx("by hand")}{" "}{row.manual_quantity} ({formatCurrency(Number(row.manual_value))})
                    {" · "}{label} {quantity}
                    {value != null ? ` (${formatCurrency(Number(value))})` : ""}
                    {row.quantity_matches ? tx(" · same quantity") : tx(" · quantities differ")}
                  </div>
                </div>
                <ToggleGroup
                  type="single"
                  value={choices[row.holding_id] ?? ""}
                  onValueChange={(next) =>
                    setChoices((current) => {
                      const updated = { ...current };
                      if (next) updated[row.holding_id] = next as ScalableDecision;
                      else delete updated[row.holding_id];
                      return updated;
                    })
                  }
                  aria-label={fill(tx("Decision for {name}"), { name: row.name })}
                >
                  <ToggleGroupItem value="replace" size="sm">{tx("Replace")}</ToggleGroupItem>
                  <ToggleGroupItem value="keep_both" size="sm">{tx("Keep both")}</ToggleGroupItem>
                </ToggleGroup>
              </li>
            );
          })}
        </ul>
        <div className="flex items-center justify-end gap-2">
          <span className="text-xs text-text-muted">{fill(tx("{n} of {total} decided"), { n: chosen, total: open.length })}</span>
          <Button type="button" onClick={() => apply.mutate()} disabled={!chosen || apply.isPending}>{fill(tx(chosen === 1 ? "Apply {n} decision" : "Apply {n} decisions"), { n: chosen || "" })}</Button>
        </div>
      </CardContent>
    </Card>
  );
}
