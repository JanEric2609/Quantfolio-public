"""Rate stored wire headlines a second time with the company masked, and compare with the named rating (roadmap A7).

Run on the app host (needs the local model and stored prices):
    python scripts/headline_neuter_rescore.py --since 2026-12-08 [--limit 600] [--out report.json]
Record only: reads ``news_wire_items``, the price panel and the local model; writes nothing to the database.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from datetime import date, datetime

from app.foundation.core.db import SessionLocal
from app.foundation.models.entities import Asset, NewsWireItem
from app.foundation.news_wire import WireItem


async def _main(since: date, limit: int, out: str | None) -> None:
    from app.decision.desk import newswire
    from app.lab.forward_lab import entity_neuter, news_reaction, service

    with SessionLocal() as db:
        items = [i for i in db.query(NewsWireItem).filter(NewsWireItem.direction.in_(("up", "down")), NewsWireItem.source != "sec_8k",
                                                         NewsWireItem.about_symbols.isnot(False),
                                                         NewsWireItem.published_at.isnot(None),
                                                         NewsWireItem.received_at >= datetime.combine(since, datetime.min.time()))
                 .order_by(NewsWireItem.received_at).all() if len([s for s in (i.symbols or "").split(",") if s]) == 1]
        symbols = sorted({i.symbols for i in items})
        panel, _real, bench = service._load_panel(db, symbols, "EUNL.DE")  # noqa: SLF001
        names = {a.symbol.upper(): a.name for a in db.query(Asset).filter(Asset.symbol.in_(symbols)).all() if a.symbol}
        rows = []
        for item in items[:limit]:
            sym = item.symbols
            published = item.published_at
            if published is None:
                continue
            pub_day, include_day = news_reaction.entry(sym, published)
            move = news_reaction.reaction(panel, bench, sym, pub_day, include_day=include_day)
            if move is None:
                continue
            phrase = newswire.name_phrase(names.get(sym.upper(), ""))
            masked = entity_neuter.neuter(item.headline, [sym], [phrase])
            rating = await newswire.rate(db, WireItem(source=item.source, source_id=item.id, headline=masked, published_at=published))
            rows.append({"move": move[1], "named": item.direction, "neutered": rating.direction})
        report = entity_neuter.compare(rows)
    text = json.dumps(report, indent=2)
    print(text)
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", required=True)
    ap.add_argument("--limit", type=int, default=600)
    ap.add_argument("--out")
    a = ap.parse_args()
    asyncio.run(_main(date.fromisoformat(a.since), a.limit, a.out))


if __name__ == "__main__":
    main()
