import { useTx } from "../../../lib/pageText";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../../lib/api";
import { formatDate } from "../../../lib/format";
import { Button } from "../../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../../components/ui/card";
import { Input } from "../../../components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../../../components/ui/select";

interface Period {
  id: string;
  country: string;
  valid_from: string;
  valid_to: string | null;
}

const COUNTRIES = [
  { value: "DE", label: "Germany" },
  { value: "NL", label: "Netherlands" },
];

/** Tax residency periods: which country's rules apply from which date. Estimate only. */
export function ResidencyCard() {
  const tx = useTx();
  const queryClient = useQueryClient();
  const [country, setCountry] = useState("DE");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const periods = useQuery({
    queryKey: ["tax", "residency"],
    queryFn: () => api<{ periods: Period[] }>("/api/tax/residency"),
  });
  const add = useMutation({
    mutationFn: () =>
      api("/api/tax/residency", {
        method: "POST",
        body: JSON.stringify({ country, valid_from: from || null, valid_to: to || null }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["tax"] });
      setFrom("");
      setTo("");
      toast.success(tx("Residency period added"));
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const rows = periods.data?.periods ?? [];
  const today = new Date().toLocaleDateString("sv");
  const badRange = !!to && to < (from || today);
  return (
    <Card className="border-border bg-surface">
      <CardHeader>
        <CardTitle>{tx("Tax residency")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {periods.isError ? (
          <p role="alert" className="text-sm text-danger">{tx("Couldn't load residency periods.")}</p>
        ) : periods.isPending ? (
          <p className="text-sm text-text-muted">{tx("Loading…")}</p>
        ) : rows.length === 0 ? (
          <p className="text-sm text-text-muted">{tx("No periods recorded: Germany is assumed.")}</p>
        ) : (
          <ul className="divide-y divide-border text-sm" aria-label={tx("Residency periods")}>
            {rows.map((p) => (
              <li key={p.id} className="flex justify-between py-1.5">
                <span>{tx(COUNTRIES.find((c) => c.value === p.country)?.label ?? p.country)}</span>
                <span className="font-mono text-text-secondary">
                  {formatDate(p.valid_from)} – {p.valid_to ? formatDate(p.valid_to) : tx("now")}
                </span>
              </li>
            ))}
          </ul>
        )}
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            add.mutate();
          }}
        >
          <Select value={country} onValueChange={setCountry}>
            <SelectTrigger aria-label={tx("Residency country")} className="w-36"><SelectValue /></SelectTrigger>
            <SelectContent>{COUNTRIES.map((c) => <SelectItem key={c.value} value={c.value}>{tx(c.label)}</SelectItem>)}</SelectContent>
          </Select>
          <Input aria-label={tx("Valid from")} type="date" value={from} onChange={(e) => setFrom(e.target.value)} className="w-40" />
          <Input aria-label={tx("Valid to")} type="date" value={to} onChange={(e) => setTo(e.target.value)} className="w-40" />
          <Button type="submit" size="sm" disabled={add.isPending || badRange}>{tx("Add period")}</Button>
        </form>
        <p className="text-xs text-text-muted">{tx('Estimate. Not tax advice. Leave "valid from" empty for today.')}</p>
      </CardContent>
    </Card>
  );
}
