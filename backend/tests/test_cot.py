import io
import zipfile
from datetime import date, timedelta

import httpx
import pytest

from app.foundation import cot

HEADER = ("Market_and_Exchange_Names,As_of_Date_In_Form_YYMMDD,Report_Date_as_YYYY-MM-DD,Open_Interest_All,"
          "Lev_Money_Positions_Long_All,Lev_Money_Positions_Short_All")


def _text(rows):
    lines = [HEADER] + [
        f'"{name}",{d:%y%m%d},{d:%Y-%m-%d},{oi},{lg},{sh}' for name, d, oi, lg, sh in rows
    ]
    return "\n".join(lines)


def _weekly(n, name="EURO FX - CHICAGO MERCANTILE EXCHANGE", start=date(2024, 1, 2)):
    return [(name, start + timedelta(weeks=i), 1000, 300 + i, 200) for i in range(n)]


def test_parse_weeks_keeps_one_market_and_computes_the_net_share():
    rows = _weekly(3) + _weekly(2, "EURO FX/BRITISH POUND XRATE - CHICAGO MERCANTILE EXCHANGE")
    got = cot.parse_weeks(_text(rows), "EURO FX - CHICAGO MERCANTILE EXCHANGE",
                          "Lev_Money_Positions_Long_All", "Lev_Money_Positions_Short_All")
    assert got == [(date(2024, 1, 2), 0.1), (date(2024, 1, 9), 0.101), (date(2024, 1, 16), 0.102)]


def test_parse_weeks_skips_bad_rows_and_reads_the_other_date_format():
    text = (HEADER.replace("Report_Date_as_YYYY-MM-DD", "Report_Date_as_MM_DD_YYYY") + "\n"
            '"EURO FX - CHICAGO MERCANTILE EXCHANGE",240102,01/02/2024,1000,300,200\n'
            '"EURO FX - CHICAGO MERCANTILE EXCHANGE",240109,01/09/2024,0,300,200\n'
            '"EURO FX - CHICAGO MERCANTILE EXCHANGE",240116,01/16/2024,1000,x,200\n'
            '"EURO FX - CHICAGO MERCANTILE EXCHANGE",240123,01/23/2024,"1,000","1,300",200\n')
    got = cot.parse_weeks(text, "EURO FX - CHICAGO", "Lev_Money_Positions_Long_All", "Lev_Money_Positions_Short_All")
    assert got == [(date(2024, 1, 2), 0.1), (date(2024, 1, 23), 1.1)]


def test_reading_ranks_the_latest_week_and_names_the_side():
    weeks = [(date(2024, 1, 1) + timedelta(weeks=i), (i - 60) / 100) for i in range(100)]
    r = cot.reading(weeks)
    assert r["weeks"] == 100 and r["side"] == "net long" and r["percentile"] == 1.0
    short = cot.reading([(d, -abs(v) - 0.01) for d, v in weeks])
    assert short["side"] == "net short"


def test_reading_with_less_than_a_year_is_none():
    assert cot.reading([(date(2024, 1, 1) + timedelta(weeks=i), 0.1) for i in range(40)]) is None
    assert cot.reading([]) is None


def _zip(text):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("FinFutYY.txt", text)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _fresh_cache():
    cot.reset_cache()
    yield
    cot.reset_cache()


seen_agents: list[str] = []


def _serve(monkeypatch, files):
    """files: {(kind, year): bytes | int status}."""
    def handler(request):
        seen_agents.append(request.headers.get("user-agent", ""))
        url = str(request.url)
        for (kind, year), body in files.items():
            if f"{kind}_txt_{year}.zip" in url:
                return httpx.Response(body) if isinstance(body, int) else httpx.Response(200, content=body)
        return httpx.Response(404)

    seen_agents.clear()
    transport = httpx.MockTransport(handler)
    real = httpx.Client
    monkeypatch.setattr(cot.httpx, "Client", lambda **kw: real(transport=transport, **kw))


def test_current_readings_join_years_and_read_both_instruments(monkeypatch):
    eur = _weekly(60, start=date(2025, 1, 7))
    gold_text = ("Market_and_Exchange_Names,As_of_Date_In_Form_YYMMDD,Report_Date_as_YYYY-MM-DD,Open_Interest_All,"
                 "M_Money_Positions_Long_All,M_Money_Positions_Short_All\n" + "\n".join(
                     f'"GOLD - COMMODITY EXCHANGE INC.",{d:%y%m%d},{d:%Y-%m-%d},1000,{400 - i},100'
                     for i, d in enumerate(date(2025, 1, 7) + timedelta(weeks=i) for i in range(60))))
    _serve(monkeypatch, {("fut_fin", 2025): _zip(_text(eur)), ("fut_fin", 2026): _zip(_text(eur[:0])),
                         ("fut_disagg", 2025): _zip(gold_text), ("fut_disagg", 2026): _zip(gold_text.splitlines()[0])})
    out = cot.current_readings(date(2026, 3, 1))
    by = {r["key"]: r for r in out}
    assert set(by) == {"eur", "gold"}
    assert by["eur"]["side"] == "net long" and by["eur"]["group"] == "leveraged funds"
    assert by["gold"]["percentile"] < 0.1  # falling net position: the latest week is the lowest


def test_a_failing_download_gives_no_reading_and_is_not_cached(monkeypatch):
    _serve(monkeypatch, {})
    assert cot.current_readings(date(2026, 3, 1)) == []
    assert cot._cache == {}


def test_the_download_sends_a_browser_style_agent_and_a_403_is_logged_with_its_status(monkeypatch, caplog):
    _serve(monkeypatch, {("fut_fin", 2026): 403, ("fut_disagg", 2026): 403})
    with caplog.at_level("WARNING"):
        assert cot.current_readings(date(2026, 3, 1)) == []
    assert seen_agents and all(a.startswith("Mozilla/5.0") for a in seen_agents)
    assert "HTTP 403" in caplog.text


def test_a_broken_zip_is_no_reading(monkeypatch):
    _serve(monkeypatch, {("fut_fin", 2026): b"not a zip", ("fut_disagg", 2026): 500})
    assert cot.current_readings(date(2026, 3, 1)) == []
