import { useEffect } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Printer } from "lucide-react";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { api } from "../../lib/api";
import { formatDate, formatPercent } from "../../lib/format";

interface Named { name: string; weight: number }
export interface Spotlight {
  generated_at: string;
  footer: string;
  market: {
    available: boolean;
    regime: string | null;
    regime_since: string | null;
    vix: number | null;
    stress_level: string | null;
    stress_percentile: number | null;
  };
  discover: {
    available: boolean;
    open_calls?: number;
    up_since_call?: number;
    down_since_call?: number;
    top_calls?: { symbol: string; conviction: number; move: number | null; resolve_at: string | null }[];
    track_record?: {
      benchmark: string;
      resolved: number;
      hit_rate: number | null;
      mean_excess_return: number | null;
      independent_windows: number;
      min_independent_windows: number;
      next_resolve_at: string | null;
      enough: boolean;
    };
  };
  book: { available: boolean; top_currency?: Named | null; top_country?: Named | null; top_sector?: Named | null };
  context?: {
    available: boolean;
    month?: number;
    seasonality?: { index: string; month: number; years: number; up_share: number; median: number }[];
    positioning?: { key: string; label: string; group: string; side: string; net_share: number; percentile: number; as_of: string; weeks: number }[];
  };
}

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

const PRINTING = "printing-spotlight";

function signed(value: number): string {
  return `${value >= 0 ? "+" : ""}${formatPercent(value)}`;
}

function Block({ title, to, children }: { title: string; to: string; children: React.ReactNode }) {
  return (
    <section aria-label={title} className="min-w-0 space-y-1.5">
      <h3 className="text-xs font-semibold uppercase tracking-wider text-text-secondary">
        <Link to={to} className="hover:text-accent hover:underline">{title}</Link>
      </h3>
      <div className="space-y-1 text-sm text-text-primary">{children}</div>
    </section>
  );
}

function MarketBlock({ m }: { m: Spotlight["market"] }) {
  if (!m.available) return <p className="text-text-muted">The market state could not be read.</p>;
  return (
    <>
      <p>
        Regime: <strong>{m.regime ?? "not read"}</strong>
        {m.regime_since ? <span className="text-text-secondary"> since {formatDate(m.regime_since)}</span> : null}
      </p>
      {m.stress_level && (
        <p>
          Euro-area stress: <strong>{m.stress_level}</strong>
          {m.stress_percentile !== null && (
            <span className="text-text-secondary"> (higher than {Math.round(m.stress_percentile * 100)} % of the last five years)</span>
          )}
        </p>
      )}
      {m.vix !== null && <p className="text-text-secondary">VIX {m.vix.toFixed(1)}</p>}
    </>
  );
}

function DiscoverBlock({ d }: { d: Spotlight["discover"] }) {
  const tr = d.track_record;
  if (!d.available) return <p className="text-text-muted">Discover could not be read.</p>;
  return (
    <>
      <p>
        <strong>{d.open_calls ?? 0}</strong> open calls
        {(d.up_since_call ?? 0) + (d.down_since_call ?? 0) > 0 && (
          <span className="text-text-secondary"> ({d.up_since_call} up, {d.down_since_call} down since the call)</span>
        )}
      </p>
      {(d.top_calls ?? []).length > 0 && (
        <ul className="text-text-secondary">
          {(d.top_calls ?? []).map((c) => (
            <li key={c.symbol}>
              <Link to={`/research/stocks/${encodeURIComponent(c.symbol)}`} className="font-medium text-text-primary hover:text-accent hover:underline">{c.symbol}</Link>
              {" "}conviction {Math.round(c.conviction * 100)} %{c.move !== null ? `, ${signed(c.move)} so far` : ""}
            </li>
          ))}
        </ul>
      )}
      {tr && (
        <p className="text-text-secondary">
          Track record against {tr.benchmark}:{" "}
          {tr.resolved === 0
            ? "no call has finished yet."
            : `${tr.resolved} finished, ${tr.hit_rate !== null ? `${Math.round(tr.hit_rate * 100)} % beat it` : "hit rate not yet known"}${
                tr.mean_excess_return !== null ? `, mean ${signed(tr.mean_excess_return)}` : ""}.`}
          {!tr.enough && ` Too early to tell skill from luck (${tr.independent_windows} of ${tr.min_independent_windows} independent windows).`}
        </p>
      )}
    </>
  );
}

function BookBlock({ b }: { b: Spotlight["book"] }) {
  if (!b.available) return <p className="text-text-muted">No book to read yet.</p>;
  const rows = [b.top_currency, b.top_country, b.top_sector].filter((r): r is Named => !!r);
  if (rows.length === 0) return <p className="text-text-muted">The exposures are not classified yet.</p>;
  return <p>Biggest exposures: {rows.map((r) => `${r.name} ${Math.round(r.weight * 100)} %`).join(", ")}.</p>;
}

/** Calendar and positioning: descriptions of the past and of who holds what, never a signal. */
function ContextBlock({ c }: { c: NonNullable<Spotlight["context"]> }) {
  const seasons = c.seasonality ?? [];
  const positions = c.positioning ?? [];
  return (
    <section aria-label="Context" className="min-w-0 space-y-1.5 md:col-span-3">
      <h3 className="text-xs font-semibold uppercase tracking-wider text-text-secondary">Context only (describes the past, not a forecast)</h3>
      <ul className="space-y-1 text-sm text-text-secondary">
        {seasons.map((x) => (
          <li key={x.index}>
            {x.index}: {MONTHS[x.month - 1]} rose in {Math.round(x.up_share * 100)} % of the last {x.years} years, median {signed(x.median)}.
          </li>
        ))}
        {positions.map((x) => (
          <li key={x.key}>
            {x.label}: {x.group} {x.side}, {formatPercent(Math.abs(x.net_share), { digits: 1 })} of open interest, {positionRange(x)}. As of{" "}
            {formatDate(x.as_of)}, CFTC.
          </li>
        ))}
      </ul>
    </section>
  );
}

/** The week at a glance, read from what the screens already show. Print it to get the PDF. */
const ordinal = (n: number) => `${n}${n % 100 >= 11 && n % 100 <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[n % 10] ?? "th"}`;

/** Where today's reading sits in the last years, in plain words: near an extreme, or in the middle. */
export function positionRange(x: { side: string; percentile: number; weeks: number }): string {
  const years = Math.max(1, Math.round(x.weeks / 52));
  const rank = Math.min(99, Math.max(1, Math.round(x.percentile * 100)));
  const long = x.side === "net long";
  if (x.percentile >= 0.9) return `near the ${long ? "most long" : "least short"} in ${years} years (${ordinal(rank)} percentile)`;
  if (x.percentile <= 0.1) return `near the ${long ? "least long" : "most short"} in ${years} years (${ordinal(rank)} percentile)`;
  return `in the middle of its ${years}-year range (${ordinal(rank)} percentile)`;
}

export function SpotlightCard() {
  const query = useQuery({ queryKey: ["spotlight"], queryFn: () => api<Spotlight>("/api/spotlight"), staleTime: 3600_000 });

  useEffect(() => {
    const done = () => document.documentElement.classList.remove(PRINTING);
    window.addEventListener("afterprint", done);
    return () => window.removeEventListener("afterprint", done);
  }, []);

  const s = query.data;
  // A reply without its three blocks (an older server) shows nothing rather than a broken card.
  if (query.isLoading || !s?.market || !s.discover || !s.book) return null;

  function download() {
    document.documentElement.classList.add(PRINTING);
    window.print();
  }

  return (
    <Card id="spotlight-print" aria-label="Weekly spotlight">
      <CardHeader className="flex-row items-start justify-between gap-3 space-y-0">
        <div>
          <CardTitle>Weekly spotlight</CardTitle>
          <p className="mt-1 text-xs text-text-secondary">Context only: nothing here places an order or changes a plan. {formatDate(s.generated_at)}</p>
        </div>
        <Button type="button" variant="outline" size="sm" className="h-10 shrink-0 print:hidden sm:h-8" onClick={download}>
          <Printer className="mr-2 h-4 w-4" aria-hidden="true" /> Download PDF
        </Button>
      </CardHeader>
      <CardContent className="grid gap-5 md:grid-cols-3">
        <Block title="Market" to="/quantlab/regime"><MarketBlock m={s.market} /></Block>
        <Block title="Discover" to="/discover?tab=track-record"><DiscoverBlock d={s.discover} /></Block>
        <Block title="Your book" to="/portfolio/risk"><BookBlock b={s.book} /></Block>
        {s.context?.available && <ContextBlock c={s.context} />}
      </CardContent>
      <p className="px-6 pb-4 text-xs text-text-muted">{s.footer}</p>
    </Card>
  );
}
