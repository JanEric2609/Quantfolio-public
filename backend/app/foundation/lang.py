"""German wording for the sentences the backend composes (attention list, monthly plan).

The owner's UI is German or English; these sentences are built here from live
figures, so they cannot be translated in the frontend. A caller picks the
language with :func:`use_lang`; everything else (Telegram, stored snapshots)
gets the English default.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date

_LANG: ContextVar[str] = ContextVar("quantfolio_lang", default="en")


@contextmanager
def use_lang(lang: str | None) -> Iterator[None]:
    """Compose sentences in *lang* (``de``; anything else is English) inside the block."""
    token = _LANG.set("de" if lang == "de" else "en")
    try:
        yield
    finally:
        _LANG.reset(token)


def current_lang() -> str:
    return _LANG.get()


def tr(en: str, de: str) -> str:
    return de if _LANG.get() == "de" else en


def num(value: float, spec: str) -> str:
    """``format(value, spec)``, with German decimal comma and thousands dot."""
    text = format(value, spec)
    return text.translate(str.maketrans(",.", ".,")) if _LANG.get() == "de" else text


def day(value: date | str) -> str:
    """An ISO date as it is read: ``2026-12-23`` in English, ``23.12.2026`` in German."""
    text = value.isoformat() if isinstance(value, date) else value
    if _LANG.get() != "de":
        return text
    try:
        return date.fromisoformat(text[:10]).strftime("%d.%m.%Y") + text[10:]
    except ValueError:
        return text
