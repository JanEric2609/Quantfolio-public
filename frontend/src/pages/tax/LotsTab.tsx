import { useTx } from "../../lib/pageText";
import { useOutletContext } from "react-router-dom";
import { useState } from "react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../components/ui/tabs";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "../../components/ui/sheet";
import { DeleteRow } from "./components/ManualTaxDialogs";
import { LotsTable } from "./components/LotsTable";
import { EventsTable } from "./components/EventsTable";
import { formatCurrency, formatDate, formatPercent } from "../../lib/format";
import type { TaxLot, TaxEvent } from "../../lib/api";

export function LotsTab() {
  const tx = useTx();
  const { year } = useOutletContext<{ year: number }>();
  const [selectedLot, setSelectedLot] = useState<TaxLot | null>(null);
  const [selectedEvent, setSelectedEvent] = useState<TaxEvent | null>(null);

  return (
    <Tabs defaultValue="lots" className="space-y-4">
      <TabsList>
        <TabsTrigger value="lots">{tx("Lots")}</TabsTrigger>
        <TabsTrigger value="events">{tx("Events")}</TabsTrigger>
      </TabsList>

      <TabsContent value="lots">
        <LotsTable onRowClick={setSelectedLot} />
      </TabsContent>

      <TabsContent value="events">
        <EventsTable year={year} onRowClick={setSelectedEvent} />
      </TabsContent>

      <Sheet open={!!selectedLot} onOpenChange={(open) => { if (!open) setSelectedLot(null); }}>
        <SheetContent aria-describedby={undefined}>
          {selectedLot && (
            <>
              <SheetHeader>
                <SheetTitle>{selectedLot.name ?? selectedLot.isin}</SheetTitle>
              </SheetHeader>
              <div className="space-y-3 mt-4 text-sm">
                <Row label={tx("ISIN")} value={selectedLot.isin} mono />
                <Row label={tx("Name")} value={selectedLot.name ?? "—"} />
                <Row label={tx("Fund class")} value={selectedLot.fund_class} />
                <Row label={tx("Teilfreistellung")} value={formatPercent(selectedLot.teilfreistellung_pct, { digits: 0 })} />
                <Row label={tx("Acquired")} value={formatDate(selectedLot.acquired_at, { style: "medium" })} />
                <Row label={tx("Quantity")} value={`${selectedLot.quantity_remaining} / ${selectedLot.quantity_initial}`} />
                <Row label={tx("Cost basis")} value={formatCurrency(selectedLot.cost_basis_eur, "EUR")} />
                <Row label={tx("Fees")} value={formatCurrency(selectedLot.fees_eur, "EUR")} />
                <Row label={tx("Source")} value={selectedLot.source} />
                {selectedLot.closed_at && <Row label={tx("Closed at")} value={formatDate(selectedLot.closed_at, { style: "medium" })} />}
                <DeleteRow kind="lot" id={selectedLot.id} onDone={() => setSelectedLot(null)} />
              </div>
            </>
          )}
        </SheetContent>
      </Sheet>

      <Sheet open={!!selectedEvent} onOpenChange={(open) => { if (!open) setSelectedEvent(null); }}>
        <SheetContent aria-describedby={undefined}>
          {selectedEvent && (
            <>
              <SheetHeader>
                <SheetTitle>{selectedEvent.event_type} — {selectedEvent.isin ?? "N/A"}</SheetTitle>
              </SheetHeader>
              <div className="space-y-3 mt-4 text-sm">
                <Row label={tx("Date")} value={formatDate(selectedEvent.event_date, { style: "medium" })} />
                <Row label={tx("Type")} value={selectedEvent.event_type} />
                <Row label={tx("ISIN")} value={selectedEvent.isin ?? "—"} mono />
                <Row label={tx("Gross")} value={formatCurrency(selectedEvent.gross_eur, "EUR")} />
                <Row label={tx("Withheld")} value={formatCurrency(selectedEvent.withheld_eur, "EUR")} />
                <Row label={tx("Foreign WHT")} value={formatCurrency(selectedEvent.foreign_wht_eur, "EUR")} />
                {selectedEvent.realised_gain_eur != null && <Row label={tx("Realised gain")} value={formatCurrency(selectedEvent.realised_gain_eur, "EUR")} />}
                <Row label={tx("Source")} value={selectedEvent.source} />
                {selectedEvent.notes && <Row label={tx("Notes")} value={selectedEvent.notes} />}
                <DeleteRow kind="event" id={selectedEvent.id} onDone={() => setSelectedEvent(null)} />
              </div>
            </>
          )}
        </SheetContent>
      </Sheet>
    </Tabs>
  );
}

function Row({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="flex justify-between border-b border-border/50 py-1">
      <span className="text-text-secondary">{label}</span>
      <span className={`text-text-primary ${mono ? "font-mono text-xs" : ""}`}>{value}</span>
    </div>
  );
}
