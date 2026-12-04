

def test_actor_only_mentions_are_not_the_holding():
    from app.decision.desk.newswire import _mentions

    assert not _mentions("Tesco PLC Extends Share Buyback Programme with Citigroup", "C", "Citigroup Inc")
    assert not _mentions("AlphaSense Secures $700 Million Funding Led by JPMorgan Chase", "JPM", "JPMorgan Chase & Co")
    assert not _mentions("JPMorgan Chase Downgrades Moog Inc. to Neutral", "JPM", "JPMorgan Chase & Co")
    assert not _mentions("BlackRock, Inc. Files Voting Rights Announcement for Brenntag SE", "BLK", "BlackRock Inc")
    assert not _mentions("Jefferies Upgrades Groupe ADP to 'Buy'", "ADP", "Automatic Data Processing")
    assert _mentions("Goldman Sachs Adjusts Price Target on Johnson & Johnson", "JNJ", "Johnson & Johnson")
    assert _mentions("Nvidia Raises Full-Year Revenue Guidance", "NVDA", "NVIDIA Corp")
    assert _mentions("JPMorgan Chase Raises Dividend After Stress Test", "JPM", "JPMorgan Chase & Co")
    assert _mentions("Apple Files Patent Suit Against Rival", "AAPL", "Apple Inc")
    assert _mentions("Tesla Initiates Recall of 50,000 Vehicles", "TSLA", "Tesla Inc")
    assert _mentions("Microsoft Maintains Dividend After Strong Quarter", "MSFT", "Microsoft Corp")
    assert _mentions("Bank of Montreal Prices CAD 1.25 Billion in AT1 Capital Notes", "BMO", "Bank of Montreal")


def test_alpaca_item_unescapes_and_drops_unrelated_links():
    from app.foundation.news_wire import alpaca_item

    it = alpaca_item({"T": "n", "id": 1, "headline": "Goldman Adjusts Price Target on Johnson &amp; Johnson &#39;X&#39;",
                      "url": "https://glenbrook.com/payments-news/all-payments-news/", "symbols": ["JNJ"]})
    assert it and "&amp;" not in it.headline and "'X'" in it.headline and it.url is None
    ok = alpaca_item({"T": "n", "id": 2, "headline": "Bank of Montreal Prices Notes",
                      "url": "https://x.ca/bank-of-montreal-prices-notes-1", "symbols": ["BMO"]})
    assert ok and ok.url


def test_book_share_keeps_small_weights_visible():
    from app.decision.desk.newswire import _pct

    assert _pct(0.04) == "0.04 %" and _pct(2.34) == "2.3 %" and _pct(0.001) == "<0.01 %"
