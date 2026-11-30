from pathlib import Path
from contextlib import asynccontextmanager
from fastapi.testclient import TestClient
from app import main, fetcher

S = Path(__file__).parent / "samples"
HTML = (S / "keyfacts_DOCN.html").read_text() + (S / "donut_ANT.html").read_text()


async def fake_render(url): return HTML
async def noop(): pass


def test_api(tmp_path, monkeypatch):
    monkeypatch.setattr(fetcher, "render", fake_render)
    monkeypatch.setattr(fetcher, "start", noop)
    monkeypatch.setattr(fetcher, "stop", noop)
    monkeypatch.setattr(main, "STOCKS_FILE", tmp_path / "s.json")
    with TestClient(main.app) as c:
        assert c.post("/api/stocks", json={"ticker": "nvda"}).json() == ["NVDA"]
        assert c.post("/api/stocks", json={"ticker": "../x"}).status_code == 422
        d = c.get("/api/stocks/NVDA").json()
        assert d["ratings"]["total"] == 17 and d["facts"][0]["label"] == "Sector"
        assert d["url"].endswith("/NVDA")
        assert c.delete("/api/stocks/NVDA").json() == []
        assert c.get("/").status_code == 200
