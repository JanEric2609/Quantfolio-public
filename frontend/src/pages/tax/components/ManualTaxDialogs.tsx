import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../../lib/api";
import { useTx, fill } from "../../../lib/pageText";
import { decimal, today } from "../../../lib/formInput";
import { Button } from "../../../components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "../../../components/ui/dialog";
import { Input } from "../../../components/ui/input";
import { Label } from "../../../components/ui/label";

const FUND_CLASSES = ["other", "aktien", "misch", "immobilien"] as const;

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1">
      <Label>{label}</Label>
      {children}
    </div>
  );
}

function useInvalidateTax() {
  const queryClient = useQueryClient();
  return () => {
    queryClient.invalidateQueries({ queryKey: ["tax"] });
  };
}

/** Add a purchase lot by hand (POST /api/tax/lots): for a buy no broker import brought in. */
export function AddLotDialog() {
  const tx = useTx();
  const invalidate = useInvalidateTax();
  const [open, setOpen] = useState(false);
  const [v, setV] = useState({ isin: "", name: "", fund_class: "other", acquired_at: today(), quantity: "", cost_basis_eur: "", fees_eur: "0" });
  const set = (k: keyof typeof v) => (e: { target: { value: string } }) => setV({ ...v, [k]: e.target.value });
  const create = useMutation({
    mutationFn: () =>
      api("/api/tax/lots", {
        method: "POST",
        body: JSON.stringify({
          isin: v.isin.trim().toUpperCase(),
          name: v.name.trim() || undefined,
          fund_class: v.fund_class,
          acquired_at: v.acquired_at,
          quantity: decimal(v.quantity),
          cost_basis_eur: decimal(v.cost_basis_eur),
          fees_eur: decimal(v.fees_eur || "0"),
          source: "manual",
        }),
      }),
    onSuccess: () => {
      invalidate();
      setOpen(false);
      toast.success(tx("Lot added"));
    },
    onError: (err: Error) => toast.error(fill(tx("Failed to add lot: {message}"), { message: err.message })),
  });
  const valid = v.isin.trim().length >= 5 && decimal(v.quantity) > 0 && decimal(v.cost_basis_eur) > 0 && decimal(v.fees_eur || "0") >= 0;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (valid) create.mutate();
  };
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm" variant="outline" className="gap-2">
          <Plus className="h-4 w-4" />
          {tx("Add lot")}
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{tx("Add purchase lot")}</DialogTitle>
          <DialogDescription>{tx("A buy the broker imports did not bring in. Cost basis is the total in euros.")}</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="grid grid-cols-2 gap-3">
          <Field label="ISIN"><Input value={v.isin} onChange={set("isin")} aria-label="ISIN" /></Field>
          <Field label={tx("Name")}><Input value={v.name} onChange={set("name")} aria-label={tx("Name")} /></Field>
          <Field label={tx("Fund class")}>
            <select className="h-9 w-full rounded-md border border-border bg-surface px-2 text-sm" value={v.fund_class} onChange={set("fund_class")} aria-label={tx("Fund class")}>
              {FUND_CLASSES.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </Field>
          <Field label={tx("Acquired")}><Input type="date" value={v.acquired_at} onChange={set("acquired_at")} aria-label={tx("Acquired")} /></Field>
          <Field label={tx("Quantity")}><Input inputMode="decimal" value={v.quantity} onChange={set("quantity")} aria-label={tx("Quantity")} /></Field>
          <Field label={tx("Cost basis (EUR)")}><Input inputMode="decimal" value={v.cost_basis_eur} onChange={set("cost_basis_eur")} aria-label={tx("Cost basis")} /></Field>
          <Field label={tx("Fees (EUR)")}><Input inputMode="decimal" value={v.fees_eur} onChange={set("fees_eur")} aria-label={tx("Fees")} /></Field>
          <DialogFooter className="col-span-2">
            <Button type="submit" disabled={!valid || create.isPending}>{create.isPending ? tx("Saving…") : tx("Save lot")}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** Record a sale by hand (POST /api/tax/sales/fifo): the oldest lots are used first. */
export function RecordSaleDialog() {
  const tx = useTx();
  const invalidate = useInvalidateTax();
  const [open, setOpen] = useState(false);
  const [v, setV] = useState({ isin: "", sell_date: today(), sell_quantity: "", sell_price_per_unit_eur: "", sell_fees_eur: "0" });
  const set = (k: keyof typeof v) => (e: { target: { value: string } }) => setV({ ...v, [k]: e.target.value });
  const sell = useMutation({
    mutationFn: () =>
      api("/api/tax/sales/fifo", {
        method: "POST",
        body: JSON.stringify({
          isin: v.isin.trim().toUpperCase(),
          sell_date: v.sell_date,
          sell_quantity: decimal(v.sell_quantity),
          sell_price_per_unit_eur: decimal(v.sell_price_per_unit_eur),
          sell_fees_eur: decimal(v.sell_fees_eur || "0"),
          source: "manual",
        }),
      }),
    onSuccess: () => {
      invalidate();
      setOpen(false);
      toast.success(tx("Sale recorded"));
    },
    onError: (err: Error) => toast.error(fill(tx("Failed to record sale: {message}"), { message: err.message })),
  });
  const valid = v.isin.trim().length >= 5 && decimal(v.sell_quantity) > 0 && decimal(v.sell_price_per_unit_eur) > 0 && decimal(v.sell_fees_eur || "0") >= 0;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (valid) sell.mutate();
  };
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm" variant="outline">{tx("Record sale")}</Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{tx("Record a sale")}</DialogTitle>
          <DialogDescription>{tx("The oldest lots of this ISIN are used first (FIFO). The realised gain is an estimate.")}</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="grid grid-cols-2 gap-3">
          <Field label="ISIN"><Input value={v.isin} onChange={set("isin")} aria-label="ISIN" /></Field>
          <Field label={tx("Sold on")}><Input type="date" value={v.sell_date} onChange={set("sell_date")} aria-label={tx("Sold on")} /></Field>
          <Field label={tx("Quantity")}><Input inputMode="decimal" value={v.sell_quantity} onChange={set("sell_quantity")} aria-label={tx("Quantity")} /></Field>
          <Field label={tx("Price per unit (EUR)")}><Input inputMode="decimal" value={v.sell_price_per_unit_eur} onChange={set("sell_price_per_unit_eur")} aria-label={tx("Price per unit")} /></Field>
          <Field label={tx("Fees (EUR)")}><Input inputMode="decimal" value={v.sell_fees_eur} onChange={set("sell_fees_eur")} aria-label={tx("Fees")} /></Field>
          <DialogFooter className="col-span-2">
            <Button type="submit" disabled={!valid || sell.isPending}>{sell.isPending ? tx("Saving…") : tx("Record sale")}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** Two-step delete for a lot or an event (DELETE /api/tax/lots/{id}, /api/tax/events/{id}). */
export function DeleteRow({ kind, id, onDone }: { kind: "lot" | "event"; id: string; onDone: () => void }) {
  const tx = useTx();
  const invalidate = useInvalidateTax();
  const [confirm, setConfirm] = useState(false);
  const del = useMutation({
    mutationFn: () =>
      kind === "lot"
        ? api(`/api/tax/lots/${id}`, { method: "DELETE" })
        : api(`/api/tax/events/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      invalidate();
      onDone();
      toast.success(kind === "lot" ? tx("Lot deleted") : tx("Event deleted"));
    },
    onError: (err: Error) => toast.error(fill(tx("Failed to delete: {message}"), { message: err.message })),
  });
  if (!confirm) {
    return <Button variant="outline" size="sm" onClick={() => setConfirm(true)}>{kind === "lot" ? tx("Delete lot") : tx("Delete event")}</Button>;
  }
  return (
    <div className="flex items-center gap-2 text-sm">
      <span className="text-text-secondary">{tx("Delete for good?")}</span>
      <Button variant="destructive" size="sm" disabled={del.isPending} onClick={() => del.mutate()}>{tx("Yes, delete")}</Button>
      <Button variant="ghost" size="sm" onClick={() => setConfirm(false)}>{tx("Keep")}</Button>
    </div>
  );
}
