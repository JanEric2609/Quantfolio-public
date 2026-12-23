import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { InvoiceTable, type InvoiceRow } from "./components/InvoiceTable";
import { AddInvoiceDialog, type InvoiceFormData } from "./components/AddInvoiceDialog";
import { KpiTile } from "../../components/composed/KpiTile";
import { MetricGroup } from "../../components/composed/MetricGroup";
import { formatCurrency } from "../../lib/format";
import { toast } from "sonner";
import { useTx } from "../../lib/pageText";

export function InvoicesTab() {
  const tx = useTx();
  const queryClient = useQueryClient();
  const invoices = useQuery({
    queryKey: ["invoices"],
    queryFn: () => api<InvoiceRow[]>("/api/budget/invoices"),
  });

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["invoices"] });
    queryClient.invalidateQueries({ queryKey: ["budget-summary"] });
  };
  const refreshPaid = () => {
    refresh();
    queryClient.invalidateQueries({ queryKey: ["expenses"] });
    queryClient.invalidateQueries({ queryKey: ["budget-cashflow"] });
  };

  const createInvoice = useMutation({
    mutationFn: (data: InvoiceFormData) =>
      api("/api/budget/invoices", { method: "POST", body: JSON.stringify(data) }),
    onSuccess: () => { refresh(); toast.success(tx("Invoice added")); },
    onError: (err: Error) => toast.error(err.message),
  });

  const editInvoice = useMutation({
    mutationFn: ({ id, data }: { id: string; data: InvoiceFormData & { paid: boolean } }) =>
      api(`/api/budget/invoices/${id}`, {
        method: "PUT",
        body: JSON.stringify({ ...data, due_date: data.due_date || null, notes: data.notes || null }),
      }),
    onSuccess: () => { refresh(); toast.success(tx("Invoice updated")); },
    onError: (err: Error) => toast.error(err.message),
  });

  const markPaid = useMutation({
    mutationFn: (id: string) =>
      api(`/api/budget/invoices/${id}/mark-paid`, {
        method: "POST",
        body: JSON.stringify({ create_expense: true }),
      }),
    onSuccess: () => { refreshPaid(); toast.success(tx("Marked as paid")); },
    onError: (err: Error) => toast.error(err.message),
  });

  const markUnpaid = useMutation({
    mutationFn: (id: string) =>
      api(`/api/budget/invoices/${id}/mark-unpaid`, { method: "POST" }),
    onSuccess: () => { refresh(); toast.success(tx("Reopened")); },
    onError: (err: Error) => toast.error(err.message),
  });

  const deleteInvoice = useMutation({
    mutationFn: (id: string) =>
      api(`/api/budget/invoices/${id}`, { method: "DELETE" }),
    onSuccess: () => { refresh(); toast.success(tx("Deleted")); },
    onError: (err: Error) => toast.error(err.message),
  });

  const openTotal = (invoices.data ?? [])
    .filter((row) => !row.paid)
    .reduce((sum, row) => sum + Number(row.amount), 0);

  const openCount = (invoices.data ?? []).filter((row) => !row.paid).length;

  return (
    <div className="space-y-6">
      <MetricGroup>
        <KpiTile label={tx("Total Invoices")} value={String(invoices.data?.length ?? 0)} />
        <KpiTile label={tx("Open::status")} value={String(openCount)} tone="warn" />
        <KpiTile label={tx("Open Total")} value={formatCurrency(openTotal)} tone={openCount > 0 ? "bad" : "neutral"} />
      </MetricGroup>

      <InvoiceTable
        data={invoices.data ?? []}
        onMarkPaid={(id) => markPaid.mutate(id)}
        onMarkUnpaid={(id) => markUnpaid.mutate(id)}
        onDelete={(id) => deleteInvoice.mutate(id)}
        onEdit={(id, data) => editInvoice.mutate({ id, data })}
        loading={invoices.isLoading}
        rightSlot={
          <AddInvoiceDialog onSave={(data) => createInvoice.mutate(data)} />
        }
      />
    </div>
  );
}
