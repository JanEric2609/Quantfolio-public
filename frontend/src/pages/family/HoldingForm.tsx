import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { useT } from "../../lib/i18n";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";

/** Add one holding: name, symbol, how many, price paid. Used by the wizard and the investments page. */
export function HoldingForm({ onAdded }: { onAdded?: () => void }) {
  const { t } = useT();
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [ticker, setTicker] = useState("");
  const [quantity, setQuantity] = useState("");
  const [price, setPrice] = useState("");
  const [type, setType] = useState("etf");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);

  const valid = name.trim() !== "" && Number(quantity.replace(",", ".")) > 0 && Number(price.replace(",", ".")) >= 0 && price !== "";

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!valid) return;
    setBusy(true);
    setError(false);
    try {
      await api("/api/portfolio/holdings", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim(),
          ticker: ticker.trim() || null,
          asset_type: type,
          quantity: quantity.replace(",", "."),
          avg_buy_price: price.replace(",", "."),
        }),
      });
      setName("");
      setTicker("");
      setQuantity("");
      setPrice("");
      await queryClient.invalidateQueries({ queryKey: ["family-wealth"] });
      await queryClient.invalidateQueries({ queryKey: ["family-holdings"] });
      onAdded?.();
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  };

  const field = "space-y-1 text-sm";
  return (
    <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
      <label className={field}>
        {t("fName")}
        <Input value={name} onChange={(e) => setName(e.target.value)} placeholder={t("fNameHint")} />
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
        <select value={type} onChange={(e) => setType(e.target.value)} className="h-10 w-full rounded-md border border-border bg-surface px-3 text-base">
          <option value="etf">{t("typeEtf")}</option>
          <option value="stock">{t("typeStock")}</option>
          <option value="other">{t("typeOther")}</option>
        </select>
      </label>
      <div className="flex items-end gap-3">
        <Button type="submit" disabled={!valid || busy}>
          {t("add")}
        </Button>
        {error && <span role="alert" className="text-sm text-danger">{t("failed")}</span>}
      </div>
    </form>
  );
}
