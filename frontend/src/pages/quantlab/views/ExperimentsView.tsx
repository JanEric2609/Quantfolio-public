import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../../lib/api";
import { Input } from "../../../components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../../components/ui/tabs";
import { Button } from "../../../components/ui/button";
import { Skeleton } from "../../../components/ui/skeleton";
import { EmptyState } from "../../../components/composed/EmptyState";
import { ExperimentDetailSheet } from "../components/ExperimentDetailSheet";
import { useExperimentRun } from "../hooks/useExperimentRun";
import { useExperiments } from "../hooks/useExperiments";
import { useGraveyard } from "../hooks/useGraveyard";
import { FlaskConical, XCircle } from "lucide-react";
import { useTx, fill } from "../../../lib/pageText";

/** Start an experiment: a name, one ticker (the runner tests the first) and one of the two strategies the runner knows (POST /api/quant/experiments). */
function NewExperiment() {
  const tx = useTx();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [v, setV] = useState({ name: "", ticker: "EUNL.DE", strategy_type: "momentum", benchmark_symbol: "EUNL.DE" });
  const create = useMutation({
    mutationFn: () =>
      api("/api/quant/experiments", {
        method: "POST",
        body: JSON.stringify({
          name: v.name.trim(),
          universe: [v.ticker.trim().toUpperCase()],
          strategy_type: v.strategy_type,
          benchmark_symbol: v.benchmark_symbol.trim().toUpperCase() || null,
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["quant", "experiments"] });
      setOpen(false);
      setV({ ...v, name: "" });
      toast.success(tx("Experiment created"));
    },
    onError: (err: Error) => toast.error(fill(tx("Failed to create: {message}"), { message: err.message })),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (v.name.trim() && v.ticker.trim()) create.mutate();
  };
  if (!open) {
    return <Button size="sm" variant="outline" type="button" onClick={() => setOpen(true)}>{tx("New experiment")}</Button>;
  }
  return (
    <form onSubmit={submit} className="flex flex-wrap items-end gap-2 rounded-md border border-border p-3 text-xs" data-testid="new-experiment">
      <label className="space-y-1"><span className="block text-text-muted">{tx("Name")}</span><Input aria-label={tx("Experiment name")} value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} className="w-44" /></label>
      <label className="space-y-1"><span className="block text-text-muted">{tx("Ticker")}</span><Input aria-label={tx("Experiment ticker")} value={v.ticker} onChange={(e) => setV({ ...v, ticker: e.target.value })} className="w-32" /></label>
      <label className="space-y-1"><span className="block text-text-muted">{tx("Strategy")}</span>
        <select aria-label={tx("Experiment strategy")} className="h-9 rounded-md border border-border bg-surface px-2 text-sm" value={v.strategy_type} onChange={(e) => setV({ ...v, strategy_type: e.target.value })}>
          <option value="momentum">Momentum</option>
          <option value="buy_hold">{tx("Buy and hold")}</option>
        </select>
      </label>
      <label className="space-y-1"><span className="block text-text-muted">{tx("Benchmark")}</span><Input aria-label={tx("Experiment benchmark")} value={v.benchmark_symbol} onChange={(e) => setV({ ...v, benchmark_symbol: e.target.value })} className="w-28" /></label>
      <Button size="sm" type="submit" disabled={!v.name.trim() || !v.ticker.trim() || create.isPending}>{create.isPending ? tx("Saving…") : tx("Create")}</Button>
      <Button size="sm" variant="ghost" type="button" onClick={() => setOpen(false)}>{tx("Cancel")}</Button>
    </form>
  );
}

export function ExperimentsView() {
  const tx = useTx();
  const experiments = useExperiments();
  const graveyard = useGraveyard();
  const run = useExperimentRun();
  const [selected, setSelected] = useState<any>();

  if (experiments.isLoading) {
    return (
      <div className="space-y-3">
        <Skeleton className="h-10 w-48" />
        <div className="space-y-2">
          {[1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-14 w-full" />
          ))}
        </div>
      </div>
    );
  }

  if (experiments.error) {
    return (
      <EmptyState
        icon={XCircle}
        title={tx("Failed to load experiments")}
        body={experiments.error instanceof Error ? experiments.error.message : tx("An unexpected error occurred.")}
      />
    );
  }

  const experimentList = experiments.data ?? [];
  const graveyardList = graveyard.data ?? [];

  return (
    <Tabs defaultValue="active" className="space-y-3">
      <TabsList>
        <TabsTrigger value="active">{tx("Active")}</TabsTrigger>
        <TabsTrigger value="graveyard">{tx("Graveyard")}</TabsTrigger>
      </TabsList>
      <TabsContent value="active" className="space-y-3">
        <NewExperiment />
        {experimentList.length === 0 ? (
          <EmptyState
            icon={FlaskConical}
            title={tx("No experiments yet")}
            body={tx("Create an experiment to start backtesting strategies.")}
          />
        ) : (
          <div className="space-y-2">
            {experimentList.map((experiment) => (
              <div
                key={experiment.id}
                role="button"
                tabIndex={0}
                onClick={() => setSelected(experiment)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    setSelected(experiment);
                  }
                }}
                className="flex w-full items-center justify-between rounded-md p-3 text-left text-sm transition-colors hover:bg-surface-2"
                style={{ background: "rgb(var(--c-surface))" }}
              >
                <span>
                  <b>{experiment.name}</b>
                  <small className="ml-2 text-text-secondary">
                    {experiment.strategy_type}
                  </small>
                </span>
                <Button
                  size="sm"
                  type="button"
                  onClick={(event) => {
                    event.stopPropagation();
                    run.mutate(experiment.id);
                  }}
                >
                  {tx("Run")}
                </Button>
              </div>
            ))}
          </div>
        )}
      </TabsContent>
      <TabsContent value="graveyard">
        {graveyardList.length === 0 ? (
          <EmptyState
            icon={FlaskConical}
            title={tx("Graveyard is empty")}
            body={tx("Rejected or deprecated experiments will appear here.")}
          />
        ) : (
          <div className="space-y-2">
            {graveyardList.map((entry) => (
              <div
                key={entry.id}
                className="rounded-md p-3 text-sm"
                style={{ background: "rgb(var(--c-surface))" }}
              >
                <b>{entry.name}</b>
                <div className="text-xs text-text-secondary">
                  {entry.reason ?? entry.rejection_reason}
                </div>
              </div>
            ))}
          </div>
        )}
      </TabsContent>
      <ExperimentDetailSheet
        experiment={selected}
        onClose={() => setSelected(undefined)}
        onRun={(id) => run.mutate(id)}
      />
    </Tabs>
  );
}
