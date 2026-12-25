import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { formatCurrency, formatDate, formatNumber, formatPercent } from "../../lib/format";
import { useMe, useSavePreferences, useT, type TextKey } from "../../lib/i18n";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { Input } from "../../components/ui/input";
import { HoldingForm } from "./HoldingForm";
import { LevelPicker } from "./LevelPicker";
import { FamilyCrash } from "./FamilyCrash";
import { FamilyRetirement } from "./FamilyRetirement";
import { FamilyPasskeys } from "./FamilyPasskeys";
import { SessionList } from "../settings/components/SessionList";
import { BrokerPicker } from "./BrokerPicker";
import { DkbConnect } from "./DkbConnect";
import { SectionPicker } from "./SectionPicker";
import { FundFees } from "../../components/portfolio/FundFees";
import { DataExport } from "../../components/portfolio/DataExport";
import { costBasis, isSynced, shareByType, useDividends, useFamilyHoldings, useLevel, useWatchlist, useWealth } from "./familyData";
import { GlossaryTooltip } from "../../components/composed/GlossaryTooltip";
import { useTx } from "../../lib/pageText";

function Loading() {
  const { t } = useT();
  return <p className="text-text-secondary">{t("loading")}</p>;
}

function Title({ children }: { children: React.ReactNode }) {
  return <h1 className="font-display text-2xl font-semibold sm:text-3xl">{children}</h1>;
}

const TYPE_KEY: Record<string, TextKey> = { etf: "typeEtf", stock: "typeStock", other: "typeOther",
  bonds: "typeBonds", money_market: "typeMoneyMarket", commodities: "typeCommodities", crypto: "typeCrypto",
  real_estate: "typeRealEstate", derivatives: "typeDerivatives" };

export function FamilyOverview() {
  const { t } = useT();
  const { data: me } = useMe();
  const usesDkb = (me?.preferences.brokers ?? []).includes("dkb");
  const { beginner, expert } = useLevel();
  const wealth = useWealth();
  const holdings = useFamilyHoldings();
  const dkb = useQuery({ queryKey: ["family-dkb"], queryFn: () => api<{ connected: boolean }>("/api/me/dkb"), enabled: usesDkb });
  const dkbReady = dkb.data?.connected === true;
  if (wealth.isLoading || holdings.isLoading) return <Loading />;
  if (wealth.isError || !wealth.data) return <p role="alert">{t("failed")}</p>;
  const total = wealth.data.total_value;
  const cash = wealth.data.cash_value ?? 0;
  const invested = costBasis(wealth.data.positions ?? [], holdings.data ?? [], wealth.data.uncounted_positions);
  const gain = invested === null ? null : (wealth.data.security_value ?? total) - invested;
  const empty = (wealth.data.positions ?? []).length === 0 && cash <= 0;
  return (
    <>
      <Title>{t("navOverview")}</Title>
      {empty ? (
        <Card>
          <CardContent className="space-y-4 p-6">
            <p>{t(usesDkb && dkbReady ? "emptyDkbReady" : "emptyHoldings")}</p>
            <div className="flex flex-wrap gap-3">
              {usesDkb && (
                <Button asChild className="min-h-11">
                  <Link to="/family/settings">{t(dkbReady ? "dkbUpdate" : "dkbTitle")}</Link>
                </Button>
              )}
              <Button asChild className="min-h-11" variant={usesDkb ? "outline" : "default"}>
                <Link to="/family/holdings">{t("addFirst")}</Link>
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-3">
            <Card>
              <CardHeader><CardTitle as="h2" className="text-base font-medium text-text-secondary">{t("totalValue")}</CardTitle></CardHeader>
              <CardContent>
                <p className="text-3xl font-semibold tabular-nums">{formatCurrency(total)}</p>
                {beginner && <p className="mt-1 text-sm text-text-secondary">{t("totalValueHelp")}</p>}
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle as="h2" className="text-base font-medium text-text-secondary">{t("invested")}</CardTitle></CardHeader>
              <CardContent><p className="text-3xl font-semibold tabular-nums">{formatCurrency(invested)}</p></CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle as="h2" className="text-base font-medium text-text-secondary"><GlossaryTooltip k="gain">{t("gain")}</GlossaryTooltip></CardTitle></CardHeader>
              <CardContent>
                <p className={`text-3xl font-semibold tabular-nums ${gain === null ? "" : gain >= 0 ? "text-success" : "text-danger"}`}>{formatCurrency(gain, { signed: true })}</p>
                {!beginner && gain !== null && invested ? (
                  <p className="mt-1 text-sm tabular-nums text-text-secondary">{formatPercent(gain / invested, { digits: 1, signed: true })} {t("sincePurchase")}</p>
                ) : (
                  <p className="mt-1 text-sm text-text-secondary">{t(gain === null ? "gainUnknown" : "gainHelp")}</p>
                )}
              </CardContent>
            </Card>
          </div>
          {cash > 0 && (
            <p>
              {t("cashInAccount")}: <span className="font-semibold tabular-nums">{formatCurrency(cash)}</span>
            </p>
          )}
          <FamilyRetirement />
          <FamilyCrash />
          {!beginner && (wealth.data.positions ?? []).length > 1 && (
            <Card>
              <CardHeader><CardTitle as="h2">{t("largest")}</CardTitle></CardHeader>
              <CardContent className="divide-y divide-border">
                {[...wealth.data.positions].sort((a, b) => b.current_value - a.current_value).slice(0, expert ? undefined : 5).map((p) => (
                  <div key={p.id} className="flex items-baseline justify-between gap-3 py-2">
                    <span className="min-w-0 break-words">{p.name ?? p.symbol}</span>
                    <span className="shrink-0 tabular-nums">
                      {formatPercent(p.current_value / Math.max(1, wealth.data.security_value ?? total), { digits: 0 })} · {formatCurrency(p.current_value)}
                    </span>
                  </div>
                ))}
              </CardContent>
            </Card>
          )}
          <Card>
            <CardHeader><CardTitle as="h2">{t("split")}</CardTitle></CardHeader>
            <CardContent className="space-y-3">
              {shareByType(wealth.data.positions).map((row) => (
                <div key={row.type}>
                  <div className="flex justify-between text-sm">
                    <span>{row.type === "etf" ? <GlossaryTooltip k="etf" iconOnly>{t("typeEtf")}</GlossaryTooltip> : TYPE_KEY[row.type] ? t(TYPE_KEY[row.type]) : row.type}</span>
                    <span className="tabular-nums">{formatPercent(row.share, { digits: 0 })} · {formatCurrency(row.value)}</span>
                  </div>
                  <div className="mt-1 h-2 rounded-full bg-surface-2">
                    <div className="h-2 rounded-full bg-accent" style={{ width: `${Math.round(row.share * 100)}%` }} />
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>
        </>
      )}
      {/* Someone with nothing entered yet can still work out retirement from a savings figure. */}
      {empty && <FamilyRetirement />}
      {beginner && <p className="text-sm text-text-secondary">{t("priceNote")}</p>}
    </>
  );
}

export function FamilyHoldings() {
  const { t, lang } = useT();
  const wealth = useWealth();
  const { beginner, expert } = useLevel();
  const holdings = useFamilyHoldings();
  const securities = (wealth.data?.positions ?? []).reduce((sum, p) => sum + p.current_value, 0);
  /** Price paid for this line, when the bank or the person gave one. */
  const paid = (id: string, isin?: string | null) => {
    const h = (holdings.data ?? []).find((x) => x.id === id || (!!isin && x.isin === isin));
    return h?.avg_buy_price != null ? Number(h.avg_buy_price) : null;
  };
  const queryClient = useQueryClient();
  const [failed, setFailed] = useState(false);
  const [asked, setAsked] = useState<string | null>(null);
  const remove = async (id: string) => {
    setAsked(null);
    setFailed(false);
    try {
      await api(`/api/portfolio/holdings/${id}`, { method: "DELETE" });
    } catch {
      setFailed(true);
    }
    await queryClient.invalidateQueries({ queryKey: ["family-wealth"] });
    await queryClient.invalidateQueries({ queryKey: ["family-holdings"] });
  };
  const rows = [...(wealth.data?.positions ?? []), ...(wealth.data?.uncounted_positions ?? [])];
  const twins = new Set((wealth.data?.uncounted_positions ?? []).map((p) => p.id));
  return (
    <>
      <Title>{t("navHoldings")}</Title>
      {wealth.isLoading ? <Loading /> : rows.length === 0 ? (
        <p className="text-text-secondary">{t("emptyHoldings")}</p>
      ) : (
        <Card>
          <CardContent className="divide-y divide-border p-0">
            {rows.map((p) => (
              <div key={p.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 px-4 py-3">
                <div className="min-w-0 flex-1 basis-48">
                  <p className="break-words font-medium">{p.name ?? p.symbol}</p>
                  <p className="text-sm text-text-secondary">
                    {t("colQty")}: {formatNumber(p.quantity, { minDigits: 0, digits: 6 })}
                    {isSynced(p) && p.broker ? ` · ${p.broker}` : ""}
                    {!beginner && !twins.has(p.id) && securities > 0 ? ` · ${t("shareOfAll")} ${formatPercent(p.current_value / securities, { digits: 0 })}` : ""}
                  </p>
                  {expert && (
                    <p className="text-sm text-text-secondary">
                      {[p.isin, paid(p.id, p.isin) !== null ? `${t("paidPrice")} ${formatCurrency(paid(p.id, p.isin))}` : null].filter(Boolean).join(" · ")}
                    </p>
                  )}
                  {twins.has(p.id) && <p className="text-sm text-warn">{t("alsoFromBank")}</p>}
                </div>
                <div className="ml-auto flex items-center gap-3">
                  <span className="text-right tabular-nums">
                    {formatCurrency(p.current_value)}
                    {!beginner && !twins.has(p.id) && paid(p.id, p.isin) ? (
                      <span className={`block text-sm ${p.current_value >= paid(p.id, p.isin)! * p.quantity ? "text-success" : "text-danger"}`}>
                        {formatPercent(p.current_value / (paid(p.id, p.isin)! * p.quantity) - 1, { digits: 1, signed: true })}
                      </span>
                    ) : null}
                  </span>
                  {/* What the bank reports can only change at the bank. */}
                  {!isSynced(p) && asked !== p.id && <Button variant="ghost" className="min-h-11" onClick={() => setAsked(p.id)}>{t("remove")}</Button>}
                </div>
                {asked === p.id && (
                  <div role="group" aria-label={t("removeAsk")} className="flex w-full flex-wrap items-center justify-end gap-3">
                    <span>{t("removeAsk")}</span>
                    <Button variant="outline" className="min-h-11" onClick={() => setAsked(null)}>{t("cancel")}</Button>
                    <Button variant="destructive" className="min-h-11" onClick={() => void remove(p.id)}>{t("removeYes")}</Button>
                  </div>
                )}
              </div>
            ))}
          </CardContent>
        </Card>
      )}
      {failed && <p role="alert" className="text-sm text-danger">{t("failed")}</p>}
      <FundFees positions={wealth.data?.positions ?? []} lang={lang} />
      <Card>
        <CardHeader><CardTitle as="h2">{t("add")}</CardTitle></CardHeader>
        <CardContent><HoldingForm /></CardContent>
      </Card>
    </>
  );
}

export function FamilyDividends() {
  const { t } = useT();
  const { data, isLoading, isError } = useDividends();
  const { beginner } = useLevel();
  const wealth = useWealth();
  if (isLoading) return <Loading />;
  if (isError || !data) return <p role="alert">{t("failed")}</p>;
  const received = data.received_12m_eur ?? data.received_last_12m_eur ?? null;
  return (
    <>
      <Title>{t("navDividends")}</Title>
      <div className="grid gap-4 sm:grid-cols-3">
        <Card>
          <CardHeader><CardTitle as="h2" className="text-base font-medium text-text-secondary"><GlossaryTooltip k="dividend">{t("nextPayout")}</GlossaryTooltip></CardTitle></CardHeader>
          <CardContent>
            {data.next ? (
              <>
                <p className="text-2xl font-semibold tabular-nums">{formatCurrency(data.next.amount_eur)}</p>
                <p className="text-sm text-text-secondary">{data.next.name ?? data.next.ticker} · {formatDate(data.next.ex_date)}</p>
              </>
            ) : (
              <p className="text-text-secondary">{t("noPayouts")}</p>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle as="h2" className="text-base font-medium text-text-secondary">{t("receivedYear")}</CardTitle></CardHeader>
          <CardContent><p className="text-2xl font-semibold tabular-nums">{formatCurrency(received)}</p></CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle as="h2" className="text-base font-medium text-text-secondary">{t("nextYear")}</CardTitle></CardHeader>
          <CardContent>
            <p className="text-2xl font-semibold tabular-nums">{formatCurrency(data.next_12m_total_eur)}</p>
            {!beginner && data.next_12m_total_eur && wealth.data?.security_value ? (
              <p className="text-sm text-text-secondary">{t("divYield")} {formatPercent(data.next_12m_total_eur / wealth.data.security_value, { digits: 1 })}</p>
            ) : null}
          </CardContent>
        </Card>
      </div>
      {data.upcoming.length > 0 && (
        <Card>
          <CardContent className="divide-y divide-border p-0">
            {data.upcoming.map((p) => (
              <div key={`${p.ticker}-${p.ex_date}`} className="flex justify-between px-4 py-3">
                <span>{p.name ?? p.ticker}</span>
                <span className="tabular-nums">{formatDate(p.ex_date)} · {formatCurrency(p.amount_eur)}</span>
              </div>
            ))}
          </CardContent>
        </Card>
      )}
      <p className="text-sm text-text-secondary">{t("estimateNote")}</p>
    </>
  );
}

export function FamilyWatchlist() {
  const { t } = useT();
  const { data, isLoading } = useWatchlist();
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [ticker, setTicker] = useState("");
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["family-watchlist"] });
  const add = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!name.trim()) return;
    await api("/api/portfolio/watchlist", { method: "POST", body: JSON.stringify({ name: name.trim(), ticker: ticker.trim() || null }) });
    setName("");
    setTicker("");
    await refresh();
  };
  const remove = async (id: string) => {
    await api(`/api/portfolio/watchlist/${id}`, { method: "DELETE" });
    await refresh();
  };
  return (
    <>
      <Title>{t("navWatchlist")}</Title>
      {isLoading ? <Loading /> : (data ?? []).length === 0 ? <p className="text-text-secondary">{t("watchEmpty")}</p> : (
        <Card>
          <CardContent className="divide-y divide-border p-0">
            {data?.map((w) => (
              <div key={w.id} className="flex items-center justify-between px-4 py-3">
                <span>{w.name}{w.ticker ? ` (${w.ticker})` : ""}</span>
                <Button variant="ghost" size="sm" onClick={() => void remove(w.id)}>{t("remove")}</Button>
              </div>
            ))}
          </CardContent>
        </Card>
      )}
      <form onSubmit={add} className="flex flex-wrap gap-3">
        <Input aria-label={t("fName")} className="max-w-xs" value={name} onChange={(e) => setName(e.target.value)} placeholder={t("fNameHint")} />
        <Input aria-label={t("fTicker")} className="max-w-xs" value={ticker} onChange={(e) => setTicker(e.target.value)} placeholder={t("fTickerHint")} />
        <Button type="submit" disabled={!name.trim()}>{t("add")}</Button>
      </form>
    </>
  );
}

const GLOSSARY: [TextKey, TextKey][] = [
  ["gEtfT", "gEtfD"], ["gDivT", "gDivD"], ["gRiskT", "gRiskD"], ["gSpreadT", "gSpreadD"], ["gGainT", "gGainD"],
];

export function FamilyLearn() {
  const { t } = useT();
  const { beginner, expert } = useLevel();
  const entries = [
    ...GLOSSARY,
    ...(beginner ? [] : ([["gTerT", "gTerD"], ["gDivsT", "gDivsD"]] as [TextKey, TextKey][])),
    ...(expert ? ([["gVolT", "gVolD"], ["gSharpeT", "gSharpeD"]] as [TextKey, TextKey][]) : []),
  ];
  return (
    <>
      <Title>{t("navLearn")}</Title>
      <p className="text-text-secondary">{t("learnIntro")}</p>
      <div className="space-y-4">
        {entries.map(([title, body]) => (
          <Card key={title}>
            <CardHeader><CardTitle as="h2">{t(title)}</CardTitle></CardHeader>
            <CardContent className="text-base leading-relaxed">{t(body)}</CardContent>
          </Card>
        ))}
      </div>
    </>
  );
}

export function FamilySettings() {
  const tx = useTx();
  const { t, lang } = useT();
  const { data } = useMe();
  const save = useSavePreferences();
  const [saved, setSaved] = useState(false);
  if (!data) return <Loading />;
  const apply = async (patch: Parameters<typeof save>[0]) => {
    await save(patch);
    setSaved(true);
  };
  return (
    <>
      <Title>{t("navSettings")}</Title>
      <Card>
        <CardHeader><CardTitle as="h2">{t("language")}</CardTitle></CardHeader>
        <CardContent className="flex gap-3">
          {(["de", "en"] as const).map((l) => (
            <Button key={l} variant={lang === l ? "default" : "outline"} onClick={() => void apply({ language: l })}>
              {l === "de" ? tx("Deutsch") : tx("English")}
            </Button>
          ))}
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle as="h2">{t("lvlTitle")}</CardTitle></CardHeader>
        <CardContent><LevelPicker value={data.preferences.knowledge_level} onChange={(knowledge_level) => void apply({ knowledge_level })} lang={lang} /></CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle as="h2">{t("banksTitle")}</CardTitle></CardHeader>
        <CardContent><BrokerPicker value={data.preferences.brokers ?? []} onChange={(brokers) => void apply({ brokers })} lang={lang} /></CardContent>
      </Card>
      {(data.preferences.brokers ?? []).includes("dkb") && <DkbConnect />}
      <Card>
        <CardHeader><CardTitle as="h2">{t("sectionsTitle")}</CardTitle></CardHeader>
        <CardContent><SectionPicker value={data.preferences.sections} onChange={(sections) => void apply({ sections })} /></CardContent>
      </Card>
      <FamilyPasskeys />
      <SessionList />
      <DataExport lang={lang} />
      <p>
        <Link to="/family/help" className="inline-flex min-h-11 items-center underline">{t("helpTitle")}</Link>
      </p>
      {saved && <p role="status" className="text-sm text-success">{t("saved")}</p>}
    </>
  );
}
