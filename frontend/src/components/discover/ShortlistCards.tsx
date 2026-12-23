import { FileText, Clock, ShieldAlert } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { Button } from "../../components/ui/button";
import { Badge } from "../../components/ui/badge";

import { type DiscoverCandidate, type TrustRankingSection, parseConcerns } from "../../lib/api";
import { formatPercentPoints } from "../../lib/format";
import { ScoreBar } from "../ui/ScoreBar";
import { ConcernBadges } from "./ConcernBadges";
import { brokerAvailability } from "./brokerAvailability";
import { DossierActions, isFundType } from "./DossierActions";
import { formatNumber } from "../../lib/format";
import { useTx, fill } from "../../lib/pageText";

interface ShortlistCardsProps {
  candidates: DiscoverCandidate[];
  onOpenDossier: (candidate: DiscoverCandidate) => void;
  /** Measured hit rates per score tier from the shadow ledger (ADR 0018 §6), when there are any. */
  tiers?: TrustRankingSection["tiers"];
}

type Tier = "top" | "middle" | "bottom";

const TIER_TEXT: Record<Tier, string> = { top: "top third", middle: "middle third", bottom: "bottom third" };

function tierOf(rank: number, size: number): Tier {
  const third = Math.min(3, Math.max(1, Math.ceil((rank / size) * 3)));
  return third === 1 ? "top" : third === 2 ? "middle" : "bottom";
}

function pct(value: number | null | undefined): string {
  return value == null ? "—" : `${Math.round(value * 100)} %`;
}

/** "Rank 3 of 187 scored stocks (top third) · that tier beat your ETF 54 % of the time …": a tier, never a probability. */
function PoolRank({ candidate, tiers }: { candidate: DiscoverCandidate; tiers?: TrustRankingSection["tiers"] }) {
  const tx = useTx();
  const rank = candidate.pool_rank;
  const size = candidate.pool_size;
  if (rank == null || !size) return null;
  const tier = tierOf(rank, size);
  const measured = tiers && tiers.n_eff > 0 ? tiers.tiers.find((t) => t.tier === tier) : undefined;
  const detail =
    `Rank ${rank} of ${size} scored stocks (${TIER_TEXT[tier]} of this run)` +
    (measured && measured.hit_rate != null && tiers
      ? `. Stocks in that tier beat your ETF over 21 days ${pct(measured.hit_rate)} of the time${
          measured.range ? ` (90 %: ${pct(measured.range[0])} to ${pct(measured.range[1])})` : ""
        }, against ${pct(tiers.base.hit_rate)} for every scored stock, over ${tiers.n_eff} dates.`
      : ". Not a probability: how often a tier beats your ETF shows here once its outcomes are measured.");
  // The card shows the rank only; the measured sentence sits in the tooltip, not on every card.
  return (
    <p className="text-xs text-text-secondary" data-testid="pool-rank" title={detail}>{fill(tx("Rank {rank} of {size} · {n}"), { rank, size, n: TIER_TEXT[tier] })}</p>
  );
}

// Scalable FREE Broker (foundation/broker_fees.py): €0.99 per stock order,
// buy and sell; about 0.10 % half spread each way (decision/trade_check.py).
const ORDER_FEE_EUR = 0.99;
const HALF_SPREAD = 0.001;
const EXAMPLE_ORDER_EUR = 500;

/**
 * "Worth acting on?": the trade check's question for a real buy. A round trip
 * costs fees and spread for sure; the pick earns its tier's edge only on
 * average, and an edge is shown only once the tier's 90 % range of hit rates
 * against your ETF sits above a coin flip.
 */
function edgeShown(candidate: DiscoverCandidate, tiers?: TrustRankingSection["tiers"]): boolean {
  const rank = candidate.pool_rank;
  const size = candidate.pool_size;
  const tier = rank != null && size ? tierOf(rank, size) : null;
  const measured = tier && tiers && tiers.n_eff > 0 ? tiers.tiers.find((t) => t.tier === tier) : undefined;
  return measured?.range != null && measured.range[0] > 0.5;
}

const COST_ROUND_TRIP_EUR = 2 * ORDER_FEE_EUR + 2 * HALF_SPREAD * EXAMPLE_ORDER_EUR;
const COST_TEXT = `buying €${EXAMPLE_ORDER_EUR} and selling again costs about €${formatNumber(COST_ROUND_TRIP_EUR, { digits: 2 })} (${formatNumber((
  (100 * COST_ROUND_TRIP_EUR) / EXAMPLE_ORDER_EUR
), { digits: 1 })} %)`;

/** The cost every card shares, said once above the list instead of on each card. */
function SharedCostNote({ noEdge }: { noEdge: boolean }) {
  const tx = useTx();
  return (
    <p className="text-xs text-text-secondary" data-testid="shortlist-cost-note">
      {tx("Cost of acting on any pick:")}{" "}{COST_TEXT}{tx(". With no edge that cost is the expected result, so your ETF savings plan is the better default.")}
      {noEdge ? tx(" No tier has shown an edge yet.") : ""}
    </p>
  );
}

function WorthActing({ candidate, tiers }: { candidate: DiscoverCandidate; tiers?: TrustRankingSection["tiers"] }) {
  const tx = useTx();
  const shown = edgeShown(candidate, tiers);
  // "Not yet" is the same on every card, so it is said once above the list, not repeated.
  if (!shown) return null;
  return (
    <p className="text-xs text-text-secondary" data-testid="worth-acting">
      <span className="font-medium text-text-primary">{tx("Worth acting on?")}{" "}</span>
      {tx("Possibly: this tier has beaten your ETF more often than not, even at the low end of its range. The order must be large enough for the cost to stay small.")}
    </p>
  );
}

const SOURCE_LABELS: Record<string, string> = {
  screen_index: "Index screen",
  screen_etf: "ETF screen",
  news_sentiment: "In the news",
};

export function sourceLabel(source: string | null | undefined): string {
  if (!source) return "";
  return SOURCE_LABELS[source] ?? source.replace(/_/g, " ");
}

/** The score the card shows: the dossier's conviction, else the composite. */
function cardScore(candidate: DiscoverCandidate): number {
  return candidate.conviction != null ? candidate.conviction : (candidate.scores?.composite ?? 0);
}

// `expected_return` is a percent number on the wire (8.2 = 8.2 %), not a fraction.
function formatReturn(value: number | null | undefined): string {
  return formatPercentPoints(value, { digits: 1, signed: true });
}

function returnChipClass(value: number | null | undefined): string {
  if (value == null) return "bg-muted text-muted-foreground";
  if (value > 0) return "bg-success/15 text-success";
  if (value < 0) return "bg-danger/15 text-danger";
  return "bg-muted text-muted-foreground";
}

/** "DKB ✓ · Scalable ✓": where this pick is likely buyable; details and links are in the dossier. */
function BrokerBadges({ tradeable }: { tradeable: Record<string, unknown> | null | undefined }) {
  const tx = useTx();
  const brokers = brokerAvailability(tradeable);
  if (brokers.length === 0) return null;
  return (
    <div className="flex flex-wrap gap-1.5" aria-label={tx("Where to buy")}>
      {brokers.map((b) => (
        <Badge
          key={b.key}
          variant={b.likely ? "success" : b.likely === false ? "secondary" : "outline"}
          className="text-xs"
          title={b.likely ? fill(tx("Likely buyable at {label}"), { label: b.label }) : b.likely === false ? fill(tx("Probably not at {label}"), { label: b.label }) : fill(tx("Not checked at {label}"), { label: b.label })}
        >
          {b.label} {b.likely ? "✓" : b.likely === false ? "✗" : "?"}
        </Badge>
      ))}
    </div>
  );
}

/** The newest "last_close" date among the cards; a name whose prices stop earlier is shown with its date. */
function closeDate(value: unknown): string | null {
  return typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : null;
}

function staleClose(value: unknown, newest: string | null): boolean {
  const d = closeDate(value);
  return d !== null && newest !== null && d < newest;
}

function formatClose(value: unknown): string {
  const d = closeDate(value);
  return d ? new Date(`${d}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }) : "";
}

export function ShortlistCards({ candidates, onOpenDossier, tiers }: ShortlistCardsProps) {
  const tx = useTx();
  // Best first: the API returns a run's candidates by symbol, which put
  // AMD ahead of every stronger name.
  const shortlisted = candidates
    .filter((c) => c.status === "shortlisted")
    .sort((a, b) => cardScore(b) - cardScore(a));

  const newestClose = shortlisted.map((c) => closeDate(c.scores?.last_close)).filter((d): d is string => d !== null).sort().pop() ?? null;

  if (shortlisted.length === 0) {
    return (
      <Card>
        <CardHeader>
          <CardTitle as="h2">{tx("Shortlist")}</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-text-muted py-4 text-center">{tx("No shortlisted candidates yet.")}</p>
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      <h2 className="text-sm font-semibold text-text-primary uppercase tracking-wider">{tx("Shortlist")}</h2>
      <SharedCostNote noEdge={!shortlisted.some((c) => edgeShown(c, tiers))} />
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        {shortlisted.map((candidate) => {
          const conviction = cardScore(candidate);
          // Runs before 2026-09-28 stored the ticker as the name.
          const name = candidate.name && candidate.name !== candidate.symbol ? candidate.name : null;
          const origin = sourceLabel(candidate.source);
          const horizon = candidate.horizon_months;
          const expectedReturn = candidate.expected_return;

          return (
            <Card
              key={candidate.id}
              className="cursor-pointer hover:border-accent/50 transition-colors"
              onClick={() => onOpenDossier(candidate)}
            >
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between">
                  <div>
                    <CardTitle className="text-base">{candidate.symbol}</CardTitle>
                    <div className="text-xs text-text-muted">
                      {[name, origin].filter(Boolean).join(" · ") || "—"}
                    </div>
                  </div>
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={(e) => {
                      e.stopPropagation();
                      onOpenDossier(candidate);
                    }}
                    aria-label={tx("Open dossier")}
                  >
                    <FileText className="w-4 h-4" />
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                <ScoreBar label={tx("Signal score")} value={conviction} hint={tx("Composite ranking score from 0 to 1, built from trailing signals. Not a probability that the pick beats the market.")} />
                <PoolRank candidate={candidate} tiers={tiers} />
                <WorthActing candidate={candidate} tiers={tiers} />

                <div className="flex items-center gap-3">
                  <Badge variant="secondary" className="flex items-center gap-1 text-xs">
                    <Clock className="w-3 h-3" />
                    {horizon != null ? `${horizon}mo` : "--"}
                  </Badge>

                  <div className="flex flex-col">
                    {/* One fact for chip and sentence: with no edge shown the estimate is neutral and says so. */}
                    <Badge
                      className={`text-xs ${edgeShown(candidate, tiers) ? returnChipClass(expectedReturn) : "bg-muted text-muted-foreground"}`}
                      title={edgeShown(candidate, tiers) ? undefined : tx("The model's estimate. No edge has been shown for this tier, so do not read it as a forecast.")}
                    >
                      {tx("Ret. est.")}{" "}{formatReturn(expectedReturn)}
                      {edgeShown(candidate, tiers) ? "" : tx(" · no edge shown")}
                    </Badge>
                  </div>
                </div>

                {candidate.withheld && (
                  <Badge variant="warning" className="flex items-center gap-1 text-xs w-fit">
                    <ShieldAlert className="w-3 h-3" />
                    {tx("Withheld — cohort track record unproven")}
                  </Badge>
                )}

                <BrokerBadges tradeable={candidate.tradeable} />

                {staleClose(candidate.scores?.last_close, newestClose) && (
                  <Badge variant="outline" className="w-fit text-xs" title={tx("This name's newest price is from an earlier session than the freshest name on this list.")}>{fill(tx("Prices to {last_close}"), { last_close: formatClose(candidate.scores?.last_close) })}</Badge>
                )}

                <ConcernBadges concerns={parseConcerns(candidate.scores)} />

                <DossierActions
                  symbol={candidate.symbol}
                  name={name}
                  horizonMonths={horizon}
                  kind={candidate.source === "screen_etf" || isFundType(candidate.scores?.quant_signals?.instrument_type ?? candidate.scores?.instrument_type) ? "fund" : "stock"}
                />
              </CardContent>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
