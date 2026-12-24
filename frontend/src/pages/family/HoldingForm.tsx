import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { useT, type TextKey } from "../../lib/i18n";
import { comma, decimal } from "../../lib/formInput";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";

interface Suggestion { isin: string | null; ticker: string | null; name: string; asset_type: string; currency: string }

/** Add one holding: name, symbol, how many, price paid. Used by the wizard and the investments page. */
export function HoldingForm({ onAdded }: { onAdded?: () => void }) {
  const { t } = useT();
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [ticker, setTicker] = useState("");
  const [quantity, setQuantity] = useState("");
  const [price, setPrice] = useState("");
  const [type, setType] = useState("etf");
  const [isin, setIsin] = useState<string | null>(null);
  // The name of the suggestion that was picked: typing it must not open the list again.
  const [picked, setPicked] = useState<string | null>(null);
  const [currency, setCurrency] = useState("EUR");
  const [options, setOptions] = useState<Suggestion[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<TextKey | null>(null);

  // Suggest funds and shares while the name is typed; a pick fills the other fields.
  useEffect(() => {
    const term = name.trim();
    if (term.length < 2 || term === picked) {
      setOptions([]);
      return;
    }
    let stale = false;
    const timer = setTimeout(() => {
      api<Suggestion[]>(`/api/portfolio/instrument-search?q=${encodeURIComponent(term)}`)
        .then((rows) => { if (!stale) setOptions(Array.isArray(rows) ? rows : []); })
        .catch(() => { if (!stale) setOptions([]); });
    }, 250);
    return () => { stale = true; clearTimeout(timer); };
  }, [name, picked]);

  const pick = (o: Suggestion) => {
    setName(o.name);
    setPicked(o.name.trim());
    setTicker(o.ticker ?? "");
    setIsin(o.isin);
    setCurrency(o.currency || "EUR");
    // A bond or a crypto product is not a fund: keeping the default "etf" would tax it as one.
    setType(o.asset_type === "etf" || o.asset_type === "fund" ? "etf" : o.asset_type === "stock" ? "stock" : "other");
    setOptions([]);
  };

  const valid = name.trim() !== "" && decimal(quantity) > 0 && decimal(price) >= 0 && price !== "";

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!valid) return;
    setBusy(true);
    setError(null);
    try {
      await api("/api/portfolio/holdings", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim(),
          isin,
          currency,
          ticker: ticker.trim() || null,
          asset_type: type,
          quantity: comma(quantity),
          avg_buy_price: comma(price),
        }),
      });
      setName("");
      setTicker("");
      setIsin(null);
      setPicked(null);
      setCurrency("EUR");
      setQuantity("");
      setPrice("");
      await queryClient.invalidateQueries({ queryKey: ["family-wealth"] });
      await queryClient.invalidateQueries({ queryKey: ["family-holdings"] });
      onAdded?.();
    } catch (e) {
      setError(/already a holding/i.test((e as Error).message) ? "alreadyListed" : "failed");
    } finally {
      setBusy(false);
    }
  };

  const field = "space-y-1 text-sm";
  return (
    <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
      <label className={field}>
        {t("fName")}
        <Input value={name} onChange={(e) => { setName(e.target.value); setIsin(null); setPicked(null); }} placeholder={t("fNameHint")} />
        {options.length > 0 && (
          <ul aria-label={t("fSuggest")} className="rounded-md border border-border bg-surface">
            {options.map((o) => (
              <li key={`${o.isin}-${o.ticker}`}>
                <button type="button" onClick={() => pick(o)} className="flex min-h-11 w-full items-center justify-between gap-3 px-3 text-left text-base hover:bg-surface-2">
                  <span className="min-w-0 truncate">{o.name}</span>
                  <span className="shrink-0 text-sm text-text-secondary">{o.ticker ?? o.isin}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </label>
      <label className={field}>
        {t("fTicker")}
        <Input value={ticker} onChange={(e) => setTicker(e.target.value)} placeholder={t("fTickerHint")} />
      </label>
      <label className={field}>
        {t("fQuantity")}
        <Input inputMode="decimal" value={quantity} onChange={(e) => setQuantity(e.target.value)} />
      </label>
      <label className={field}>
        {t("fPrice")}
        <Input inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} />
      </label>
      <label className={field}>
        {t("fType")}
        <select value={type} onChange={(e) => setType(e.target.value)} className="h-11 w-full rounded-md border border-border bg-surface px-3 text-base">
          <option value="etf">{t("typeEtf")}</option>
          <option value="stock">{t("typeStock")}</option>
          <option value="other">{t("typeOther")}</option>
        </select>
      </label>
      <div className="flex items-end gap-3">
        <Button type="submit" disabled={!valid || busy}>
          {t("add")}
        </Button>
        {error && <span role="alert" className="text-sm text-danger">{t(error)}</span>}
      </div>
    </form>
  );
}
