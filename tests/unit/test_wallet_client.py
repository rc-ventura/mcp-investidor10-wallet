"""Unit tests for the Investidor10 wallet HTTP client: TTL cache and error handling.

The API is fully mocked with respx; no network access happens here.
"""

import datetime
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import respx

from investidor10_wallet import bootstrap, wallet_client
from investidor10_wallet.wallet_client import SourceError, WalletClient

BASE = "https://api.example.test"
PATH = "/summary/metrics/1234567"
PAYLOAD = {"applied": 1000.0, "equity": 1150.0}


def make_client(**kwargs) -> WalletClient:
    return WalletClient(BASE, **kwargs)


@respx.mock
async def test_cache_hit_within_ttl_avoids_second_request():
    route = respx.get(f"{BASE}{PATH}").mock(
        return_value=httpx.Response(200, json=PAYLOAD)
    )
    client = make_client(ttl_seconds=600)

    first = await client.request(PATH)
    second = await client.request(PATH)

    assert route.call_count == 1
    assert first["cached"] is False
    assert second["cached"] is True
    assert second["data"] == PAYLOAD
    assert second["fetched_at"] == first["fetched_at"]


@respx.mock
async def test_cache_entry_expires_after_ttl():
    route = respx.get(f"{BASE}{PATH}").mock(
        return_value=httpx.Response(200, json=PAYLOAD)
    )
    client = make_client(ttl_seconds=600)

    await client.request(PATH)
    # Force the cached entry to be older than the TTL.
    cache_key = (BASE, PATH, ())
    _, fetched_at, data = client._cache[cache_key]
    client._cache[cache_key] = (time.monotonic() - 9999, fetched_at, data)

    second = await client.request(PATH)
    assert route.call_count == 2
    assert second["cached"] is False


@respx.mock
async def test_timeout_without_cache_raises_source_unavailable():
    respx.get(f"{BASE}{PATH}").mock(side_effect=httpx.ConnectTimeout("boom"))
    client = make_client()

    with pytest.raises(SourceError) as excinfo:
        await client.request(PATH)
    assert excinfo.value.code == "source_unavailable"


@respx.mock
async def test_http_500_raises_source_unavailable():
    respx.get(f"{BASE}{PATH}").mock(return_value=httpx.Response(500))
    client = make_client()

    with pytest.raises(SourceError) as excinfo:
        await client.request(PATH)
    assert excinfo.value.code == "source_unavailable"
    assert "500" in excinfo.value.message
    assert excinfo.value.status_code == 500


@respx.mock
async def test_non_json_body_raises_unexpected_format():
    respx.get(f"{BASE}{PATH}").mock(
        return_value=httpx.Response(200, content=b"<html>surprise</html>")
    )
    client = make_client()

    with pytest.raises(SourceError) as excinfo:
        await client.request(PATH)
    assert excinfo.value.code == "unexpected_format"


@respx.mock
async def test_source_failure_serves_stale_cache_within_max_stale():
    route = respx.get(f"{BASE}{PATH}").mock(
        return_value=httpx.Response(200, json=PAYLOAD)
    )
    client = make_client(ttl_seconds=600, max_stale_seconds=7200)

    first = await client.request(PATH)
    # Expire the entry in the client cache, then make the source fail.
    cache_key = (BASE, PATH, ())
    _, fetched_at, data = client._cache[cache_key]
    client._cache[cache_key] = (time.monotonic() - 3600, fetched_at, data)
    route.mock(side_effect=httpx.ConnectTimeout("boom"))

    stale = await client.request(PATH)
    assert stale["cached"] is True
    assert stale["data"] == PAYLOAD
    assert stale["fetched_at"] == first["fetched_at"]


@respx.mock
async def test_http_503_serves_stale_cache_within_max_stale():
    route = respx.get(f"{BASE}{PATH}").mock(
        return_value=httpx.Response(200, json=PAYLOAD)
    )
    client = make_client(ttl_seconds=600, max_stale_seconds=7200)

    first = await client.request(PATH)
    cache_key = (BASE, PATH, ())
    _, fetched_at, data = client._cache[cache_key]
    client._cache[cache_key] = (time.monotonic() - 3600, fetched_at, data)
    route.mock(return_value=httpx.Response(503))

    stale = await client.request(PATH)
    assert stale["cached"] is True
    assert stale["data"] == PAYLOAD
    assert stale["fetched_at"] == first["fetched_at"]


@pytest.mark.parametrize("failure", ["transport_error", "http_503"])
@respx.mock
async def test_source_failure_beyond_max_stale_raises_source_unavailable(failure):
    """The 5xx/transport fallback is bounded (ADR-0003): a cache entry older
    than WALLET_CACHE_MAX_STALE_SECONDS must never be served as data."""
    route = respx.get(f"{BASE}{PATH}").mock(
        return_value=httpx.Response(200, json=PAYLOAD)
    )
    client = make_client(ttl_seconds=600, max_stale_seconds=3600)

    await client.request(PATH)
    cache_key = (BASE, PATH, ())
    _, fetched_at, data = client._cache[cache_key]
    client._cache[cache_key] = (time.monotonic() - 9999, fetched_at, data)
    if failure == "transport_error":
        route.mock(side_effect=httpx.ConnectTimeout("boom"))
    else:
        route.mock(return_value=httpx.Response(503))

    with pytest.raises(SourceError) as excinfo:
        await client.request(PATH)
    assert excinfo.value.code == "source_unavailable"


@respx.mock
async def test_http_503_without_cache_raises_source_unavailable():
    respx.get(f"{BASE}{PATH}").mock(return_value=httpx.Response(503))
    with pytest.raises(SourceError) as excinfo:
        await make_client().request(PATH)
    assert excinfo.value.code == "source_unavailable"


@respx.mock
async def test_required_keys_missing_raises_unexpected_format():
    respx.get(f"{BASE}{PATH}").mock(
        return_value=httpx.Response(200, json={"applied": 1})
    )
    client = make_client()

    with pytest.raises(SourceError) as excinfo:
        await client.request(PATH, required_keys=["applied", "equity"])
    assert excinfo.value.code == "unexpected_format"


@respx.mock
async def test_summary_schema_drift_returns_unexpected_format():
    respx.get(f"{BASE}/summary/metrics/1234567").respond(json={"equity": 1000})
    with pytest.raises(SourceError) as excinfo:
        await make_client().get_summary()
    assert excinfo.value.code == "unexpected_format"


@pytest.mark.parametrize(
    "payload",
    [
        {"applied": "not-a-number", "equity": 1000},
        {"applied": 1000, "equity": "nan"},
        {"applied": True, "equity": 1000},
        {"applied": 1000, "equity": []},
    ],
)
@respx.mock
async def test_summary_rejects_present_but_invalid_numeric_values(payload):
    """Present-but-invalid `applied`/`equity` must fail as unexpected_format
    and never enter the cache (cycle-2 mandatory item 4, full closure)."""
    respx.get(f"{BASE}/summary/metrics/1234567").respond(json=payload)
    client = make_client()
    with pytest.raises(SourceError) as excinfo:
        await client.get_summary()
    assert excinfo.value.code == "unexpected_format"
    assert client._cache == {}


@pytest.mark.parametrize(
    "payload",
    [
        {"applied": 96801.55, "equity": 108560.23},
        {"applied": "96801.5575437", "equity": "108560.232569"},  # live source shape
    ],
)
@respx.mock
async def test_summary_accepts_valid_numeric_values(payload):
    respx.get(f"{BASE}/summary/metrics/1234567").respond(json=payload)
    envelope = await make_client().get_summary()
    assert envelope["cached"] is False
    assert envelope["data"] == payload


@pytest.mark.parametrize(
    "path,payload,method,args",
    [
        ("/summary/donutchart/1234567/all", {}, "get_allocation", ()),
        ("/summary/actives/1234567/Ticker", [], "get_positions", ("Ticker",)),
        (
            "/summary/actives/1234567/Ticker",
            {"total": 0, "data": None},
            "get_positions",
            ("Ticker",),
        ),
        ("/earnings/total-period/1234567", {}, "get_earnings", ()),
        ("/earnings/total-period/1234567", {"sum": True}, "get_earnings", ()),
        ("/summary/barchart/1234567/12/all", {}, "get_patrimony_history", (12,)),
    ],
)
@respx.mock
async def test_wallet_endpoints_reject_schema_drift(path, payload, method, args):
    respx.get(f"{BASE}{path}").respond(json=payload)
    with pytest.raises(SourceError) as excinfo:
        await getattr(make_client(), method)(*args)
    assert excinfo.value.code == "unexpected_format"


def test_default_clients_use_configured_bases():
    assert wallet_client.wallet_client.base_url == wallet_client.WALLET_PROXY_BASE_URL
    assert wallet_client.rest_client.base_url == wallet_client.REST_BASE_URL


def test_wallet_client_rejects_non_numeric_wallet_id():
    with pytest.raises(SourceError):
        WalletClient(BASE, wallet_id="ABC?raw=1#frag")


def test_env_float_rejects_non_numeric_value():
    with pytest.raises(SystemExit) as excinfo:
        bootstrap.load_config({"WALLET_ID": "123", "WALLET_CACHE_TTL_SECONDS": "soon"})
    assert "WALLET_CACHE_TTL_SECONDS" in str(excinfo.value)


@pytest.mark.parametrize("bad", ["-5", "nan", "inf", "-inf"])
def test_env_float_rejects_negative_and_nonfinite_values(bad):
    with pytest.raises(SystemExit):
        bootstrap.load_config(
            {"WALLET_ID": "123", "WALLET_CACHE_MAX_STALE_SECONDS": bad}
        )


@respx.mock
async def test_http_4xx_on_wallet_proxy_points_to_the_setup_tool():
    url = f"{wallet_client.WALLET_PROXY_BASE_URL}/summary/metrics/1234567"
    respx.get(url).mock(return_value=httpx.Response(404))
    with pytest.raises(SourceError) as excinfo:
        await WalletClient(wallet_client.WALLET_PROXY_BASE_URL).request(
            "/summary/metrics/1234567"
        )
    assert "open_wallet_setup" in excinfo.value.message
    assert "WALLET_ID" not in excinfo.value.message


@pytest.mark.parametrize(
    "env_overrides,needle",
    [
        ({"WALLET_ID": "ABC?raw=1#frag"}, "WALLET_ID"),
        ({"WALLET_CACHE_TTL_SECONDS": "soon"}, "WALLET_CACHE_TTL_SECONDS"),
        (
            {"WALLET_CACHE_MAX_STALE_SECONDS": "tomorrow"},
            "WALLET_CACHE_MAX_STALE_SECONDS",
        ),
        ({"WALLET_CACHE_TTL_SECONDS": "-5"}, "WALLET_CACHE_TTL_SECONDS"),
    ],
)
def test_invalid_env_config_fails_with_actionable_message_no_traceback(
    env_overrides, needle
):
    """Misconfigured env must fail startup with a clear, actionable message —
    not a raw import-time traceback (mirrors the memory degraded-mode
    philosophy)."""
    result = subprocess.run(
        [sys.executable, "-c", "from investidor10_wallet.server import main; main()"],
        check=False,
        env={
            **os.environ,
            **env_overrides,
            "PYTHONPATH": os.path.abspath(
                os.path.join(os.path.dirname(__file__), "..", "..", "src")
            ),
        },
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert needle in result.stderr
    assert "Traceback" not in result.stderr


def test_to_payload_shape():
    err = SourceError("unexpected_format", "bad body")
    assert err.to_payload() == {
        "error": {"code": "unexpected_format", "message": "bad body"}
    }


@pytest.mark.parametrize(
    "ticker", ["ABC?raw=1#frag", "../other/endpoint", "ABC\nD", None, 123]
)
async def test_quote_rejects_unsafe_ticker_without_request(ticker):
    with respx.mock, pytest.raises(SourceError) as excinfo:
        await make_client().get_quote(ticker)
    assert excinfo.value.code == "invalid_params"


@respx.mock
async def test_quote_rejects_missing_required_field():
    respx.get(f"{BASE}/assets/tickers/PETR4").respond(json={"wrong": 1})
    with pytest.raises(SourceError) as excinfo:
        await make_client().get_quote("PETR4")
    assert excinfo.value.code == "unexpected_format"


@respx.mock
async def test_empty_quote_payload_maps_to_ticker_not_found():
    respx.get(f"{BASE}/assets/tickers/VALE99").respond(json={})
    with pytest.raises(SourceError) as excinfo:
        await make_client().get_quote("VALE99")
    assert excinfo.value.code == "ticker_not_found"


@pytest.mark.parametrize("payload", [[1, 2, 3], None, "PETR4", 42])
@respx.mock
async def test_nonempty_wrong_shape_quote_payload_maps_to_unexpected_format(payload):
    """Only a genuinely empty payload means ticker_not_found; any non-empty
    wrong shape (e.g. a JSON array) is a schema drift, not a missing ticker."""
    respx.get(f"{BASE}/assets/tickers/PETR4").respond(json=payload)
    with pytest.raises(SourceError) as excinfo:
        await make_client().get_quote("PETR4")
    assert excinfo.value.code == "unexpected_format"


@pytest.mark.parametrize("value", ["n/a", "NaN", "Infinity", None, True])
@respx.mock
async def test_quote_rejects_unparseable_price(value):
    respx.get(f"{BASE}/assets/tickers/PETR4").respond(
        json={"variation_day": {"last_quotation": value}}
    )
    with pytest.raises(SourceError) as excinfo:
        await make_client().get_quote("PETR4")
    assert excinfo.value.code == "unexpected_format"


@pytest.mark.parametrize("value", [0, 0.0, "0", "0.00", "0,00"])
@respx.mock
async def test_quote_without_trading_today_is_market_closed_not_a_format_error(value):
    respx.get(f"{BASE}/assets/tickers/PETR4").respond(
        json={
            "variation_day": {"last_quotation": value, "max": None, "min": None},
            "currentQuotation": "52,71",
        }
    )
    with pytest.raises(wallet_client.MarketClosedError) as excinfo:
        await make_client().get_quote("PETR4")
    assert isinstance(excinfo.value, SourceError)
    assert excinfo.value.code == "source_unavailable"
    assert "PETR4" in excinfo.value.message
    assert "52" not in excinfo.value.message


@pytest.mark.parametrize("value", [-1, "-0,5", "abc"])
@respx.mock
async def test_quote_with_other_invalid_prices_stays_unexpected_format(value):
    respx.get(f"{BASE}/assets/tickers/PETR4").respond(
        json={"variation_day": {"last_quotation": value}}
    )
    with pytest.raises(SourceError) as excinfo:
        await make_client().get_quote("PETR4")
    assert not isinstance(excinfo.value, wallet_client.MarketClosedError)
    assert excinfo.value.code == "unexpected_format"


@pytest.mark.parametrize("months", [True, None, "12", 601, 10**9])
async def test_history_rejects_noninteger_or_unbounded_months(months):
    with pytest.raises(SourceError) as excinfo:
        await make_client().get_patrimony_history(months)
    assert excinfo.value.code == "invalid_params"


async def test_earnings_rejects_single_date_and_bad_type():
    for start, end in [("2026-01-01", None), (None, "2026-01-01"), (12, "2026-02-01")]:
        with pytest.raises(SourceError) as excinfo:
            await make_client().get_earnings(start, end)
        assert excinfo.value.code == "invalid_params"


async def test_earnings_rejects_compact_dates():
    with pytest.raises(SourceError) as excinfo:
        await make_client().get_earnings("20261017", "20261018")
    assert excinfo.value.code == "invalid_params"


async def test_earnings_rejects_well_formed_but_impossible_dates():
    with pytest.raises(SourceError) as excinfo:
        await make_client().get_earnings("2025-13-40", "2026-01-01")
    assert excinfo.value.code == "invalid_params"


@respx.mock
async def test_positions_paginates_until_source_total():
    def rows(start, count):
        return [{"ticker": f"T{i}", "quantity": 1} for i in range(start, start + count)]

    respx.get(f"{BASE}/summary/actives/1234567/Ticker", params={"start": "0"}).respond(
        json={"total": 60, "data": rows(0, 50), "weighted": {}, "draw": 0}
    )
    respx.get(f"{BASE}/summary/actives/1234567/Ticker", params={"start": "50"}).respond(
        json={"total": 60, "data": rows(50, 10), "weighted": {}, "draw": 0}
    )
    envelope = await make_client().get_positions("Ticker")
    assert envelope["data"]["total"] == 60
    assert len(envelope["data"]["data"]) == 60
    assert envelope["data"]["truncated"] is False


@respx.mock
async def test_positions_fetch_national_etf_class():
    respx.get(f"{BASE}/summary/actives/1234567/Etf", params={"start": "0"}).respond(
        json={"total": 1, "data": [{"ticker": "XPTF", "quantity": 1}], "draw": 0}
    )
    envelope = await make_client().get_positions("etf")
    assert envelope["data"]["data"][0]["ticker"] == "XPTF"
    assert envelope["data"]["truncated"] is False


@respx.mock
async def test_positions_dedupe_when_source_ignores_start():
    """A source that ignores `start` must not double-count holdings (SC-002):
    the same 50 rows on both pages yield 50 unique rows, not 100."""

    def rows(count):
        return [{"ticker": f"T{i}", "quantity": 1} for i in range(count)]

    respx.get(f"{BASE}/summary/actives/1234567/Ticker").respond(
        json={"total": 60, "data": rows(50), "weighted": {}, "draw": 0}
    )
    envelope = await make_client().get_positions("Ticker")
    assert len(envelope["data"]["data"]) == 50
    # The merged total never claims more rows than `data` contains, and the
    # shortfall against the declared total is flagged.
    assert envelope["data"]["total"] == 50
    assert envelope["data"]["truncated"] is True


@respx.mock
async def test_positions_dedupe_overlapping_pages():
    def rows(start, count):
        return [{"ticker": f"T{i}", "quantity": 1} for i in range(start, start + count)]

    # Page 2 overlaps page 1 (T40..T49 repeat) but adds new rows (T50..T89).
    respx.get(f"{BASE}/summary/actives/1234567/Ticker", params={"start": "0"}).respond(
        json={"total": 90, "data": rows(0, 50), "weighted": {}, "draw": 0}
    )
    respx.get(f"{BASE}/summary/actives/1234567/Ticker", params={"start": "50"}).respond(
        json={"total": 90, "data": rows(40, 50), "weighted": {}, "draw": 0}
    )
    envelope = await make_client().get_positions("Ticker")
    assert len(envelope["data"]["data"]) == 90
    assert envelope["data"]["total"] == 90
    # Every ticker appears exactly once — no double-counted holdings.
    tickers = [row["ticker"] for row in envelope["data"]["data"]]
    assert sorted(tickers, key=lambda t: int(t[1:])) == [f"T{i}" for i in range(90)]


@respx.mock
async def test_positions_collects_beyond_old_thousand_row_cap():
    """The fixed max_pages cap is gone: a class with 1050 positions is fully
    collected (progress-guarded until total)."""

    def rows(start, count):
        return [{"ticker": f"T{i}", "quantity": 1} for i in range(start, start + count)]

    route = respx.get(f"{BASE}/summary/actives/1234567/Ticker")

    def responder(request):
        start = int(request.url.params["start"])
        remaining = 1050 - start
        count = min(50, remaining)
        return httpx.Response(
            200,
            json={"total": 1050, "data": rows(start, count), "weighted": {}, "draw": 0},
        )

    route.side_effect = responder
    envelope = await make_client().get_positions("Ticker")
    assert len(envelope["data"]["data"]) == 1050
    assert envelope["data"]["total"] == 1050


@respx.mock
async def test_positions_stops_on_short_page_when_total_missing():
    def rows(start, count):
        return [{"ticker": f"T{i}", "quantity": 1} for i in range(start, start + count)]

    respx.get(f"{BASE}/summary/actives/1234567/Ticker", params={"start": "0"}).respond(
        json={"data": rows(0, 50), "weighted": {}, "draw": 0}
    )
    respx.get(f"{BASE}/summary/actives/1234567/Ticker", params={"start": "50"}).respond(
        json={"data": rows(50, 7), "weighted": {}, "draw": 0}
    )
    envelope = await make_client().get_positions("Ticker")
    assert len(envelope["data"]["data"]) == 57
    assert envelope["data"]["total"] == 57
    assert envelope["data"]["truncated"] is False  # no declared total to miss


@respx.mock
@pytest.mark.parametrize("declared", [0, -5, 3])
async def test_positions_never_trust_an_impossible_declared_total(declared):
    """A non-positive total, or one the first full page already exceeds, can
    end neither the walk nor vouch for completeness: the walk continues until
    the short page."""

    def rows(start, count):
        return [{"ticker": f"T{i}", "quantity": 1} for i in range(start, start + count)]

    respx.get(f"{BASE}/summary/actives/1234567/Ticker", params={"start": "0"}).respond(
        json={"total": declared, "data": rows(0, 50), "weighted": {}, "draw": 0}
    )
    respx.get(f"{BASE}/summary/actives/1234567/Ticker", params={"start": "50"}).respond(
        json={"total": declared, "data": rows(50, 20), "weighted": {}, "draw": 0}
    )
    envelope = await make_client().get_positions("Ticker")
    assert len(envelope["data"]["data"]) == 70
    assert envelope["data"]["total"] == 70
    assert envelope["data"]["truncated"] is False


@respx.mock
async def test_positions_adopt_a_larger_total_declared_by_a_later_page():
    """A total that grows across pages must keep the walk going: stopping at
    the first declaration would report truncated=false on a list the source
    itself says is incomplete."""

    def rows(start, count):
        return [{"ticker": f"T{i}", "quantity": 1} for i in range(start, start + count)]

    respx.get(f"{BASE}/summary/actives/1234567/Ticker", params={"start": "0"}).respond(
        json={"total": 100, "data": rows(0, 50), "weighted": {}, "draw": 0}
    )
    respx.get(f"{BASE}/summary/actives/1234567/Ticker", params={"start": "50"}).respond(
        json={"total": 200, "data": rows(50, 50), "weighted": {}, "draw": 0}
    )
    third = respx.get(
        f"{BASE}/summary/actives/1234567/Ticker", params={"start": "100"}
    ).respond(json={"total": 100, "data": rows(100, 30), "weighted": {}, "draw": 0})
    envelope = await make_client().get_positions("Ticker")
    assert third.called  # page 2 raised the bar, so collection continued
    assert len(envelope["data"]["data"]) == 130
    # A smaller later declaration never lowers it: 130 < 200 is incomplete.
    assert envelope["data"]["truncated"] is True


@respx.mock
async def test_positions_flag_a_page_cap_stop_under_an_impossible_total(monkeypatch):
    """The early-break failure the review found: an impossible total must never
    turn an incomplete walk into truncated=false."""
    monkeypatch.setattr(wallet_client, "MAX_POSITION_PAGES", 2)
    route = respx.get(f"{BASE}/summary/actives/1234567/Ticker")

    def endless(request):
        start = int(request.url.params["start"])
        rows = [{"ticker": f"T{i}"} for i in range(start, start + 50)]
        return httpx.Response(200, json={"total": 0, "data": rows, "draw": 0})

    route.side_effect = endless
    envelope = await make_client().get_positions("Ticker")
    assert route.call_count == 2
    assert envelope["data"]["truncated"] is True


@pytest.mark.parametrize(
    "today,start",
    [
        (datetime.date(2024, 2, 29), "2023-02-28"),
        (datetime.date(2026, 10, 17), "2025-10-17"),
    ],
)
async def test_default_earnings_uses_calendar_year(monkeypatch, today, start):
    class FixedDate(datetime.date):
        @classmethod
        def today(cls):
            return today

    monkeypatch.setattr(
        wallet_client,
        "datetime",
        SimpleNamespace(date=FixedDate, datetime=datetime.datetime),
    )
    with respx.mock:
        route = respx.get(f"{BASE}/earnings/total-period/1234567").respond(
            json={"sum": 0.0}
        )
        barchart = respx.get(url__startswith=f"{BASE}/earnings/barchart/").respond(
            json=[]
        )
        await make_client().get_earnings()
    received = barchart.calls[0].request.url.params["period_date"]
    assert received == f"{start},{today.isoformat()}"
    assert route.calls[0].request.url.params["start_date"] == start
    assert route.calls[0].request.url.params["end_date"] == today.isoformat()


@respx.mock
async def test_is_stale_follows_the_cache_monotonic_age_not_the_wall_clock(
    monkeypatch,
):
    respx.get(f"{BASE}{PATH}").respond(json=PAYLOAD)
    client = make_client(ttl_seconds=600)
    fresh = await client.request(PATH)
    assert client.is_stale(fresh) is False  # straight from the source

    hit = await client.request(PATH)
    assert hit["cached"] is True
    assert client.is_stale(hit) is False  # regular hit inside the TTL

    # A wall clock stepped backwards (fetched_at in the future) changes nothing:
    # only the monotonic age of the cache entry decides.
    key = next(iter(client._cache))
    cached_at, _, data = client._cache[key]
    client._cache[key] = (cached_at - 601, "2999-01-01T00:00:00+00:00", data)
    aged = {"cached": True, "fetched_at": "2999-01-01T00:00:00+00:00", "data": data}
    assert client.is_stale(aged) is True


def test_cached_envelope_of_unknown_provenance_counts_as_stale():
    envelope = {"cached": True, "fetched_at": wallet_client._now_iso(), "data": {}}
    assert make_client().is_stale(envelope) is True


@respx.mock
async def test_response_larger_than_the_cap_is_refused_before_caching(monkeypatch):
    monkeypatch.setattr(wallet_client, "MAX_RESPONSE_BYTES", 64)
    respx.get(f"{BASE}{PATH}").respond(json={"applied": 1.0, "equity": "x" * 200})
    client = make_client()
    with pytest.raises(SourceError) as excinfo:
        await client.request(PATH)
    assert excinfo.value.code == "unexpected_format"
    assert "larger than 64 bytes" in str(excinfo.value)
    assert client._cache == {}


@respx.mock
async def test_declared_oversized_body_is_refused_without_reading_it(monkeypatch):
    monkeypatch.setattr(wallet_client, "MAX_RESPONSE_BYTES", 64)
    respx.get(f"{BASE}{PATH}").respond(
        content=b"{}", headers={"content-length": "999999999"}
    )
    with pytest.raises(SourceError) as excinfo:
        await make_client().request(PATH)
    assert excinfo.value.code == "unexpected_format"


@respx.mock
async def test_cache_is_bounded_and_evicts_the_oldest_entries(monkeypatch):
    monkeypatch.setattr(wallet_client, "MAX_CACHE_ENTRIES", 3)
    respx.get(url__regex=rf"{BASE}/q/\d+").respond(json=PAYLOAD)
    client = make_client()
    for i in range(5):
        await client.request(f"/q/{i}")
    paths = [key[1] for key in client._cache]
    assert paths == ["/q/2", "/q/3", "/q/4"]


@respx.mock
async def test_entries_too_old_even_for_stale_use_are_purged():
    respx.get(url__regex=rf"{BASE}/q/\w+").respond(json=PAYLOAD)
    client = make_client(max_stale_seconds=60)
    await client.request("/q/old")
    key = next(iter(client._cache))
    _, fetched_at, data = client._cache[key]
    client._cache[key] = (time.monotonic() - 3600, fetched_at, data)

    await client.request("/q/1")

    assert [key[1] for key in client._cache] == ["/q/1"]


@respx.mock
async def test_positions_stop_at_the_page_cap_on_endless_new_rows(monkeypatch):
    monkeypatch.setattr(wallet_client, "MAX_POSITION_PAGES", 3)
    route = respx.get(f"{BASE}/summary/actives/1234567/Ticker")

    def endless(request):
        start = int(request.url.params["start"])
        rows = [{"ticker": f"T{i}"} for i in range(start, start + 50)]
        return httpx.Response(200, json={"data": rows, "weighted": {}, "draw": 0})

    route.side_effect = endless
    envelope = await make_client().get_positions("Ticker")

    assert route.call_count == 3
    assert envelope["data"]["total"] == len(envelope["data"]["data"]) == 150
    assert envelope["data"]["truncated"] is True


FIXTURE_301 = (
    Path(__file__).resolve().parents[1] / "fixtures" / "proxy_301_access_denied.json"
)
PROXY = wallet_client.WALLET_PROXY_BASE_URL
SUMMARY_URL = f"{PROXY}/summary/metrics/1234567"


def _recorded_301() -> httpx.Response:
    recorded = json.loads(FIXTURE_301.read_text(encoding="utf-8"))
    return httpx.Response(
        recorded["status_code"],
        headers=recorded["headers"],
        content=recorded["body"].encode("utf-8"),
    )


def _proxy_client(**kwargs) -> WalletClient:
    return WalletClient(PROXY, wallet_id="1234567", **kwargs)


@respx.mock
async def test_recorded_301_without_location_is_access_denied_not_unexpected_format():
    route = respx.get(SUMMARY_URL).mock(return_value=_recorded_301())

    with pytest.raises(SourceError) as excinfo:
        await _proxy_client().request("/summary/metrics/1234567")

    assert excinfo.value.code == "access_denied"
    assert excinfo.value.status_code == 301
    assert route.call_count == 1


@respx.mock
async def test_access_denied_is_decided_before_the_body_is_read(monkeypatch):
    async def explode(response, path):
        raise AssertionError("the body of a refused request must not be read")

    monkeypatch.setattr(wallet_client, "_read_capped", explode)
    respx.get(SUMMARY_URL).mock(return_value=_recorded_301())

    with pytest.raises(SourceError) as excinfo:
        await _proxy_client().request("/summary/metrics/1234567")

    assert excinfo.value.code == "access_denied"


@pytest.mark.parametrize("status", [301, 302, 307, 401, 403])
@respx.mock
async def test_proxy_3xx_401_and_403_are_access_denied(status):
    respx.get(SUMMARY_URL).mock(return_value=httpx.Response(status))

    with pytest.raises(SourceError) as excinfo:
        await _proxy_client().request("/summary/metrics/1234567")

    assert excinfo.value.code == "access_denied"
    assert excinfo.value.status_code == status


@respx.mock
async def test_access_denied_is_never_cached():
    route = respx.get(SUMMARY_URL).mock(return_value=_recorded_301())
    client = _proxy_client()

    with pytest.raises(SourceError):
        await client.request("/summary/metrics/1234567")
    route.mock(return_value=httpx.Response(200, json=PAYLOAD))
    envelope = await client.request("/summary/metrics/1234567")

    assert route.call_count == 2
    assert envelope["cached"] is False


@pytest.mark.parametrize("status", [301, 401, 403])
@respx.mock
async def test_access_denied_never_serves_an_expired_cache_entry(status):
    route = respx.get(SUMMARY_URL).mock(return_value=httpx.Response(200, json=PAYLOAD))
    client = _proxy_client(ttl_seconds=600, max_stale_seconds=86400)
    await client.request("/summary/metrics/1234567")
    key = next(iter(client._cache))
    _, fetched_at, data = client._cache[key]
    client._cache[key] = (time.monotonic() - 700, fetched_at, data)
    route.mock(return_value=httpx.Response(status))

    with pytest.raises(SourceError) as excinfo:
        await client.request("/summary/metrics/1234567")

    assert excinfo.value.code == "access_denied"


@pytest.mark.parametrize("status", [404, 410, 500, 503])
@respx.mock
async def test_other_statuses_on_the_proxy_stay_source_unavailable(status):
    respx.get(SUMMARY_URL).mock(return_value=httpx.Response(status))

    with pytest.raises(SourceError) as excinfo:
        await _proxy_client().request("/summary/metrics/1234567")

    assert excinfo.value.code == "source_unavailable"
    assert excinfo.value.status_code == status


@respx.mock
async def test_3xx_on_the_quote_api_is_not_unexpected_format():
    url = f"{wallet_client.REST_BASE_URL}/assets/tickers/PETR4"
    respx.get(url).mock(return_value=httpx.Response(302))

    with pytest.raises(SourceError) as excinfo:
        await WalletClient(wallet_client.REST_BASE_URL).request("/assets/tickers/PETR4")

    assert excinfo.value.code == "source_unavailable"


@pytest.mark.parametrize(
    ("mock", "expected"),
    [
        ({"return_value": httpx.Response(200, json=PAYLOAD)}, "valid"),
        ({"return_value": httpx.Response(301)}, "access_denied"),
        ({"return_value": httpx.Response(401)}, "access_denied"),
        ({"return_value": httpx.Response(403)}, "access_denied"),
        ({"return_value": httpx.Response(404)}, "not_found"),
        ({"return_value": httpx.Response(500)}, "unavailable"),
        ({"return_value": httpx.Response(429)}, "unavailable"),
        ({"side_effect": httpx.ConnectTimeout("timed out")}, "unavailable"),
    ],
)
@respx.mock
async def test_check_wallet_classifies_the_source_answer(mock, expected):
    respx.get(SUMMARY_URL).mock(**mock)

    assert await wallet_client.check_wallet("1234567") == expected


@respx.mock
async def test_check_wallet_sends_the_credential_as_hash():
    route = respx.get(SUMMARY_URL).mock(return_value=httpx.Response(200, json=PAYLOAD))

    assert await wallet_client.check_wallet("1234567", "abc_DEF-123") == "valid"

    assert route.calls.last.request.url.params["hash"] == "abc_DEF-123"


@respx.mock
async def test_check_wallet_without_credential_sends_no_hash():
    route = respx.get(SUMMARY_URL).mock(return_value=httpx.Response(200, json=PAYLOAD))

    await wallet_client.check_wallet("1234567")

    assert "hash" not in route.calls.last.request.url.params


EARNINGS_TOTAL = f"{BASE}/earnings/total-period/1234567"
EARNINGS_RECEIVED = f"{BASE}/earnings/barchart/1234567/received"
EARNINGS_FUTURE = f"{BASE}/earnings/barchart/1234567/future"
BARCHART = {
    "2026": {
        "year": 2026,
        "total": 12.5,
        "avg": 1.04,
        "months": [
            {"month": "2026-01", "categories": [], "amount": 0},
            {"month": "2026-02", "categories": {"FIIs": 12.5}, "amount": 12.5},
        ],
    }
}


@respx.mock
async def test_earnings_merges_the_total_with_received_and_future_payloads():
    respx.get(EARNINGS_TOTAL).respond(json={"sum": 20})
    received = respx.get(EARNINGS_RECEIVED).respond(json=BARCHART)
    future = respx.get(EARNINGS_FUTURE).respond(json=[])
    envelope = await make_client().get_earnings("2026-01-01", "2026-12-31")
    assert envelope["data"] == {"sum": 20, "received": BARCHART, "future": []}
    assert envelope["cached"] is False
    assert received.calls[0].request.url.params["period_date"] == (
        "2026-01-01,2026-12-31"
    )
    # unfiltered: a window ending today would always leave `future` empty
    assert future.calls[0].request.url.params["period_date"] == ","


def _barchart_with(**month):
    base = {"month": "2026-01", "categories": {"FIIs": 1.0}, "amount": 1.0}
    return {"2026": {"total": 1.0, "months": [{**base, **month}]}}


@pytest.mark.parametrize(
    "body",
    [
        "{}x",
        '"2026"',
        "[1]",
        '{"2026": {"months": []}}',
        '{"2026": {"total": 1}}',
        '{"2026": {"total": true, "months": []}}',
        '{"2026": {"total": NaN, "months": []}}',
        json.dumps(_barchart_with(amount="1.0")),
        json.dumps(_barchart_with(amount=False)),
        json.dumps(_barchart_with(categories=["FIIs"])),
        json.dumps(_barchart_with(categories={"FIIs": "1.0"})),
        '{"2026": {"total": 1, "avg": NaN, "months": []}}',
        '{"2026": {"total": 1, "avg": "1,04", "months": []}}',
        '{"2026": {"total": 1, "avg": null, "months": []}}',
    ],
)
@pytest.mark.parametrize("broken", [EARNINGS_RECEIVED, EARNINGS_FUTURE])
@respx.mock
async def test_earnings_rejects_barchart_drift_before_caching(broken, body):
    respx.get(EARNINGS_TOTAL).respond(json={"sum": 1})
    other = EARNINGS_FUTURE if broken == EARNINGS_RECEIVED else EARNINGS_RECEIVED
    respx.get(other).respond(json=[])
    route = respx.get(broken).respond(content=body.encode())
    client = make_client()
    for _ in range(2):
        with pytest.raises(SourceError) as excinfo:
            await client.get_earnings("2026-01-01", "2026-12-31")
        assert excinfo.value.code == "unexpected_format"
        assert "1234567" not in excinfo.value.message
    assert route.call_count == 2


@respx.mock
async def test_earnings_fails_whole_when_one_part_is_down():
    respx.get(EARNINGS_TOTAL).respond(json={"sum": 1})
    respx.get(EARNINGS_RECEIVED).respond(json=[])
    respx.get(EARNINGS_FUTURE).respond(status_code=500)
    with pytest.raises(SourceError) as excinfo:
        await make_client().get_earnings("2026-01-01", "2026-12-31")
    assert excinfo.value.code == "source_unavailable"


@respx.mock
async def test_earnings_envelope_reports_the_oldest_part(monkeypatch):
    stamps = iter(
        [
            "2026-11-26T12:00:00-03:00",
            "2026-11-26T11:00:00-03:00",
            "2026-11-26T13:00:00-03:00",
        ]
    )
    monkeypatch.setattr(wallet_client, "_now_iso", lambda: next(stamps))
    respx.get(EARNINGS_TOTAL).respond(json={"sum": 1})
    respx.get(EARNINGS_RECEIVED).respond(json=[])
    respx.get(EARNINGS_FUTURE).respond(json=[])
    client = make_client()
    first = await client.get_earnings("2026-01-01", "2026-12-31")
    again = await client.get_earnings("2026-01-01", "2026-12-31")
    assert first["fetched_at"] == "2026-11-26T11:00:00-03:00"
    assert again == {**first, "cached": True}


@respx.mock
async def test_earnings_accepts_a_barchart_year_without_avg():
    body = _barchart_with()
    respx.get(EARNINGS_TOTAL).respond(json={"sum": 1})
    respx.get(EARNINGS_RECEIVED).respond(json=body)
    respx.get(EARNINGS_FUTURE).respond(json=[])
    envelope = await make_client().get_earnings("2026-01-01", "2026-12-31")
    assert envelope["data"]["received"] == body


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", '"1.0"', "true"])
@respx.mock
async def test_earnings_rejects_a_non_finite_total_before_caching(value):
    route = respx.get(EARNINGS_TOTAL).respond(content=f'{{"sum": {value}}}'.encode())
    client = make_client()
    for _ in range(2):
        with pytest.raises(SourceError) as excinfo:
            await client.get_earnings("2026-01-01", "2026-12-31")
        assert excinfo.value.code == "unexpected_format"
        assert "1234567" not in excinfo.value.message
    assert route.call_count == 2


def _proxy_earnings_route(kind):
    path = "total-period/1234567" if kind == "total" else f"barchart/1234567/{kind}"
    return respx.get(f"{PROXY}/earnings/{path}")


@pytest.mark.parametrize("status", [404, 429])
@pytest.mark.parametrize("broken", ["received", "future"])
@respx.mock
async def test_barchart_4xx_does_not_blame_the_wallet_link(broken, status):
    _proxy_earnings_route("total").respond(json={"sum": 1})
    _proxy_earnings_route("future" if broken == "received" else "received").respond(
        json=[]
    )
    _proxy_earnings_route(broken).respond(status_code=status)
    with pytest.raises(SourceError) as excinfo:
        await _proxy_client().get_earnings("2026-01-01", "2026-12-31")
    assert excinfo.value.code == "source_unavailable"
    assert excinfo.value.status_code == status
    assert "open_wallet_setup" not in excinfo.value.message


@respx.mock
async def test_total_4xx_still_points_to_the_wallet_link():
    _proxy_earnings_route("total").respond(status_code=404)
    with pytest.raises(SourceError) as excinfo:
        await _proxy_client().get_earnings("2026-01-01", "2026-12-31")
    assert "open_wallet_setup" in excinfo.value.message
