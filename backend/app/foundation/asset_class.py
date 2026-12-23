"""What a holding invests in: the one owner of the asset-class question.

``Holding.asset_type`` says what kind of instrument it is (share, fund, ETC, single bond ...) and drives tax.
A bond ETF, a money-market ETF and a gold ETC are all "a fund" or "a security" there, so anything that shows or
weighs *what the money is in* asks :func:`asset_class_of` instead. Pure: no database, no network.
"""
from __future__ import annotations

import re

from app.foundation.etf_classes import BOND_CLASSES, classify_etf
from app.foundation.fund_class import MISCH_KEYWORDS, REAL_ESTATE_KEYWORDS

ASSET_CLASSES: tuple[str, ...] = (
    "equities", "bonds", "money_market", "cash", "commodities", "crypto", "real_estate", "mixed",
    "derivatives", "other",
)

#: Asset class -> the bucket of a target allocation (``None``: not part of any bucket).
TARGET_BUCKET: dict[str, str | None] = {
    "equities": "equities", "mixed": "equities", "bonds": "bonds", "money_market": "cash", "cash": "cash",
    "commodities": "commodities", "crypto": "crypto", "real_estate": "real_estate",
    "derivatives": None, "other": None,
}

_BY_TYPE = {
    "stock": "equities", "derivative": "derivatives", "cash": "cash", "money_market": "money_market",
    "bond": "bonds", "bond_etf": "bonds", "crypto": "crypto",
}
_FUND_WORDS = re.compile(r"\b(ucits|etf|fund|index)\b|fonds", re.I)
# A single bond as German banks print it: "ANL.V.2023", "Anleihe", "Schatzanw.", a coupon such as "2,30 %".
_SINGLE_BOND = re.compile(
    r"(\banl\.|\banleihe\b|\bbundesanl|\bbundesobl|schatzanw|bundesschatz|schuldverschr|\binh\.?-?schv|"
    r"\bpfandbr|\b\d{1,2}[.,]\d{1,4}\s?%)", re.I,
)
_FUND_WRAPPER = re.compile(r"\b(ucits|etf)\b", re.I)
_ETC = re.compile(r"\betc\b|xetra-?gold|euwax gold", re.I)
_CRYPTO = re.compile(r"\b(bitcoin|ethereum|solana|crypto(currency)?)\b", re.I)
_EXCHANGE_TRADED_NOTE = re.compile(r"\b(etp|etn|etc)\b|physical", re.I)
# A share index of commodity companies ("STOXX Europe 600 Oil & Gas") is equities, not the commodity.
_EQUITY_INDEX = re.compile(r"\b(msci|stoxx)\b|oil (&|and) gas|basic resources|natural resources", re.I)


def wrapper_from_name(name: str | None) -> str | None:
    """``"bond"``, ``"etc"`` or ``"etf"`` when the name alone says so, else ``None``.

    For positions no broker or registry types (DKB reports no security type): read as a fund, a single bond or
    a gold ETC would be estimated a Vorabpauschale it does not owe.
    """
    text = name or ""
    if _ETC.search(text):
        return "etc"
    if _SINGLE_BOND.search(text) and not _FUND_WORDS.search(text):
        return "bond"
    if _FUND_WRAPPER.search(text):
        return "etf"
    return None


def asset_class_of(asset_type: str | None, name: str | None = None, isin: str | None = None) -> str:
    """One of :data:`ASSET_CLASSES` for a holding with this instrument type, name and ISIN."""
    kind = (asset_type or "").strip().lower()
    if kind in _BY_TYPE:
        return _BY_TYPE[kind]
    text = re.sub(r"credit suisse|cash cows", "", name or "", flags=re.I)
    lowered = text.lower()
    is_fund = kind in ("etf", "fund")
    if _CRYPTO.search(text) and (not is_fund or _EXCHANGE_TRADED_NOTE.search(text)):
        return "crypto"
    if wrapper_from_name(text) == "bond":
        return "bonds"
    if any(word in lowered for word in MISCH_KEYWORDS):
        return "mixed"
    product = classify_etf(text, isin=isin)
    if product == "money_market":
        return "money_market"
    if product == "gold" or (product == "commodity_other" and not (is_fund and _EQUITY_INDEX.search(text))):
        return "commodities"
    if product in BOND_CLASSES:
        return "bonds"
    if any(re.search(rf"\b{re.escape(word)}\b", lowered) for word in REAL_ESTATE_KEYWORDS):
        return "real_estate"
    if kind == "etc":
        return "commodities"
    if is_fund or product not in ("other",):
        return "equities"
    return "other"
