import { formatDateTime } from "../../../lib/format";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "../../../components/ui/sheet";
import { Button } from "../../../components/ui/button";
import { api } from "../../../lib/api";
import { useTx, fill } from "../../../lib/pageText";

export interface QuantExperiment {
  id: string;
  name: string;
  [key: string]: unknown;
}

export interface QuantExperimentRun {
  id: string;
  status: string;
  started_at?: string;
  [key: string]: unknown;
}

export function ExperimentDetailSheet({ experiment, onClose, onRun }: { experiment?: QuantExperiment; onClose: () => void; onRun: (id: string) => void }) {
  const tx = useTx();
  const runs = useQuery({ enabled: Boolean(experiment), queryKey: ["quant", "experiment", experiment?.id, "runs"], queryFn: () => api<QuantExperimentRun[]>(`/api/quant/experiments/${experiment?.id}/runs`) });
  const queryClient = useQueryClient();
  const [reason, setReason] = useState("");
  const bury = useMutation({
    mutationFn: () =>
      api("/api/quant/graveyard", {
        method: "POST",
        body: JSON.stringify({ name: experiment?.name, reason: reason.trim(), config: { experiment_id: experiment?.id, strategy_type: experiment?.strategy_type } }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["quant", "graveyard"] });
      setReason("");
      toast.success(tx("Moved to the graveyard"));
    },
    onError: (err: Error) => toast.error(fill(tx("Failed: {message}"), { message: err.message })),
  });
  return <Sheet open={Boolean(experiment)} onOpenChange={(open) => !open && onClose()}><SheetContent className="w-full overflow-y-auto sm:max-w-xl" aria-describedby={undefined}>{experiment && <><SheetHeader><SheetTitle>{experiment.name}</SheetTitle></SheetHeader><Button className="my-3" onClick={() => onRun(experiment.id)}>{tx("Run now")}</Button><div className="mb-3 flex items-center gap-2 text-xs"><input aria-label={tx("Reason for the graveyard")} className="w-56 rounded border border-line bg-surface px-2 py-1" placeholder={tx("Why it failed")} value={reason} onChange={(e) => setReason(e.target.value)} /><Button size="sm" variant="outline" disabled={!reason.trim() || bury.isPending} onClick={() => bury.mutate()}>{tx("Send to graveyard")}</Button></div><div className="space-y-2">{(runs.data ?? []).map((run) => <div key={run.id} className="rounded-md border border-line bg-panel p-2 text-xs"><b>{run.status}</b><div className="text-text-secondary">{run.started_at ? formatDateTime(run.started_at) : "queued"}</div></div>)}</div></>}</SheetContent></Sheet>;
}
