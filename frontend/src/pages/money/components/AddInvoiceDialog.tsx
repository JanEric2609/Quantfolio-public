import { useState } from "react";
import { Plus } from "lucide-react";
import { Button } from "../../../components/ui/button";
import { Input } from "../../../components/ui/input";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from "../../../components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../../../components/ui/select";

export interface InvoiceFormData {
  issuer: string;
  amount: string;
  currency: string;
  due_date: string;
  notes: string;
}

export function AddInvoiceDialog({ onSave }: {
  onSave: (data: InvoiceFormData) => void;
}) {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState<InvoiceFormData>({
    issuer: "", amount: "", currency: "EUR",
    due_date: new Date().toISOString().slice(0, 10), notes: "",
  });

  const handleSubmit = () => {
    onSave(form);
    setForm({ issuer: "", amount: "", currency: "EUR", due_date: new Date().toISOString().slice(0, 10), notes: "" });
    setOpen(false);
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm"><Plus className="h-4 w-4 mr-1" /> Add Invoice</Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Add Invoice</DialogTitle>
        </DialogHeader>
        <div className="grid gap-3">
          <Input placeholder="Issuer" value={form.issuer} onChange={(e) => setForm({ ...form, issuer: e.target.value })} />
          <Input type="number" step="0.01" placeholder="Amount" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} />
          <Select value={form.currency} onValueChange={(v) => setForm({ ...form, currency: v })}>
            <SelectTrigger><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="EUR">EUR</SelectItem>
              <SelectItem value="USD">USD</SelectItem>
              <SelectItem value="GBP">GBP</SelectItem>
              <SelectItem value="CHF">CHF</SelectItem>
            </SelectContent>
          </Select>
          <Input type="date" value={form.due_date} onChange={(e) => setForm({ ...form, due_date: e.target.value })} />
          <Input placeholder="Notes (optional)" value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
          <Button onClick={handleSubmit}>Save</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

/** Correct an invoice that is already saved (PUT /api/budget/invoices/{id}). */
export function EditInvoiceDialog({ invoice, onSave }: {
  invoice: InvoiceFormData & { id: string; paid: boolean };
  onSave: (id: string, data: InvoiceFormData & { paid: boolean }) => void;
}) {
  const [open, setOpen] = useState(false);
  const fresh = (): InvoiceFormData => ({
    issuer: invoice.issuer,
    amount: String(invoice.amount),
    currency: invoice.currency,
    due_date: invoice.due_date ?? "",
    notes: invoice.notes ?? "",
  });
  const [form, setForm] = useState<InvoiceFormData>(fresh);
  return (
    <Dialog open={open} onOpenChange={(next) => { if (next) setForm(fresh()); setOpen(next); }}>
      <DialogTrigger asChild>
        <Button variant="ghost" size="sm">Edit</Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Edit Invoice</DialogTitle>
        </DialogHeader>
        <div className="grid gap-3">
          <Input aria-label="Issuer" value={form.issuer} onChange={(e) => setForm({ ...form, issuer: e.target.value })} />
          <Input aria-label="Amount" type="number" step="0.01" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} />
          <Input aria-label="Due date" type="date" value={form.due_date} onChange={(e) => setForm({ ...form, due_date: e.target.value })} />
          <Input aria-label="Notes" placeholder="Notes (optional)" value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
          <Button
            disabled={!form.issuer.trim() || !(Number(form.amount) > 0)}
            onClick={() => {
              onSave(invoice.id, { ...form, due_date: form.due_date, paid: invoice.paid });
              setOpen(false);
            }}
          >
            Save
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
