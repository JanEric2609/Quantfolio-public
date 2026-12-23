import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ColumnDef } from "@tanstack/react-table";
import { DataTable } from "../../components/composed/DataTable";
import { Badge } from "../../components/ui/badge";
import { Skeleton } from "../../components/ui/skeleton";
import { formatDate, formatCurrency } from "../../lib/format";
import { Button } from "../../components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "../../components/ui/dialog";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import { comma, decimal, today } from "../../lib/formInput";
import { api, type Holding, type PortfolioTransaction } from "../../lib/api";

/** Log a buy or sell by hand against one of your holdings (POST /api/portfolio/transactions). */
function AddTradeDialog({ holdings }: { holdings: Holding[] }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [v, setV] = useState({ holding_id: "", type: "buy", date: today(), quantity: "", price: "", fees: "0", notes: "" });
  const set = (k: keyof typeof v) => (e: { target: { value: string } }) => setV({ ...v, [k]: e.target.value });
  const create = useMutation({
    mutationFn: () =>
      api("/api/portfolio/transactions", {
        method: "POST",
        body: JSON.stringify({
          holding_id: v.holding_id,
          type: v.type,
          date: v.date,
          quantity: comma(v.quantity),
          price: comma(v.price),
          fees: comma(v.fees || "0"),
          notes: v.notes.trim() || undefined,
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["transactions"] });
      queryClient.invalidateQueries({ queryKey: ["portfolio-transactions"] });
      setOpen(false);
      toast.success("Trade logged");
    },
    onError: (err: Error) => toast.error(`Failed to log trade: ${err.message}`),
  });
  const valid = v.holding_id !== "" && decimal(v.quantity) > 0 && decimal(v.price) >= 0 && v.price !== "" && decimal(v.fees || "0") >= 0;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (valid) create.mutate();
  };
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm" variant="outline">Log a trade</Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Log a trade</DialogTitle>
          <DialogDescription>A note of a buy or sell you made. It does not change the holding itself.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="grid grid-cols-2 gap-3">
          <div className="col-span-2 space-y-1">
            <Label>Holding</Label>
            <select className="h-9 w-full rounded-md border border-border bg-surface px-2 text-sm" value={v.holding_id} onChange={set("holding_id")} aria-label="Holding">
              <option value="">Choose a holding</option>
              {holdings.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
            </select>
          </div>
          <div className="space-y-1">
            <Label>Type</Label>
            <select className="h-9 w-full rounded-md border border-border bg-surface px-2 text-sm" value={v.type} onChange={set("type")} aria-label="Type">
              <option value="buy">Buy</option>
              <option value="sell">Sell</option>
            </select>
          </div>
          <div className="space-y-1"><Label>Date</Label><Input type="date" value={v.date} onChange={set("date")} aria-label="Date" /></div>
          <div className="space-y-1"><Label>Quantity</Label><Input inputMode="decimal" value={v.quantity} onChange={set("quantity")} aria-label="Quantity" /></div>
          <div className="space-y-1"><Label>Price per unit</Label><Input inputMode="decimal" value={v.price} onChange={set("price")} aria-label="Price" /></div>
          <div className="space-y-1"><Label>Fees</Label><Input inputMode="decimal" value={v.fees} onChange={set("fees")} aria-label="Fees" /></div>
          <div className="space-y-1"><Label>Notes</Label><Input value={v.notes} onChange={set("notes")} aria-label="Notes" /></div>
          <DialogFooter className="col-span-2">
            <Button type="submit" disabled={!valid || create.isPending}>{create.isPending ? "Saving…" : "Save trade"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function TradesTab() {
  const queryClient = useQueryClient();
  const holdings = useQuery({ queryKey: ["holdings"], queryFn: () => api<Holding[]>("/api/portfolio/holdings") });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/api/portfolio/transactions/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["transactions"] });
      queryClient.invalidateQueries({ queryKey: ["portfolio-transactions"] });
      toast.success("Trade removed");
    },
    onError: (err: Error) => toast.error(`Failed to remove trade: ${err.message}`),
  });
  const names = new Map((holdings.data ?? []).map((h) => [h.id, h.name]));
  const txns = useQuery({
    queryKey: ["transactions"],
    queryFn: () => api<PortfolioTransaction[]>("/api/portfolio/transactions"),
  });

  const columns: ColumnDef<PortfolioTransaction>[] = [
    {
      accessorKey: "date",
      header: "Date",
      cell: ({ row }) => formatDate(row.getValue("date")),
    },
    { id: "holding", header: "Holding", cell: ({ row }) => names.get(row.original.holding_id) ?? "—" },
    {
      accessorKey: "type",
      header: "Type",
      cell: ({ row }) => {
        const t = String(row.getValue("type"));
        return (
          <Badge variant={t.toLowerCase().includes("buy") ? "success" : "danger"}>
            {t.toUpperCase()}
          </Badge>
        );
      },
    },
    { accessorKey: "quantity", header: "Quantity" },
    {
      accessorKey: "price",
      header: "Price",
      cell: ({ row }) => formatCurrency(Number(row.getValue("price"))),
    },
    {
      accessorKey: "fees",
      header: "Fees",
      cell: ({ row }) => formatCurrency(Number(row.getValue("fees"))),
    },
    { accessorKey: "notes", header: "Notes" },
    {
      id: "remove",
      header: "",
      cell: ({ row }) => (
        <button type="button" className="text-xs text-text-muted underline" disabled={remove.isPending} onClick={() => remove.mutate(row.original.id)}>
          Remove
        </button>
      ),
    },
  ];

  if (txns.isLoading) {
    return <div className="space-y-3">{[...Array(5)].map((_, i) => <Skeleton key={i} className="h-8 w-full" />)}</div>;
  }

  if (txns.isError) {
    return (
      <div className="flex items-center justify-between gap-3 rounded-md border border-border bg-surface p-4">
        <div className="text-sm text-danger">Failed to load trade data.</div>
        <button onClick={() => txns.refetch()} className="rounded-md bg-danger/10 px-3 py-1.5 text-xs font-medium text-danger transition-colors hover:bg-danger/20">Retry</button>
      </div>
    );
  }

  return (
    <DataTable
      data={txns.data ?? []}
      columns={columns}
      enableFilter
      rightSlot={<AddTradeDialog holdings={holdings.data ?? []} />}
      emptyState={<div className="text-center text-text-secondary py-8">No trades logged yet. Use "Log a trade" to note one.</div>}
    />
  );
}
