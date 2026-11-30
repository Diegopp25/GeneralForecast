from pathlib import Path
from bs4 import BeautifulSoup
from app import parser

S = Path(__file__).parent / "samples"


def test_keyfacts_docn():
    d = parser.parse_page((S / "keyfacts_DOCN.html").read_text(), "DOCN")
    f = {x["label"]: x["value"] for x in d["facts"]}
    assert f["Sector"] == "Technology Services" and f["Employees"] == "1,462"
    assert f["Market cap"] == "8.67B" and f["P/E ratio"] == "237.26x"
    assert f["Next earnings date"] == "Feb 25, 2027" and f["Dividend yield"] == "n/a"
    assert d["facts"][-1]["label"] == "Dividend pay date"
    assert {"label": "52-week range", "low": 42.77, "high": 187.5} in d["ranges"]
    assert d["description"].startswith("DigitalOcean Holdings")
    assert any(x.get("href") == "http://www.digitalocean.com" for x in d["facts"])
    assert d["ratings"] is None  # este archivo no trae el donut


def test_ratings_ant():
    r = parser.parse_ratings(BeautifulSoup((S / "donut_ANT.html").read_text(), "html.parser"))
    assert r["total"] == 17 and r["pct"] == {"buy": 88.0, "hold": 12.0, "sell": 0.0}
    assert r["counts"] == {"buy": 15, "hold": 2, "sell": 0}
