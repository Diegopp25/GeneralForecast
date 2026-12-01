"""Parsers puros (sin red): reciben HTML ya renderizado y devuelven dicts.
Si CNN cambia su HTML, solo hay que tocar este archivo."""
import re
from calendar import month_abbr
from datetime import date
from urllib.parse import urlparse
from bs4 import BeautifulSoup


def _txt(el):
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)) if el else None


def _num(s):
    try:
        return float(str(s).replace(",", ""))
    except (TypeError, ValueError):
        return None


def parse_keyfacts(soup):
    root = soup.select_one(".markets-keyfacts")
    if not root:
        return None
    out = {"description": _txt(root.select_one(".markets-keyfacts__column-one--about-paragraph-text")),
           "facts": [], "ranges": []}
    for label in root.select(".markets-keyfacts__label"):
        value = label.find_next_sibling(class_="markets-keyfacts__value")
        if value is None:
            continue
        name = _txt(label)
        if "range" in (value.get("class") or []):
            low, high = value.select_one(".low__text"), value.select_one(".high__text")
            out["ranges"].append({"label": name, "low": _num(_txt(low)), "high": _num(_txt(high))})
        else:
            item = {"label": name, "value": _txt(value)}
            a = value.select_one("a[href]")
            if a:
                item["href"] = a["href"]
            out["facts"].append(item)
    return out


def parse_ratings(soup):
    root = soup.select_one(".markets-donut-chart")
    if not root:
        return None
    m = re.match(r"\s*(\d+)", _txt(root.select_one(".markets-donut-chart__title")) or "")
    total = int(m.group(1)) if m else None
    pct = {}
    for li in root.select(".markets-donut-chart__legend--key"):
        name = _txt(li.select_one(".markets-donut-chart__legend--key-name"))
        val = re.search(r"(\d+(?:\.\d+)?)\s*%", _txt(li.select_one(".markets-donut-chart__legend--key-value")) or "")
        if name and val:
            pct[name.lower()] = float(val.group(1))
    if not pct:  # el JS de CNN no llegó a rellenar el donut, o mostró el mensaje de "no disponible"
        return None
    counts = {k: round(v * total / 100) for k, v in pct.items()} if total else {}
    return {"total": total, "pct": pct, "counts": counts}


def parse_page(html, ticker):
    soup = BeautifulSoup(html, "html.parser")
    kf = parse_keyfacts(soup)
    if kf is None:
        raise ValueError("No encontré la sección de datos clave (.markets-keyfacts) en la página.")
    price_value = _num(_txt(soup.select_one(".pricing-container .price")))
    price = {"current": price_value, "change": None, "percent_change": None} if price_value is not None else None
    return {"ticker": ticker, **kf, "ratings": parse_ratings(soup), "price": price}


def _date_label(value):
    try:
        d = date.fromisoformat(value)
    except (TypeError, ValueError):
        return value
    return f"{month_abbr[d.month]} {d.day}, {d.year}"


def _market_cap_label(value):
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    if amount >= 1_000_000:
        return f"{amount / 1_000_000:.2f}T"
    if amount >= 1_000:
        return f"{amount / 1_000:.2f}B"
    return f"{amount:.2f}M"


def parse_api_data(data, ticker):
    profile = data.get("profile") or {}
    if not profile or profile.get("symbol", "").upper() != ticker:
        raise ValueError(f"CNN no devolvió un perfil válido para {ticker}.")

    facts, ranges = [], []

    def add_fact(label, value, href=None):
        if value is not None and value != "":
            item = {"label": label, "value": str(value)}
            if href:
                item["href"] = href
            facts.append(item)

    add_fact("Sector", profile.get("sector"))
    add_fact("Industry", profile.get("industry"))
    employees = profile.get("num_of_employees")
    add_fact("Employees", f"{int(employees):,}" if employees is not None else None)
    add_fact("Founded", profile.get("year_founded"))

    website = profile.get("website_url")
    if website:
        parsed = urlparse(website if "://" in website else f"https://{website}")
        add_fact("Website", parsed.netloc, website)

    latest = profile.get("latest_ticker_data") or {}
    current_price = _num(latest.get("current_price"))
    price = None
    if current_price is not None:
        price = {
            "current": current_price,
            "change": _num(latest.get("price_change_from_prev_close")),
            "percent_change": _num(latest.get("percent_change_from_prev_close")),
        }
    for label, low, high in (
        ("1-day range", latest.get("current_day_low"), latest.get("current_day_high")),
        ("52-week range", latest.get("low_52_week"), latest.get("high_52_week")),
    ):
        if low is not None and high is not None:
            ranges.append({"label": label, "low": low, "high": high})

    add_fact("Market cap", _market_cap_label(profile.get("market_cap")))
    pe_ratio = profile.get("pe_ratio")
    add_fact("P/E ratio", f"{float(pe_ratio):.2f}x" if pe_ratio is not None else None)
    add_fact("Next earnings date", _date_label(profile.get("next_earnings_date")))
    dividend_yield = profile.get("annual_dividend_yield")
    add_fact("Dividend yield", f"{float(dividend_yield):g}%" if dividend_yield is not None else None)
    add_fact("Ex-dividend date", _date_label(profile.get("ex_dividend_date")))
    add_fact("Dividend pay date", _date_label(profile.get("div_pay_date")))

    ratings_data = data.get("ratings")
    ratings = None
    if ratings_data:
        pct = {
            "buy": round(float(ratings_data.get("percent_buys", 0)), 1),
            "hold": round(float(ratings_data.get("percent_holds", 0)), 1),
            "sell": round(float(ratings_data.get("percent_sells", 0)), 1),
        }
        counts = {
            "buy": int(ratings_data.get("num_of_buys", 0)),
            "hold": int(ratings_data.get("num_of_holds", 0)),
            "sell": int(ratings_data.get("num_of_sells", 0)),
        }
        ratings = {"total": int(ratings_data.get("num_of_analysts", 0)),
                   "pct": pct, "counts": counts}

    return {
        "ticker": ticker,
        "description": profile.get("description"),
        "facts": facts,
        "ranges": ranges,
        "ratings": ratings,
        "price": price,
    }
