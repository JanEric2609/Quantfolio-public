from unittest.mock import MagicMock, patch

from app.foundation.providers.databento_provider import DatabentoProvider

BODY = (
    '{"hd":{"ts_event":"1764547200000000000","rtype":35},"open":"1.0","high":"2.0","low":"1.0","close":"1.5","volume":"10"}\n'
    '{"hd":{"ts_event":"1764633600000000000","rtype":35},"open":"1.5","high":"2.5","low":"1.4","close":"2.0","volume":"12"}\n'
)


def _client():
    resp = MagicMock()
    resp.status_code = 200
    resp.text = BODY
    client = MagicMock()
    client.__enter__.return_value = client
    client.post.return_value = resp
    return client


def test_quote_reads_header_timestamp_and_sends_form_data():
    client = _client()
    with patch("app.foundation.providers.databento_provider.httpx.Client", return_value=client):
        result = DatabentoProvider("k").get_quote("AAPL")
    assert result["ok"] is True
    assert str(result["data"]["date"]) == "2025-12-02"
    assert str(result["data"]["close"]) == "2.0"
    kwargs = client.post.call_args.kwargs
    assert "json" not in kwargs and kwargs["data"]["end"]


def test_history_rows_are_dated():
    with patch("app.foundation.providers.databento_provider.httpx.Client", return_value=_client()):
        result = DatabentoProvider("k").get_history("AAPL", days=5)
    assert len(result["data"]) == 2
    assert all(r["date"] is not None for r in result["data"])
