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


def test_parse_cnn_api_data():
    data = {
        "profile": {
            "symbol": "DOCN",
            "sector": "Technology Services",
            "industry": "Internet Software",
            "num_of_employees": 1462,
            "year_founded": 2012,
            "website_url": "http://www.digitalocean.com",
            "latest_ticker_data": {
                "current_price": 43.1,
                "price_change_from_prev_close": -0.4,
                "percent_change_from_prev_close": -0.0092,
                "current_day_low": 42.77,
                "current_day_high": 43.2,
                "low_52_week": 42.77,
                "high_52_week": 187.5,
            },
            "market_cap": 8670,
            "pe_ratio": 237.261,
            "next_earnings_date": "2027-02-25",
            "annual_dividend_yield": 0.02,
            "ex_dividend_date": "2026-12-02",
            "div_pay_date": "2026-12-23",
            "description": "DigitalOcean Holdings",
        },
        "ratings": {
            "num_of_analysts": 17,
            "num_of_buys": 15,
            "percent_buys": 88.0,
            "num_of_holds": 2,
            "percent_holds": 12.0,
            "num_of_sells": 0,
            "percent_sells": 0.0,
        },
        "news": [
            {
                "title": "Older report",
                "url": "https://edition.cnn.com/markets/stocks/news/older",
                "date": "Nov 24, 2026",
                "time": "5:41pm ET",
                "source": "by TipRanks",
            },
            {
                "title": "Latest report",
                "url": "https://edition.cnn.com/markets/stocks/news/latest",
                "date": "Nov 27, 2026",
                "time": "4:33pm ET",
                "source": "by TipRanks",
            },
            {
                "title": "Unsafe link",
                "url": "javascript:alert(1)",
                "date": "Nov 28, 2026",
            },
        ],
    }

    result = parser.parse_api_data(data, "DOCN")
    facts = {item["label"]: item for item in result["facts"]}
    assert result["description"] == "DigitalOcean Holdings"
    assert facts["Employees"]["value"] == "1,462"
    assert facts["Market cap"]["value"] == "8.67B"
    assert facts["P/E ratio"]["value"] == "237.26x"
    assert facts["Dividend yield"]["value"] == "0.02%"
    assert facts["Website"]["value"] == "www.digitalocean.com"
    assert facts["Website"]["href"] == "http://www.digitalocean.com"
    assert result["ranges"][-1] == {"label": "52-week range", "low": 42.77, "high": 187.5}
    assert result["ratings"]["counts"] == {"buy": 15, "hold": 2, "sell": 0}
    assert result["price"] == {"current": 43.1, "change": -0.4, "percent_change": -0.0092}
    assert [item["title"] for item in result["news"]] == ["Latest report", "Older report"]
    assert result["news"][0]["source"] == "TipRanks"


def test_parse_price_from_cnn_page():
    html = (S / "keyfacts_DOCN.html").read_text()
    html += '<div class="pricing-container"><div class="price">12.34</div></div>'
    assert parser.parse_page(html, "DOCN")["price"] == {
        "current": 12.34,
        "change": None,
        "percent_change": None,
    }


def test_parse_cnn_company_news_from_page():
    html = (S / "keyfacts_DOCN.html").read_text()
    html += """
    <div class="tab-zone__items">
      <a class="markets-company-news__item" href="https://www.tipranks.com/news/example">
        <span class="markets-company-news__item--day">Today</span>
        <span class="markets-company-news__item--time">8:45am ET</span>
        <span class="markets-company-news__item--title">Company announcement</span>
        <span class="markets-company-news__item--byline">by TipRanks</span>
      </a>
    </div>
    """

    news = parser.parse_page(html, "DOCN")["news"]
    assert news == [{
        "title": "Company announcement",
        "url": "https://www.tipranks.com/news/example",
        "date": "Today",
        "time": "8:45am ET",
        "source": "TipRanks",
    }]


def test_parse_cnn_chart_data():
    result = parser.parse_chart_data({
        "series": [
            {"symbol": "DOCN", "current_price": 42.8, "event_time": "2026-12-01T14:30:00+00:00"},
            {"symbol": "DOCN", "current_price": 43.1, "event_time": "2026-12-01T14:31:00+00:00"},
        ],
        "quote": {
            "symbol": "DOCN",
            "current_price": 43.1,
            "price_change_from_prev_close": 0.3,
            "percent_change_from_prev_close": 0.007,
            "prev_close_price": 42.8,
            "last_updated": "2026-12-01T14:31:00+00:00",
        },
    }, "DOCN")

    assert result == {
        "ticker": "DOCN",
        "points": [
            {"time": "2026-12-01T14:30:00+00:00", "price": 42.8},
            {"time": "2026-12-01T14:31:00+00:00", "price": 43.1},
        ],
        "price": {"current": 43.1, "change": 0.3, "percent_change": 0.007},
        "previous_close": 42.8,
        "updated_at": "2026-12-01T14:31:00+00:00",
    }


def test_parse_chart_data_rejects_mismatched_ticker():
    try:
        parser.parse_chart_data({
            "series": [{"symbol": "PL", "current_price": 43.1, "event_time": "2026-12-01T14:31:00+00:00"}],
        }, "DOCN")
    except ValueError as error:
        assert "no de DOCN" in str(error)
    else:
        raise AssertionError("Se deben rechazar puntos de otro ticker.")


def test_aggregate_portfolio_chart_weights_each_favorite_by_share_count():
    result = parser.aggregate_portfolio_chart([
        {
            "ticker": "DOCN",
            "shares": 0.5,
            "previous_close": 100,
            "price": {"current": 102},
            "updated_at": "2026-12-01T14:32:00+00:00",
            "points": [
                {"time": "2026-12-01T14:30:00+00:00", "price": 101},
                {"time": "2026-12-01T14:31:00+00:00", "price": 102},
            ],
        },
        {
            "ticker": "PL",
            "shares": 3,
            "previous_close": 50,
            "price": {"current": 49},
            "updated_at": "2026-12-01T14:32:00+00:00",
            "points": [
                {"time": "2026-12-01T14:30:00+00:00", "price": 50.5},
                {"time": "2026-12-01T14:32:00+00:00", "price": 49},
            ],
        },
    ])

    assert result["tickers"] == ["DOCN", "PL"]
    assert result["shares_count"] == 3.5
    assert result["cost_basis"] == 200
    assert result["current_value"] == 198
    assert result["gain"] == -2
    assert result["percent_gain"] == -1
    assert result["points"][0]["gain"] == 0
    assert result["points"][-1]["gain"] == -2


def test_parse_tipranks_score_and_forecast():
    result = parser.parse_tipranks_data({
        "ticker": "DOCN",
        "smart_score": {"score": 9, "label": "Outperform"},
        "price_target": {"high": "$220.00", "average": "$160.00", "low": "$100.00"},
    }, "DOCN")

    assert result == {
        "smart_score": {"value": 9.0, "label": "Outperform"},
        "forecast": {"high": 220.0, "average": 160.0, "low": 100.0},
    }


def test_parse_tipranks_derives_high_and_low_from_analyst_targets():
    result = parser.parse_tipranks_data({
        "_assets_data": {
            "ticker": "DOCN",
            "smart_score": 9,
            "average_price_target": 160,
        },
        "_analyst_ratings": {
            "ratings": [
                {"ticker": "DOCN", "price_target": 100},
                {"ticker": "DOCN", "price_target": 220},
                {"ticker": "PL", "price_target": 500},
            ],
        },
    }, "DOCN")

    assert result == {
        "smart_score": {"value": 9.0, "label": None},
        "forecast": {"high": 220.0, "average": 160.0, "low": 100.0},
    }


def test_parse_tipranks_rejects_mismatched_ticker():
    try:
        parser.parse_tipranks_data({"ticker": "PL", "smart_score": 8}, "DOCN")
    except ValueError as error:
        assert "no de DOCN" in str(error)
    else:
        raise AssertionError("Se deben rechazar datos de otro ticker.")
