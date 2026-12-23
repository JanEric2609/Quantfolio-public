import { useMemo } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { DataTable } from "../../../components/composed/DataTable";
import { Badge } from "../../../components/ui/badge";
import { Button } from "../../../components/ui/button";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "../../../components/ui/alert-dialog";
import { EditInvoiceDialog, type InvoiceFormData } from "./AddInvoiceDialog";
import { formatCurrency, formatDate } from "../../../lib/format";
import { useTx } from "../../../lib/pageText";

export interface InvoiceRow {
  id: string;
  issuer: string;
  amount: string;
  currency: string;
  due_date?: string;
  paid: boolean;
  notes?: string;
}

export function InvoiceTable({ data, onMarkPaid, onMarkUnpaid, onDelete, onEdit, rightSlot, loading }: {
  data: InvoiceRow[];
  onMarkPaid?: (id: string) => void;
  onMarkUnpaid?: (id: string) => void;
  onDelete?: (id: string) => void;
  onEdit?: (id: string, data: InvoiceFormData & { paid: boolean }) => void;
  rightSlot?: React.ReactNode;
  loading?: boolean;
}) {
  const tx = useTx();
  const columns: ColumnDef<InvoiceRow>[] = useMemo(() => [
    { accessorKey: "issuer", header: tx("Issuer") },
    { accessorKey: "amount", header: tx("Amount"), cell: (c) => {
      const row = c.row.original;
      return formatCurrency(Number(row.amount), { currency: row.currency });
    }},
    { accessorKey: "due_date", header: tx("Due"), cell: (c) => formatDate(c.getValue() as string) },
    {
      id: "paid",
      header: tx("Status"),
      cell: (c) => c.row.original.paid
        ? <Badge variant="success">{tx("Paid")}</Badge>
        : <Badge variant="warning">{tx("Open::status")}</Badge>,
    },
    {
      id: "days_overdue",
      header: tx("Overdue"),
      cell: (c) => {
        const row = c.row.original;
        if (row.paid || !row.due_date) return <span className="text-text-muted">—</span>;
        const days = Math.ceil((Date.now() - new Date(row.due_date).getTime()) / (1000 * 60 * 60 * 24));
        if (days <= 0) return <span className="text-text-muted">—</span>;
        return <Badge variant="danger">{days}d</Badge>;
      },
    },
    {
      id: "actions",
      header: "",
      cell: (c) => (
        <div className="flex gap-1">
          {c.row.original.paid
            ? onMarkUnpaid && <Button variant="ghost" size="sm" onClick={() => onMarkUnpaid(c.row.original.id)}>{tx("Reopen")}</Button>
            : onMarkPaid && <Button variant="ghost" size="sm" onClick={() => onMarkPaid(c.row.original.id)}>{tx("Paid")}</Button>
          }
          {onEdit && <EditInvoiceDialog invoice={{ ...c.row.original, due_date: c.row.original.due_date ?? "", notes: c.row.original.notes ?? "" }} onSave={onEdit} />}
          {onDelete && <AlertDialog><AlertDialogTrigger asChild><Button variant="ghost" size="sm">{tx("Delete")}</Button></AlertDialogTrigger><AlertDialogContent><AlertDialogHeader><AlertDialogTitle>{tx("Delete invoice?")}</AlertDialogTitle><AlertDialogDescription>{tx("This removes the invoice record.")}</AlertDialogDescription></AlertDialogHeader><AlertDialogFooter><AlertDialogCancel>{tx("Cancel")}</AlertDialogCancel><AlertDialogAction onClick={() => onDelete(c.row.original.id)}>{tx("Delete")}</AlertDialogAction></AlertDialogFooter></AlertDialogContent></AlertDialog>}
        </div>
      ),
    },
  ], [onMarkPaid, onMarkUnpaid, onDelete, onEdit, tx]);

  if (loading) {
    return <div className="text-sm text-text-muted py-8 text-center">{tx("Loading invoices…")}</div>;
  }

  return (
    <DataTable
      data={data}
      columns={columns}
      enableFilter
      emptyState={<span className="text-text-muted">{tx("No invoices.")}</span>}
      rightSlot={rightSlot}
      csvFilename="invoices.csv"
    />
  );
}
