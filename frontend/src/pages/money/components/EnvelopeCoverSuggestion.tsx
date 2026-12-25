import { useCategoryName } from "../../../lib/categoryName";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { X } from "lucide-react";
import { api } from "../../../lib/api";
import { formatCurrency } from "../../../lib/format";
import { Button } from "../../../components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../../../components/ui/select";
import { useTx, fill } from "../../../lib/pageText";

export interface CoverCandidate {
  category_id: string;
  category_name: string;
  remaining: number;
}

export function EnvelopeCoverSuggestion({
  toCategoryId,
  toCategoryName,
  deficit,
  year,
  month,
  candidates,
}: {
  toCategoryId: string;
  toCategoryName: string;
  deficit: number;
  year: number;
  month: number;
  candidates: CoverCandidate[];
}) {
  const tx = useTx();
  const catName = useCategoryName();
  const [dismissed, setDismissed] = useState(false);
  const [fromCategoryId, setFromCategoryId] = useState(candidates[0]?.category_id ?? "");
  const queryClient = useQueryClient();

  const cover = useMutation({
    mutationFn: () =>
      api("/api/budget/envelopes/cover", {
        method: "POST",
        body: JSON.stringify({
          from_category_id: fromCategoryId,
          to_category_id: toCategoryId,
          amount: deficit,
          year,
          month,
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["envelopes", year, month] });
      toast.success(fill(tx("Moved {deficit} to {toCategoryName}"), { deficit: formatCurrency(deficit), toCategoryName }));
    },
    onError: (e: Error) => toast.error(e.message),
  });

  if (dismissed || candidates.length === 0) return null;

  return (
    <div className="flex flex-wrap items-center gap-2 rounded-md border border-danger/30 bg-danger/5 p-2 text-sm">
      <span>{fill(tx("Move {deficit} from"), { deficit: formatCurrency(deficit) })}</span>
      <Select value={fromCategoryId} onValueChange={setFromCategoryId}>
        <SelectTrigger className="h-7 w-36 [@media(pointer:coarse)]:h-11" aria-label={tx("Cover from category")}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {candidates.map((c) => (
            <SelectItem key={c.category_id} value={c.category_id}>
              {catName(c.category_name)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <span>{fill(tx("to cover {toCategoryName}?"), { toCategoryName })}</span>
      <Button
        size="sm"
        variant="outline"
        className="[@media(pointer:coarse)]:min-h-11 h-7"
        disabled={cover.isPending || !fromCategoryId}
        onClick={() => cover.mutate()}
      >
        {tx("Move::money")}
      </Button>
      <Button
        size="sm"
        variant="ghost"
        className="h-11 w-11 p-0 sm:h-7 sm:w-7"
        aria-label={tx("Dismiss suggestion")}
        onClick={() => setDismissed(true)}
      >
        <X className="h-4 w-4" />
      </Button>
    </div>
  );
}
