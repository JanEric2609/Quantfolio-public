import { useCategoryName } from "../../lib/categoryName";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../lib/api";
import { formatCurrency } from "../../lib/format";
import { Card, CardContent } from "../../components/ui/card";
import { Progress } from "../../components/ui/progress";
import { Input } from "../../components/ui/input";
import { Button } from "../../components/ui/button";
import { EnvelopeCoverSuggestion } from "./components/EnvelopeCoverSuggestion";
import { useTx, fill } from "../../lib/pageText";
import { decimal } from "../../lib/formInput";

export interface EnvelopeStatus {
  category_id: string;
  category_name: string;
  color: string;
  icon: string;
  budgeted: number;
  spent: number;
  remaining: number;
  overspent: boolean;
  goal: { target_amount: number; target_date: string; progress: number; required_monthly: number } | null;
}

interface EnvelopesResponse {
  money_to_budget: number;
  envelopes: EnvelopeStatus[];
}

export function EnvelopeBudgetsTab() {
  const tx = useTx();
  const catName = useCategoryName();
  const today = new Date();
  const year = today.getFullYear();
  const month = today.getMonth() + 1;
  const queryClient = useQueryClient();

  const envelopes = useQuery({
    queryKey: ["envelopes", year, month],
    queryFn: () => api<EnvelopesResponse>(`/api/budget/envelopes?year=${year}&month=${month}`),
  });

  const setBudget = useMutation({
    mutationFn: ({ categoryId, amount }: { categoryId: string; amount: number }) =>
      api(`/api/budget/envelopes/${categoryId}`, {
        method: "PUT",
        body: JSON.stringify({ year, month, budgeted_amount: amount }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["envelopes", year, month] });
      toast.success(tx("Envelope budget updated"));
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const rows = envelopes.data?.envelopes ?? [];
  const moneyToBudget = envelopes.data?.money_to_budget ?? 0;
  const totalBudgeted = rows.reduce((sum, row) => sum + row.budgeted, 0);
  // Categories with no money, no spending and no goal share one compact card.
  const isUnused = (row: EnvelopeStatus) => !row.budgeted && !row.spent && !row.overspent && !row.goal;
  const active = rows.filter((row) => !isUnused(row));
  const unused = rows.filter(isUnused);

  return (
    <div className="space-y-4">
      {!envelopes.isLoading && (
        <p className="text-sm text-text-secondary">{fill(tx("{totalBudgeted} of {moneyToBudget} budgeted this month."), { totalBudgeted: formatCurrency(totalBudgeted), moneyToBudget: formatCurrency(moneyToBudget) })}</p>
      )}
      {envelopes.isLoading && <p className="text-sm text-text-muted">{tx("Loading envelopes…")}</p>}
      {rows.length === 0 && !envelopes.isLoading && (
        <p className="text-sm text-text-muted">{tx("No expense categories yet.")}</p>
      )}
      {active.map((row) => (
        <Card key={`${row.category_id}-${year}-${month}`}>
          <CardContent className="pt-6 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="h-3 w-3 rounded-full" style={{ backgroundColor: row.color }} />
                <span className="font-medium">{catName(row.category_name)}</span>
              </div>
              <span className={row.overspent ? "text-danger text-sm font-medium" : "text-sm text-text-secondary"}>
                {fill(tx("{amount} left"), { amount: formatCurrency(row.remaining) })}
              </span>
            </div>
            <Progress
              className={row.overspent ? "[&>div]:bg-danger" : undefined}
              value={Math.min(row.spent, row.budgeted || row.spent)}
              max={row.budgeted || Math.max(row.spent, 1)}
            />
            <div className="flex items-center justify-between gap-2 text-sm text-text-secondary">
              <span>{fill(tx("{amount} spent"), { amount: formatCurrency(row.spent) })}</span>
              <BudgetInput
                categoryName={catName(row.category_name)}
                initialValue={row.budgeted}
                onSave={(amount) => setBudget.mutate({ categoryId: row.category_id, amount })}
              />
            </div>
            {row.goal && (
              <div className="flex items-center justify-between gap-2 text-sm text-text-secondary">
                <span>{fill(tx("{progress} / {target_amount} goal by {target_date}"), { progress: formatCurrency(row.goal.progress), target_amount: formatCurrency(row.goal.target_amount), target_date: row.goal.target_date })}</span>
                {row.goal.required_monthly > 0 && (
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-7 px-2"
                    onClick={() =>
                      setBudget.mutate({ categoryId: row.category_id, amount: row.goal!.required_monthly })
                    }
                  >{fill(tx("Use suggested {required_monthly}/mo"), { required_monthly: formatCurrency(row.goal.required_monthly) })}</Button>
                )}
              </div>
            )}
            {row.overspent && (
              <EnvelopeCoverSuggestion
                toCategoryId={row.category_id}
                toCategoryName={catName(row.category_name)}
                deficit={Math.abs(row.remaining)}
                year={year}
                month={month}
                candidates={rows
                  .filter((candidate) => !candidate.overspent && candidate.category_id !== row.category_id)
                  .map((candidate) => ({
                    category_id: candidate.category_id,
                    category_name: candidate.category_name,
                    remaining: candidate.remaining,
                  }))}
              />
            )}
          </CardContent>
        </Card>
      ))}
      {unused.length > 0 && (
        <Card>
          <CardContent className="pt-6">
            <h2 className="mb-2 text-sm font-medium text-text-secondary">{tx("Not budgeted yet")}</h2>
            <ul className="grid gap-x-8 sm:grid-cols-2">
              {unused.map((row) => (
                <li key={`${row.category_id}-${year}-${month}`} className="flex min-h-11 items-center justify-between gap-2 border-b border-border/60 py-1">
                  <span className="flex min-w-0 items-center gap-2 text-sm">
                    <span className="h-3 w-3 shrink-0 rounded-full" style={{ backgroundColor: row.color }} />
                    <span className="truncate">{catName(row.category_name)}</span>
                  </span>
                  <BudgetInput
                    categoryName={catName(row.category_name)}
                    initialValue={row.budgeted}
                    onSave={(amount) => setBudget.mutate({ categoryId: row.category_id, amount })}
                  />
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function BudgetInput({
  categoryName,
  initialValue,
  onSave,
}: {
  categoryName: string;
  initialValue: number;
  onSave: (amount: number) => void;
}) {
  const tx = useTx();
  const [value, setValue] = useState(String(Math.round(initialValue * 100) / 100));
  return (
    <form
      className="flex items-center gap-1"
      onSubmit={(e) => {
        e.preventDefault();
        const amount = decimal(value);
        if (!Number.isNaN(amount) && amount >= 0) onSave(amount);
      }}
    >
      <Input
        aria-label={fill(tx("Budget for {categoryName}"), { categoryName })}
        className="h-7 w-20 text-right"
        inputMode="decimal"
        value={value}
        onChange={(e) => setValue(e.target.value)}
      />
      <Button type="submit" size="sm" variant="outline" className="h-11 px-2 sm:h-7">
        {tx("Set")}
      </Button>
    </form>
  );
}
