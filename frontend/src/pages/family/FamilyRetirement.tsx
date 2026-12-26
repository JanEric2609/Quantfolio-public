import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { formatCurrency, formatPercent } from "../../lib/format";
import { useT, type TextKey } from "../../lib/i18n";
import { LineChart } from "../../components/charts/LineChart";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { Input } from "../../components/ui/input";
import { useLevel } from "./familyData";

interface Inputs { age: number; retire_age: number; monthly_need: number; monthly_saving: number; savings: number | null }
export interface Retirement {
  inputs: Inputs | null;
  book_total: number;
  result: {
    target_age: number;
    lasting: number;
    median_out_age: number | null;
    bad_out_age: number | null;
    safe_monthly: number;
    at_retirement: number;
    fan: { age: number; low: number; mid: number; high: number }[];
    variants: { mix: "cash" | "half" | "shares"; lasting: number }[];
    assumptions: { start: number; shares: number; bonds: number; cash: number; real_return: number; volatility: number };
  } | null;
}

const MIX: Record<string, TextKey> = { cash: "rtMixCash", half: "rtMixHalf", shares: "rtMixShares" };

/** A typed amount: "1.500", "1500" and "1500,50" are all fifteen hundred; empty is not a number. */
export function parseAmount(text: string): number | null {
  const clean = text.trim().replace(/[€\s]/g, "").replace(/\.(?=\d{3}(\D|$))/g, "").replace(",", ".");
  if (!clean) return null;
  const value = Number(clean);
  return Number.isFinite(value) && value >= 0 ? value : null;
}

function Field({ label, help, value, onChange, placeholder }: { label: string; help?: string; value: string; onChange: (v: string) => void; placeholder?: string }) {
  return (
    <label className="block space-y-1">
      <span className="block text-base font-medium">{label}</span>
      <Input inputMode="decimal" className="h-11 text-base" value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
      {help ? <span className="block text-sm text-text-secondary">{help}</span> : null}
    </label>
  );
}

function Form({ data, onSaved, onCancel }: { data: Retirement; onSaved: (next: Retirement) => void; onCancel?: () => void }) {
  const { t } = useT();
  const start = data.inputs;
  const text = (v: number | null | undefined) => (v == null ? "" : String(v));
  const [age, setAge] = useState(text(start?.age));
  const [retire, setRetire] = useState(start ? text(start.retire_age) : "67");
  const [need, setNeed] = useState(text(start?.monthly_need));
  const [saving, setSaving] = useState(text(start?.monthly_saving));
  const [savings, setSavings] = useState(text(start?.savings));
  const [error, setError] = useState<TextKey | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    const a = parseAmount(age);
    const r = parseAmount(retire);
    const n = parseAmount(need);
    if (a === null || r === null || n === null || a < 18 || a > 94 || r < 18 || r > 94) return setError("rtInvalid");
    if ([saving, savings].some((v) => v.trim() && parseAmount(v) === null)) return setError("rtBadAmount");
    setError(null);
    setBusy(true);
    try {
      const body = { age: Math.floor(a), retire_age: Math.floor(r), monthly_need: n, monthly_saving: parseAmount(saving) ?? 0, savings: parseAmount(savings) };
      onSaved(await api<Retirement>("/api/me/retirement", { method: "PUT", body: JSON.stringify(body) }));
    } catch {
      setError("failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("rtAge")} value={age} onChange={setAge} />
        <Field label={t("rtRetire")} value={retire} onChange={setRetire} />
        <Field label={t("rtNeed")} help={t("rtNeedHelp")} value={need} onChange={setNeed} />
        <Field label={t("rtSaving")} value={saving} onChange={setSaving} placeholder="0" />
        <Field label={t("rtSavings")} help={t("rtSavingsHelp")} value={savings} onChange={setSavings} placeholder={data.book_total > 0 ? String(Math.round(data.book_total)) : ""} />
      </div>
      {error ? <p role="alert" className="text-danger">{t(error)}</p> : null}
      <div className="flex flex-wrap gap-3">
        <Button type="submit" className="min-h-11" disabled={busy}>{busy ? t("loading") : t("rtShow")}</Button>
        {onCancel ? <Button type="button" variant="outline" className="min-h-11" onClick={onCancel}>{t("cancel")}</Button> : null}
      </div>
    </form>
  );
}

function Answer({ result, full }: { result: NonNullable<Retirement["result"]>; full: boolean }) {
  const { t } = useT();
  const { beginner, expert } = useLevel();
  const euro = (v: number) => formatCurrency(v, { digits: 0 });
  const share = (v: number) => formatPercent(v, { digits: 0 });
  const verdict: TextKey = result.lasting >= 0.9 ? "rtYes" : result.lasting >= 0.7 ? "rtMaybe" : "rtNo";
  const tone = result.lasting >= 0.9 ? "text-success" : result.lasting >= 0.7 ? "text-warn" : "text-danger";
  const a = result.assumptions;
  const line = (key: TextKey, pick: (r: (typeof result.fan)[number]) => number) => ({
    name: t(key),
    data: result.fan.map((r) => [String(r.age), pick(r)] as [string, number]),
  });
  return (
    <div className="space-y-4">
      <div>
        <p className={`text-2xl font-semibold ${tone}`}>{t(verdict)}</p>
        {/* Rounded down: 99.9 % is not "100 of 100". */}
        <p className="text-base">{t("rtLasts").replace("{n}", String(Math.floor(result.lasting * 100))).replace("{age}", String(result.target_age))}</p>
      </div>
      {full && (
        <>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-lg border border-border p-3">
          <p className="text-sm text-text-secondary">{t("rtSafe")}</p>
          <p className="text-2xl font-semibold tabular-nums">{euro(result.safe_monthly)} <span className="text-base font-normal">{t("rtPerMonth")}</span></p>
        </div>
        <div className="rounded-lg border border-border p-3">
          <p className="text-sm text-text-secondary">{t("rtAtRetire")}</p>
          <p className="text-2xl font-semibold tabular-nums">{euro(result.at_retirement)}</p>
        </div>
      </div>
      <p>{result.bad_out_age === null ? t("rtBadNever") : t("rtBadAge").replace("{age}", String(result.bad_out_age))}</p>
      <div className="space-y-2">
        <h3 className="font-medium">{t("rtCompare")}</h3>
        <ul className="divide-y divide-border">
          {[{ mix: "now", lasting: result.lasting }, ...result.variants].map((v) => (
            <li key={v.mix} className="flex justify-between gap-3 py-2">
              <span>{t(MIX[v.mix] ?? "rtMixNow")}</span>
              <span className="shrink-0 tabular-nums">{Math.floor(v.lasting * 100)} {t("rtOf100")}</span>
            </li>
          ))}
        </ul>
        <p className="text-sm text-text-secondary">{t("rtCompareNote")}</p>
      </div>
      {!beginner && (
        <LineChart
          height={240}
          xType="category"
          ariaLabel={t("rtChart")}
          series={[line("anHigh", (r) => r.high), line("anMid", (r) => r.mid), line("anLow", (r) => r.low)]}
          yFormat={euro}
        />
      )}
      <p className="text-sm text-text-secondary">
        {t("rtNote")} {t("rtAssume")}: {share(a.shares)} {t("rtShares")}, {share(a.bonds)} {t("rtBonds")}, {share(a.cash)} {t("rtCash")}
        {expert ? `; ${formatPercent(a.real_return, { digits: 1 })} ${t("rtReturn")}, ${formatPercent(a.volatility, { digits: 1 })} ${t("rtSwing")}` : ""}.
      </p>
        </>
      )}
    </div>
  );
}

/** "Will my money last through retirement?", answered on the overview from the member's own figures. */
export function FamilyRetirement() {
  const { t } = useT();
  const queryClient = useQueryClient();
  const q = useQuery({ queryKey: ["family-retirement"], queryFn: () => api<Retirement>("/api/me/retirement"), staleTime: 3600_000 });
  const [editing, setEditing] = useState(false);
  const [open, setOpen] = useState(false);
  if (!q.data) return q.isError ? <p role="alert">{t("failed")}</p> : null;
  const { result, inputs } = q.data;
  // Kept small until asked for: it is one question among several, not the main thing on the overview.
  const form = editing;
  return (
    <Card>
      <CardHeader>
        <CardTitle as="h2">{t("rtTitle")}</CardTitle>
        {(form || !result) && <p className="text-sm text-text-secondary">{t("rtIntro")}</p>}
      </CardHeader>
      <CardContent className="space-y-4">
        {form ? (
          <Form
            data={q.data}
            onSaved={(next) => {
              queryClient.setQueryData(["family-retirement"], next);
              setEditing(false);
              setOpen(true);
            }}
            onCancel={() => setEditing(false)}
          />
        ) : !inputs || !result ? (
          <Button variant="outline" className="min-h-11" onClick={() => setEditing(true)}>{t("rtOpen")}</Button>
        ) : (
          <>
            <Answer result={result} full={open} />
            <div className="flex flex-wrap gap-3">
              <Button variant="outline" className="min-h-11" aria-expanded={open} onClick={() => setOpen(!open)}>{t(open ? "rtLess" : "rtMore")}</Button>
              {open && <Button variant="outline" className="min-h-11" onClick={() => setEditing(true)}>{t("rtEdit")}</Button>}
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
