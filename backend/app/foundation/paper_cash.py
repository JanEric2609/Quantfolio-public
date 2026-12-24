"""Cash of a paper portfolio: the one function every cash check uses."""
from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.foundation.models.entities import PaperCashFlow, PaperPortfolio, PaperTrade

# A price whose bar is older than this many trading days is flagged stale:
# the holding is still valued at it, but no paper order is ever filled at it.
# The one threshold for valuation flags, the advisor cycle and the mandates.
MAX_QUOTE_AGE_TRADING_DAYS = 3


def day_end(day: date) -> datetime:
    """The first moment after ``day`` (UTC): trades before it belong to that day or an earlier one."""
    return datetime.combine(day + timedelta(days=1), time.min, tzinfo=UTC)


def paper_cash_balance(portfolio: PaperPortfolio, db: Session, as_of: date | None = None) -> Decimal:
    """Initial cash - buys + sells - fees + cash flows (net dividends).

    With ``as_of`` the cash at the end of that day (UTC): later trades and dividends do not count.

    Commissions leave the sleeve on both sides, so they are subtracted once
    regardless of side rather than being folded into ``value`` (which stays the
    clean price * quantity notional the scorecard and attribution rely on).
    """
    trades = db.query(PaperTrade.side, PaperTrade.value, PaperTrade.fee).filter(PaperTrade.portfolio_id == portfolio.id)
    flow_rows = db.query(PaperCashFlow.amount_eur).filter(PaperCashFlow.portfolio_id == portfolio.id)
    if as_of is not None:
        trades = trades.filter(PaperTrade.date < day_end(as_of))
        flow_rows = flow_rows.filter(PaperCashFlow.date <= as_of)
    rows = trades.all()
    total_buys = sum((r[1] for r in rows if r[0] == "buy"), Decimal("0"))
    total_sells = sum((r[1] for r in rows if r[0] == "sell"), Decimal("0"))
    total_fees = sum((r[2] or Decimal("0") for r in rows), Decimal("0"))
    flows = flow_rows.all()
    flows_total = sum((Decimal(r[0] or 0) for r in flows), Decimal("0"))
    return portfolio.initial_cash - total_buys + total_sells - total_fees + flows_total


#: ``paper_cash_flows.kind`` of a stock split: no cash, ``amount_per_unit`` new shares per old one, ``date`` the ex-date.
SPLIT_KIND = "split"


def booked_splits(db: Session, portfolio_id: str) -> dict[str, list[tuple[date, Decimal]]]:
    """The splits a paper book's holdings already carry: ``{ticker: [(ex-date, new shares per old one)]}``."""
    out: dict[str, list[tuple[date, Decimal]]] = {}
    rows = db.query(PaperCashFlow).filter(PaperCashFlow.portfolio_id == portfolio_id, PaperCashFlow.kind == SPLIT_KIND)
    for row in rows.order_by(PaperCashFlow.date).all():
        out.setdefault(row.ticker.upper(), []).append((row.date, Decimal(row.amount_per_unit)))
    return out


def split_factor(splits: dict[str, list[tuple[date, Decimal]]], ticker: str, since: date) -> Decimal:
    """Today's shares per share traded on ``since``: the splits of ``ticker`` that went ex after that day."""
    factor = Decimal(1)
    for ex, per_old in splits.get(ticker.upper(), []):
        if ex > since:
            factor *= per_old
    return factor
