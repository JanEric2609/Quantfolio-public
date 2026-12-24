import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../../lib/api";
import { fill, trNow } from "../../../lib/pageText";

/** Starts one run of an experiment, says whether that worked, and reloads the lists that show it. */
export const useExperimentRun = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<{ status?: string; error_message?: string | null }>(`/api/quant/experiments/${id}/run`, { method: "POST", body: "{}" }),
    onSuccess: (run) => {
      if (run.status === "failed") toast.warning(fill(trNow("Failed: {message}"), { message: run.error_message ?? trNow("no trades or too little data") }));
      else toast.success(trNow("Run finished"));
    },
    onError: (error: Error) => toast.error(fill(trNow("Failed: {message}"), { message: error.message })),
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["quant", "experiment"] });
      queryClient.invalidateQueries({ queryKey: ["quant", "experiments"] });
      queryClient.invalidateQueries({ queryKey: ["quant", "runs"] });
    },
  });
};
