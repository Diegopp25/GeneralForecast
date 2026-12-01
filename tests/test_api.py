import json
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi.testclient import TestClient
from app import main, fetcher

S = Path(__file__).parent / "samples"
HTML = (S / "keyfacts_DOCN.html").read_text() + (S / "donut_ANT.html").read_text()


async def fake_render(url): return HTML
async def noop(): pass
async def unavailable_api(ticker): raise fetcher.CNNApiError("API no disponible")
async def fail_render(url): raise AssertionError("No debería usar Playwright cuando la API funciona")


def test_api(tmp_path, monkeypatch):
    monkeypatch.setattr(fetcher, "render", fake_render)
    monkeypatch.setattr(fetcher, "fetch_api_data", unavailable_api)
    monkeypatch.setattr(fetcher, "start", noop)
    monkeypatch.setattr(fetcher, "stop", noop)
    monkeypatch.setattr(main, "STOCKS_FILE", tmp_path / "s.json")
    main.cache.pop("NVDA", None)
    (tmp_path / "s.json").write_text('["DOCN"]')
    with TestClient(main.app) as c:
        added = c.post("/api/stocks", json={"ticker": "nvda", "name": "NVIDIA Corporation"})
        assert added.json() == [
            {"ticker": "DOCN", "name": ""},
            {"ticker": "NVDA", "name": "NVIDIA Corporation"},
        ]
        assert c.post("/api/stocks", json={"ticker": "../x"}).status_code == 422
        d = c.get("/api/stocks/NVDA").json()
        assert d["ratings"]["total"] == 17 and d["facts"][0]["label"] == "Sector"
        assert d["url"].endswith("/NVDA")
        assert c.delete("/api/stocks/NVDA").json() == [{"ticker": "DOCN", "name": ""}]
        assert c.get("/").status_code == 200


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
    async def api_data(ticker):
        return {"profile": {"symbol": ticker, "sector": "Technology"}, "ratings": []}

    monkeypatch.setattr(fetcher, "fetch_api_data", api_data)
    monkeypatch.setattr(fetcher, "render", fail_render)
    monkeypatch.setattr(fetcher, "start", noop)
    monkeypatch.setattr(fetcher, "stop", noop)
    monkeypatch.setattr(main, "STOCKS_FILE", tmp_path / "stocks.json")
    main.cache.pop("MSFT", None)
    with TestClient(main.app) as c:
        response = c.get("/api/stocks/MSFT")
        assert response.status_code == 200
        assert response.json()["facts"] == [{"label": "Sector", "value": "Technology"}]
        assert response.json()["ratings"] is None
