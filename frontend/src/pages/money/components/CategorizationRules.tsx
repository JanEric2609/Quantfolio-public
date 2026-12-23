import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2, Wand2 } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../../lib/api";
import { Button } from "../../../components/ui/button";
import { Input } from "../../../components/ui/input";
import { Badge } from "../../../components/ui/badge";
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from "../../../components/ui/sheet";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../../../components/ui/select";
import { useTx, fill } from "../../../lib/pageText";

export interface ExpenseRule {
  id: string;
  pattern: string;
  match_type: string;
  category_id: string | null;
  priority: number;
  source: string | null;
}

const MATCH_TYPES = [
  { value: "contains", label: "Contains" },
  { value: "regex", label: "Regex" },
];

/** The rules that sort bank lines into categories, with a button to run them now. */
export function CategorizationRules({ categories }: { categories: { id: string; name: string }[] }) {
  const tx = useTx();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [pattern, setPattern] = useState("");
  const [matchType, setMatchType] = useState("contains");
  const [categoryId, setCategoryId] = useState("");
  const names = Object.fromEntries(categories.map((c) => [c.id, c.name]));

  const rules = useQuery({
    queryKey: ["expense-rules"],
    queryFn: () => api<ExpenseRule[]>("/api/budget/rules"),
    enabled: open,
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["expense-rules"] });
  const create = useMutation({
    mutationFn: () =>
      api("/api/budget/rules", {
        method: "POST",
        body: JSON.stringify({ pattern: pattern.trim(), match_type: matchType, category_id: categoryId || null }),
      }),
    onSuccess: () => {
      refresh();
      setPattern("");
      toast.success(tx("Rule added"));
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/api/budget/rules/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      refresh();
      toast.success(tx("Rule deleted"));
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const run = useMutation({
    mutationFn: () => api<{ rule_categorized: number; llm_categorized: number }>("/api/budget/categorize/run", { method: "POST" }),
    onSuccess: (r) => {
      // Everything that derives from an expense's category: the table, the summaries, cashflow and review views.
      queryClient.invalidateQueries({
        predicate: (q) => {
          const head = String(q.queryKey[0] ?? "");
          return head === "expenses" || head === "categories" || head.startsWith("budget") || head.startsWith("envelope");
        },
      });
      toast.success(fill(tx("Sorted {rule_categorized} by rule, {llm_categorized} by the local model"), { rule_categorized: r.rule_categorized, llm_categorized: r.llm_categorized }));
    },
    onError: (e: Error) => toast.error(e.message),
  });

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild>
        <Button variant="outline" size="sm">
          <Wand2 className="mr-1 h-4 w-4" />{" "}{tx("Rules")}
        </Button>
      </SheetTrigger>
      <SheetContent side="right" className="w-full overflow-y-auto sm:max-w-lg">
        <SheetHeader>
          <SheetTitle>{tx("Categorisation rules")}</SheetTitle>
        </SheetHeader>
        <div className="mt-4 space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <Input aria-label={tx("Rule pattern")} className="w-44" placeholder={tx("Text to match")} value={pattern} onChange={(e) => setPattern(e.target.value)} />
            <Select value={matchType} onValueChange={setMatchType}>
              <SelectTrigger aria-label={tx("Match type")} className="w-28"><SelectValue /></SelectTrigger>
              <SelectContent>{MATCH_TYPES.map((m) => <SelectItem key={m.value} value={m.value}>{m.label}</SelectItem>)}</SelectContent>
            </Select>
            <Select value={categoryId} onValueChange={setCategoryId}>
              <SelectTrigger aria-label={tx("Rule category")} className="w-40"><SelectValue placeholder={tx("Category")} /></SelectTrigger>
              <SelectContent>{categories.map((c) => <SelectItem key={c.id} value={c.id}>{c.name}</SelectItem>)}</SelectContent>
            </Select>
            <Button size="sm" disabled={!pattern.trim() || !categoryId || create.isPending} onClick={() => create.mutate()}>{tx("Add")}</Button>
          </div>
          <Button variant="outline" size="sm" disabled={run.isPending} onClick={() => run.mutate()}>
            {run.isPending ? tx("Sorting…") : tx("Sort uncategorised now")}
          </Button>
          {rules.isError ? (
            <p role="alert" className="text-sm text-danger">{tx("Couldn't load the rules.")}</p>
          ) : rules.isPending ? (
            <p className="text-sm text-text-muted">{tx("Loading…")}</p>
          ) : (rules.data ?? []).length === 0 ? (
            <p className="text-sm text-text-muted">{tx("No rules yet.")}</p>
          ) : (
            <ul className="divide-y divide-border">
              {(rules.data ?? []).map((r) => (
                <li key={r.id} className="flex items-center justify-between gap-2 py-2 text-sm">
                  <span className="min-w-0 truncate">
                    <span className="font-mono">{r.pattern}</span>
                    <span className="text-text-muted"> → {r.category_id ? names[r.category_id] ?? tx("Unknown") : tx("None")}</span>
                  </span>
                  <span className="flex items-center gap-2">
                    {r.source === "user" ? <Badge variant="info">yours</Badge> : null}
                    {r.source === "user" ? (
                      <Button variant="ghost" size="sm" aria-label={fill(tx("Delete rule {pattern}"), { pattern: r.pattern })} onClick={() => remove.mutate(r.id)}>
                        <Trash2 className="h-4 w-4" />
                      </Button>
                    ) : null}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
