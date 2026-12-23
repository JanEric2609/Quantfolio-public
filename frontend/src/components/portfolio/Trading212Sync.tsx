import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { RefreshCw, ShieldCheck } from "lucide-react";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import {
  getTrading212Pies,
  getTrading212Status,
  resetTrading212Data,
  syncTrading212,
  type Trading212State,
  type Trading212Status,
} from "../../lib/api";
import { formatCurrency, formatDateTime } from "../../lib/format";
import { BrokerReview } from "./BrokerReview";
import { fill, useTx } from "../../lib/pageText";
import { formatNumber } from "../../lib/format";
import { Table } from "../ui/table";

const STATE_BADGE: Record<Trading212State, { variant: "success" | "warning" | "danger" | "secondary"; label: string }> = {
  ready: { variant: "success", label: "synced" },
  running: { variant: "secondary", label: "syncing" },
  never_synced: { variant: "secondary", label: "not synced yet" },
  not_configured: { variant: "warning", label: "no key" },
  key_invalid: { variant: "warning", label: "key refused" },
  key_scope: { variant: "warning", label: "key lacks a permission" },
  error: { variant: "danger", label: "sync failed" },
  disabled: { variant: "secondary", label: "off" },
};

export function useTrading212Status() {
  return useQuery<Trading212Status>({ queryKey: ["trading212-status"], queryFn: getTrading212Status, staleTime: 30_000 });
}

const pct = (fraction: string | number | null | undefined, digits = 1) =>
  fraction == null || fraction === "" ? "—" : `${formatNumber((Number(fraction) * 100), { digits: digits })} %`;

/** Status badge + "Sync Trading 212". Renders nothing while the connection is off. */
export function Trading212SyncButton() {
  const tx = useTx();
  const queryClient = useQueryClient();
  const status = useTrading212Status();
  const sync = useMutation({
    mutationFn: syncTrading212,
    onSuccess: (log) => {
      if (log.state === "warning") toast.warning(log.message);
      else toast.success(log.message);
    },
    onError: (error: Error) => toast.error(error.message),
    onSettled: () => queryClient.invalidateQueries(),
  });
  const reset = useMutation({
    mutationFn: resetTrading212Data,
    onSuccess: () => toast.success(tx("Synced Trading 212 data removed. Sync again to read the new account.")),
    onError: (error: Error) => toast.error(error.message),
    onSettled: () => queryClient.invalidateQueries(),
  });
  const data = status.data;
  if (!data?.enabled) return null;
  const badge = data.stale && data.state === "ready" ? { variant: "warning" as const, label: tx("out of date") } : STATE_BADGE[data.state];
  const detail = [
    data.last_success_at ? fill(tx("Last successful sync {date}"), { date: formatDateTime(data.last_success_at) }) : tx("No successful sync yet"),
    data.message,
    tx("Read-only: Quantfolio cannot trade at Trading 212."),
  ].filter(Boolean).join(" · ");
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Badge variant={badge.variant} title={detail} aria-label={`Trading 212: ${tx(badge.label)}. ${detail}`}>
        Trading 212: {tx(badge.label)}
      </Badge>
      {data.interest_rate_measured != null && (
        <span className="text-xs text-text-secondary" title={tx("Interest on uninvested cash paid in the last 30 days, annualised over today's cash")}>
          {fill(tx("cash interest {rate} p.a. (measured)"), { rate: pct(data.interest_rate_measured, 2) })}
        </span>
      )}
      <Button
        type="button"
        variant="outline"
        onClick={() => sync.mutate()}
        disabled={sync.isPending || data.state === "running" || data.state === "not_configured"}
        title={tx("Read positions, cash, history and pies from Trading 212 (read-only)")}
      >
        <RefreshCw className={sync.isPending ? "h-4 w-4 animate-spin" : "h-4 w-4"} aria-hidden="true" />
        {tx("Sync Trading 212")}
      </Button>
      {data.error_code === "account_changed" ? (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          disabled={reset.isPending}
          onClick={() => {
            if (window.confirm("Remove the positions, cash, history, tax lots and pies synced from the old Trading 212 account? The key stays, and nothing changes at Trading 212.")) reset.mutate();
          }}
        >
          {tx("Remove synced data")}
        </Button>
      ) : null}
      {["not_configured", "key_invalid", "key_scope", "error"].includes(data.state) ? (
        <Button asChild variant="ghost" size="sm">
          <Link to="/settings/bank?connection=trading212">{tx("Fix")}</Link>
        </Button>
      ) : null}
    </div>
  );
}

/** Pies as Trading 212 last reported them. Read-only, and kept when a later read fails. */
export function Trading212Pies() {
  const tx = useTx();
  const status = useTrading212Status();
  const pies = useQuery({
    queryKey: ["trading212-pies"],
    queryFn: getTrading212Pies,
    enabled: Boolean(status.data?.enabled && status.data.pies),
  });
  if (!pies.data?.length) {
    if (pies.isLoading) return null;
    // No pie stored because the read failed: say so instead of showing nothing.
    if (!status.data?.enabled || !status.data.pies_unavailable) return null;
    return (
      <Card>
        <CardHeader>
          <CardTitle>{tx("Trading 212 pies")}</CardTitle>
          <CardDescription>
            {tx("Trading 212 did not answer the pie read, so no pies are shown. Positions in pies still count. If your API key was created without the Pies permission, create a new one with it (Orders still off).")}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Button asChild variant="outline" size="sm">
            <Link to="/settings/bank?connection=trading212">{tx("Open Trading 212 settings")}</Link>
          </Button>
        </CardContent>
      </Card>
    );
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          {tx("Trading 212 pies")}
          <ShieldCheck className="h-4 w-4 text-text-muted" aria-label={tx("Read-only")} />
        </CardTitle>
        <CardDescription>
          As of {pies.data[0].synced_at ? formatDateTime(pies.data[0].synced_at) : tx("the last sync")}{tx(". Change them in the Trading 212 app; Quantfolio only reads them.")}
          {status.data?.pies_unavailable ? tx(" The latest read failed, so these are older.") : ""}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {pies.data.map((pie) => (
          <section key={pie.id} aria-label={`Pie ${pie.name}`} className="rounded-md border border-border p-3">
            <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
              <h3 className="font-medium text-text-primary">{pie.name}</h3>
              <div className="text-sm tabular-nums">
                {pie.value != null ? formatCurrency(pie.value) : "—"}
                {pie.result != null && (
                  <span className={pie.result >= 0 ? "ml-2 text-success" : "ml-2 text-danger"}>
                    {pie.result >= 0 ? "+" : ""}{formatCurrency(pie.result)} ({pct(pie.result_pct)})
                  </span>
                )}
              </div>
            </div>
            <div className="mt-1 text-xs text-text-muted">
              {[
                pie.cash ? `${formatCurrency(pie.cash)} cash` : null,
                pie.dividend_action === "REINVEST" ? "dividends reinvested" : pie.dividend_action ? "dividends paid out" : null,
                pie.dividends_gained ? `${formatCurrency(pie.dividends_gained)} dividends so far` : null,
                pie.goal ? `goal ${formatCurrency(pie.goal)}` : null,
                pie.status ? pie.status.replace("_", " ").toLowerCase() : null,
              ].filter(Boolean).join(" · ")}
            </div>
            {pie.instruments.length > 0 && (
              <div className="mt-2 overflow-x-auto">
                <Table className="w-full text-sm">
                  <thead className="text-left text-xs text-text-secondary">
                    <tr className="border-b border-border">
                      <th className="py-1 pr-3 font-medium">{tx("Holding")}</th>
                      <th className="py-1 pr-3 text-right font-medium">{tx("Target")}</th>
                      <th className="py-1 pr-3 text-right font-medium">{tx("Actual")}</th>
                      <th className="py-1 text-right font-medium">{tx("Value")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {pie.instruments.map((inst) => (
                      <tr key={inst.t212_ticker ?? inst.isin ?? inst.name} className="border-b border-border/60">
                        <td className="py-1 pr-3">
                          <div className="truncate">{inst.name || inst.t212_ticker}</div>
                          {inst.issues.length > 0 && (
                            <div className="text-xs text-warn">{inst.issues.map((i) => i.name.replaceAll("_", " ").toLowerCase()).join(", ")}</div>
                          )}
                        </td>
                        <td className="py-1 pr-3 text-right tabular-nums">{pct(inst.expected_share)}</td>
                        <td className="py-1 pr-3 text-right tabular-nums">{pct(inst.current_share)}</td>
                        <td className="py-1 text-right tabular-nums">{inst.value != null ? formatCurrency(Number(inst.value)) : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              </div>
            )}
          </section>
        ))}
      </CardContent>
    </Card>
  );
}

/** Trading 212 positions also entered by hand (the shared review, anchored at #trading212-review). */
export function Trading212Review() {
  const status = useTrading212Status();
  return <BrokerReview source="trading212" enabled={Boolean(status.data?.positions)} />;
}
