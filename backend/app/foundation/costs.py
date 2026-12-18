"""What one trade costs: fee, half the bid-ask spread and tax, in one place (roadmap C3).

The fee schedules live in ``broker_fees`` (with the single half-spread table ``HALF_SPREAD_BPS``); this module
is the one door that turns "a trade of this size in this kind of instrument" into euros. The paper-trade check,
the paper fills and the tools that need a round-trip estimate all ask here, so a change to what counts as a fund
or to a spread is made once. Pure functions, no database.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.foundation.broker_fees import HALF_SPREAD_BPS

#: Paper asset types that are funds (``instrument_taxonomy.to_paper_asset_type``): they pay the ETF spread.
FUND_KINDS = ("etf", "fund", "bond", "money_market")


def is_fund(asset_type: str | None) -> bool:
    """A fund of any kind (the asset type contains one of ``FUND_KINDS``)."""
    kind = (asset_type or "").lower()
    return any(k in kind for k in FUND_KINDS)


def half_spread_bps(asset_type: str | None) -> float:
    """Half the bid-ask spread one order pays, in basis points: 5 for a fund of any kind, 10 for a stock."""
    return HALF_SPREAD_BPS["etf" if is_fund(asset_type) else "stock"]


def half_spread_eur(notional: float, asset_type: str | None) -> float:
    return notional * half_spread_bps(asset_type) / 10_000.0


@dataclass(frozen=True)
class TradeCost:
    fee_eur: float
    spread_eur: float
    tax_eur: float

    @property
    def total_eur(self) -> float:
        return self.fee_eur + self.spread_eur + self.tax_eur


def trade_cost(notional: float, asset_type: str | None, *, fee_eur: float = 0.0, tax_eur: float = 0.0) -> TradeCost:
    """The cost of one trade of *notional* EUR: the fee and tax the caller knows, plus the half-spread."""
    return TradeCost(fee_eur=fee_eur, spread_eur=half_spread_eur(notional, asset_type), tax_eur=tax_eur)
