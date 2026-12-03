import asyncio
import json
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi.testclient import TestClient
from app import main, fetcher, parser

S = Path(__file__).parent / "samples"
HTML = (S / "keyfacts_DOCN.html").read_text() + (S / "donut_ANT.html").read_text()


async def fake_render(url): return HTML
async def noop(): pass
async def unavailable_api(ticker): raise fetcher.CNNApiError("API no disponible")
async def unavailable_tipranks(ticker): raise fetcher.TipRanksApiError("API no disponible")
async def fail_render(url): raise AssertionError("No debería usar Playwright cuando la API funciona")


def test_api(tmp_path, monkeypatch):
    monkeypatch.setattr(fetcher, "render", fake_render)
    monkeypatch.setattr(fetcher, "fetch_api_data", unavailable_api)
    monkeypatch.setattr(fetcher, "fetch_tipranks_data", unavailable_tipranks)
    monkeypatch.setattr(fetcher, "start", noop)
    monkeypatch.setattr(fetcher, "stop", noop)
    monkeypatch.setattr(main, "STOCKS_FILE", tmp_path / "s.json")
    main.cache.pop("NVDA", None)
    main.tipranks_cache.pop("NVDA", None)
    (tmp_path / "s.json").write_text('["DOCN"]')
    with TestClient(main.app) as c:
        added = c.post("/api/stocks", json={"ticker": "nvda", "name": "NVIDIA Corporation"})
        assert added.json() == [
            {"ticker": "DOCN", "name": "", "favorite": False, "shares": 0.0},
            {"ticker": "NVDA", "name": "NVIDIA Corporation", "favorite": False, "shares": 0.0},
        ]
        assert c.post("/api/stocks", json={"ticker": "../x"}).status_code == 422
        d = c.get("/api/stocks/NVDA").json()
        assert d["ratings"]["total"] == 17 and d["facts"][0]["label"] == "Sector"
        assert "tipranks" not in d
        tipranks = c.get("/api/stocks/NVDA/tipranks")
        assert tipranks.status_code == 502
        assert tipranks.json()["detail"] == "API no disponible"
        assert d["url"].endswith("/NVDA")
        assert c.delete("/api/stocks/NVDA").json() == [
            {"ticker": "DOCN", "name": "", "favorite": False, "shares": 0.0},
        ]
        assert c.get("/").status_code == 200


def test_favorites_are_persisted_separately_from_selected_stocks(tmp_path, monkeypatch):
    monkeypatch.setattr(fetcher, "start", noop)
    monkeypatch.setattr(fetcher, "stop", noop)
    monkeypatch.setattr(main, "STOCKS_FILE", tmp_path / "stocks.json")
    (tmp_path / "stocks.json").write_text(
        '[{"ticker":"DOCN","name":"DigitalOcean"},'
        '{"ticker":"PL","name":"Planet Labs","favorite":true}]'
    )

    with TestClient(main.app) as c:
        assert c.get("/api/stocks").json() == [
            {"ticker": "DOCN", "name": "DigitalOcean", "favorite": False, "shares": 0.0},
            {"ticker": "PL", "name": "Planet Labs", "favorite": True, "shares": 0.0},
        ]
        assert c.patch("/api/stocks/DOCN/favorite", json={"favorite": True}).json() == {
            "ticker": "DOCN", "favorite": True,
        }
        assert c.patch("/api/stocks/PL/favorite", json={"favorite": False}).json() == {
            "ticker": "PL", "favorite": False,
        }
        assert [stock["favorite"] for stock in c.get("/api/stocks").json()] == [True, False]
        assert c.patch("/api/stocks/MISSING/favorite", json={"favorite": True}).status_code == 404


def test_share_counts_are_saved_and_validated(tmp_path, monkeypatch):
    monkeypatch.setattr(fetcher, "start", noop)
    monkeypatch.setattr(fetcher, "stop", noop)
    monkeypatch.setattr(main, "STOCKS_FILE", tmp_path / "stocks.json")
    (tmp_path / "stocks.json").write_text('[{"ticker":"DOCN","name":"DigitalOcean"}]')

    with TestClient(main.app) as c:
        assert c.patch("/api/stocks/DOCN/shares", json={"shares": 2.5}).json() == {
            "ticker": "DOCN", "shares": 2.5,
        }
        assert c.get("/api/stocks").json()[0]["shares"] == 2.5
        assert c.patch("/api/stocks/DOCN/shares", json={"shares": -1}).status_code == 422
        assert c.patch("/api/stocks/DOCN/shares", json={"shares": "NaN"}).status_code == 422
        assert c.patch("/api/stocks/MISSING/shares", json={"shares": 1}).status_code == 404


def test_chart_endpoint_validates_period_and_returns_parsed_data(monkeypatch):
    async def chart_data(ticker, period):
        assert ticker == "DOCN" and period == "1D"
        return {
            "series": [{
                "symbol": "DOCN",
                "current_price": 43.1,
                "event_time": "2026-12-01T14:31:00+00:00",
            }],
            "quote": {
                "symbol": "DOCN",
                "current_price": 43.1,
                "price_change_from_prev_close": 0.3,
                "percent_change_from_prev_close": 0.007,
                "prev_close_price": 42.8,
            },
        }

    monkeypatch.setattr(fetcher, "fetch_chart_data", chart_data)
    main.chart_cache.pop(("DOCN", "1D"), None)
    with TestClient(main.app) as c:
        response = c.get("/api/stocks/DOCN/chart?period=1D")
        assert response.status_code == 200
        assert response.json()["points"] == [
            {"time": "2026-12-01T14:31:00+00:00", "price": 43.1},
        ]
        assert response.json()["price"]["current"] == 43.1
        assert response.json()["range"] == "1D"
        assert c.get("/api/stocks/DOCN/chart?period=15M").status_code == 422


def test_portfolio_chart_includes_only_favorites(tmp_path, monkeypatch):
    calls = []

    async def chart_data(ticker, period):
        calls.append((ticker, period))
        return {
            "series": [{
                "symbol": ticker,
                "current_price": 11,
                "event_time": "2026-12-01T14:30:00+00:00",
            }],
            "quote": {
                "symbol": ticker,
                "current_price": 11,
                "prev_close_price": 10,
                "last_updated": "2026-12-01T14:31:00+00:00",
            },
        }

    monkeypatch.setattr(fetcher, "fetch_chart_data", chart_data)
    monkeypatch.setattr(fetcher, "start", noop)
    monkeypatch.setattr(fetcher, "stop", noop)
    monkeypatch.setattr(main, "STOCKS_FILE", tmp_path / "stocks.json")
    (tmp_path / "stocks.json").write_text(
        '[{"ticker":"DOCN","name":"DigitalOcean","favorite":true,"shares":2},'
        '{"ticker":"PL","name":"Planet Labs","favorite":false,"shares":5}]'
    )
    main.chart_cache.pop(("DOCN", "1D"), None)
    main.chart_cache.pop(("PL", "1D"), None)

    with TestClient(main.app) as c:
        response = c.get("/api/portfolio/chart?refresh=1")
        assert response.status_code == 200
        assert response.json()["tickers"] == ["DOCN"]
        assert response.json()["cost_basis"] == 20
        assert response.json()["current_value"] == 22
        assert response.json()["gain"] == 2
        assert response.json()["shares_count"] == 2
        assert calls == [("DOCN", "1D")]


def test_search_endpoint(monkeypatch):
    monkeypatch.setattr(main, "search_yahoo", lambda query: [
        {"ticker": "NVDA", "name": "NVIDIA Corporation", "exchange": "NASDAQ"},
    ])
    with TestClient(main.app) as c:
        assert c.get("/api/search?q=NVIDIA").json() == [
            {"ticker": "NVDA", "name": "NVIDIA Corporation", "exchange": "NASDAQ"},
        ]
        assert c.get("/api/search?q=" + "x" * 81).status_code == 422


def test_search_yahoo_filters_non_equities_and_duplicates(monkeypatch):
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self):
            return json.dumps({"quotes": [
                {"quoteType": "EQUITY", "symbol": "NVDA", "longname": "NVIDIA Corporation", "exchDisp": "NASDAQ"},
                {"quoteType": "ETF", "symbol": "NVDA", "longname": "NVIDIA ETF"},
                {"quoteType": "EQUITY", "symbol": "NVDA", "longname": "NVIDIA Corporation"},
            ]}).encode()

    monkeypatch.setattr(main, "urlopen", lambda request, timeout: Response())
    assert main.search_yahoo("NVIDIA") == [
        {"ticker": "NVDA", "name": "NVIDIA Corporation", "exchange": "NASDAQ"},
    ]


def test_stock_uses_cnn_api_when_available(tmp_path, monkeypatch):
    tipranks_calls = []

    async def api_data(ticker):
        return {"profile": {"symbol": ticker, "sector": "Technology"}, "ratings": []}

    async def tipranks_data(ticker):
        tipranks_calls.append(ticker)
        return {
            "ticker": ticker,
            "smart_score": {"score": 9, "label": "Outperform"},
            "price_target": {"high": 220, "average": 160, "low": 100},
        }

    monkeypatch.setattr(fetcher, "fetch_api_data", api_data)
    monkeypatch.setattr(fetcher, "fetch_tipranks_data", tipranks_data)
    monkeypatch.setattr(fetcher, "render", fail_render)
    monkeypatch.setattr(fetcher, "start", noop)
    monkeypatch.setattr(fetcher, "stop", noop)
    monkeypatch.setattr(main, "STOCKS_FILE", tmp_path / "stocks.json")
    main.cache.pop("MSFT", None)
    main.tipranks_cache.pop("MSFT", None)
    with TestClient(main.app) as c:
        response = c.get("/api/stocks/MSFT")
        assert response.status_code == 200
        assert response.json()["facts"] == [{"label": "Sector", "value": "Technology"}]
        assert response.json()["ratings"] is None
        assert response.json()["news"] == []
        assert "tipranks" not in response.json()
        assert tipranks_calls == []

        tipranks_response = c.get("/api/stocks/MSFT/tipranks")
        assert tipranks_response.status_code == 200
        assert tipranks_response.json()["tipranks"] == {
            "smart_score": {"value": 9.0, "label": "Outperform"},
            "forecast": {"high": 220.0, "average": 160.0, "low": 100.0},
        }
        assert c.get("/api/stocks/MSFT?refresh=1").status_code == 200
        assert c.get("/api/stocks/MSFT/tipranks").status_code == 200
        assert tipranks_calls == ["MSFT"]


def test_tipranks_requires_an_api_key(monkeypatch):
    monkeypatch.delenv("TIPRANKS_API_KEY", raising=False)

    try:
        fetcher._call_tipranks_tool("get_assets_data", {"tickers": "DOCN"})
    except fetcher.TipRanksApiError as error:
        assert "TIPRANKS_API_KEY" in str(error)
    else:
        raise AssertionError("La consulta debe informar cuando falta la clave de API.")


def test_tipranks_fetches_individual_targets_when_range_is_missing(monkeypatch):
    calls = []

    def fake_call(tool_name, arguments):
        calls.append((tool_name, arguments))
        if tool_name == "get_assets_data":
            return {
                "ticker": "DOCN",
                "smart_score": 9,
                "average_price_target": 160,
            }
        return {"ratings": [
            {"ticker": "DOCN", "price_target": 100},
            {"ticker": "DOCN", "price_target": 220},
        ]}

    monkeypatch.setattr(fetcher, "_call_tipranks_tool", fake_call)

    result = asyncio.run(fetcher.fetch_tipranks_data("DOCN"))

    assert calls == [
        ("get_assets_data", {"tickers": "DOCN"}),
        ("get_recent_analyst_ratings", {"ticker": "DOCN"}),
    ]
    assert parser.parse_tipranks_data(result, "DOCN")["forecast"] == {
        "high": 220.0, "average": 160.0, "low": 100.0,
    }


def test_tipranks_mcp_client_uses_official_tool(monkeypatch):
    class Response:
        def __init__(self, payload, headers=None):
            self.payload = payload
            self.headers = headers or {}

        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self): return self.payload

    calls = []

    def fake_urlopen(request, timeout):
        body = json.loads(request.data)
        calls.append((body, request.headers))
        if body["method"] == "initialize":
            return Response(
                b'{"jsonrpc":"2.0","id":1,"result":{"protocolVersion":"2025-11-25"}}',
                {"Content-Type": "application/json", "Mcp-Session-Id": "session-1"},
            )
        if body["method"] == "notifications/initialized":
            return Response(b"", {})
        result = {
            "jsonrpc": "2.0",
            "id": 2,
            "result": {
                "structuredContent": {
                    "ticker": "DOCN",
                    "smart_score": 9,
                    "average_price_target": 160,
                    "high_price_target": 220,
                    "low_price_target": 100,
                },
            },
        }
        return Response(json.dumps(result).encode(), {"Content-Type": "application/json"})

    monkeypatch.setenv("TIPRANKS_API_KEY", "test-key")
    monkeypatch.setattr(fetcher, "urlopen", fake_urlopen)

    result = fetcher._call_tipranks_tool("get_assets_data", {"tickers": "DOCN"})

    assert result["ticker"] == "DOCN"
    assert [call[0]["method"] for call in calls] == [
        "initialize", "notifications/initialized", "tools/call",
    ]
    assert calls[-1][0]["params"] == {
        "name": "get_assets_data",
        "arguments": {"tickers": "DOCN"},
    }
    assert calls[-1][1]["Mcp-session-id"] == "session-1"
    assert calls[-1][1]["Mcp-protocol-version"] == "2025-11-25"
