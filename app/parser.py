"""Parsers puros (sin red): reciben HTML ya renderizado y devuelven dicts.
Si CNN cambia su HTML, solo hay que tocar este archivo."""
import re
from calendar import month_abbr
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse
from bs4 import BeautifulSoup


def _txt(el):
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)) if el else None


def _num(s):
    try:
        return float(str(s).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _pick(data, *names):
    if not isinstance(data, dict):
        return None
    normalized = {re.sub(r"[^a-z0-9]", "", key.lower()): value for key, value in data.items()}
    for name in names:
        key = re.sub(r"[^a-z0-9]", "", name.lower())
        if key in normalized:
            return normalized[key]
    return None


def _target_number(value):
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        match = re.search(r"-?\d[\d,]*(?:\.\d+)?", value)
        return _num(match.group(0)) if match else None
    return None


def _tipranks_stock(data, ticker):
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict) and str(_pick(item, "ticker", "symbol") or "").upper() == ticker:
                return item
        if len(data) == 1 and isinstance(data[0], dict):
            symbol = str(_pick(data[0], "ticker", "symbol") or "").upper()
            if symbol and symbol != ticker:
                raise ValueError(f"TipRanks devolvió datos de {symbol}, no de {ticker}.")
            return data[0]
        return None
    if not isinstance(data, dict):
        return None

    symbol = str(_pick(data, "ticker", "symbol") or "").upper()
    if symbol and symbol != ticker:
        raise ValueError(f"TipRanks devolvió datos de {symbol}, no de {ticker}.")
    if symbol:
        return data

    for key in ("data", "asset_data", "assetData", "assets", "assets_data", "assetsData",
                "results", "stocks", "items"):
        nested = data.get(key)
        if nested is not None:
            stock = _tipranks_stock(nested, ticker)
            if stock is not None:
                return stock
    if ticker in data and isinstance(data[ticker], dict):
        return _tipranks_stock(data[ticker], ticker)
    return data


def _analyst_target_values(data, ticker):
    if isinstance(data, list):
        values = []
        for item in data:
            values.extend(_analyst_target_values(item, ticker))
        return values
    if not isinstance(data, dict):
        return []

    symbol = str(_pick(data, "ticker", "symbol") or "").upper()
    if symbol and symbol != ticker:
        return []
    target = _target_number(_pick(
        data, "price_target", "priceTarget", "target_price", "targetPrice", "target",
    ))
    if target is not None:
        return [target]

    values = []
    for key in ("ratings", "analyst_ratings", "analystRatings", "analysts",
                "data", "results", "items"):
        nested = data.get(key)
        if nested is not None:
            values.extend(_analyst_target_values(nested, ticker))
    if ticker in data:
        values.extend(_analyst_target_values(data[ticker], ticker))
    return values


def needs_forecast_extremes(data, ticker):
    forecast = parse_tipranks_data(data, ticker)["forecast"] or {}
    return forecast.get("high") is None or forecast.get("low") is None


def parse_tipranks_data(data, ticker):
    is_combined = isinstance(data, dict) and "_assets_data" in data
    stock_data = data["_assets_data"] if is_combined else data
    analyst_data = data.get("_analyst_ratings") if is_combined else None
    forecast_error = data.get("_analyst_ratings_error") if is_combined else None
    stock = _tipranks_stock(stock_data, ticker)
    if stock is None:
        raise ValueError(f"TipRanks no devolvió datos para {ticker}.")

    score_data = _pick(stock, "smart_score", "smartScore", "smart_score_data")
    score = _target_number(score_data)
    score_label = None
    if isinstance(score_data, dict):
        score = _target_number(_pick(score_data, "score", "value"))
        score_label = _pick(score_data, "label", "rating", "sentiment")
    if score is None:
        score = _target_number(_pick(stock, "smart_score_value", "smartScoreValue"))
    if score_label is None:
        score_label = _pick(stock, "smart_score_label", "smartScoreLabel", "smart_score_rating")
    if score is not None and not 1 <= score <= 10:
        raise ValueError(f"TipRanks devolvió un Smart Score fuera de rango para {ticker}.")

    target_data = _pick(
        stock, "forecast", "analyst_forecast", "analystForecast",
        "price_target", "priceTarget", "price_target_data", "priceTargetData",
    )
    if not isinstance(target_data, dict):
        target_data = {}

    average = _target_number(_pick(
        target_data, "average", "avg", "mean", "median", "average_price_target",
        "averagePriceTarget", "avg_price_target", "avgPriceTarget", "price_target",
        "priceTarget", "target_price", "targetPrice", "median_price_target",
        "medianPriceTarget", "price_target_median", "priceTargetMedian",
        "target_median", "targetMedian",
    ))
    if average is None:
        average = _target_number(_pick(
            stock, "average_price_target", "averagePriceTarget", "avg_price_target",
            "avgPriceTarget", "target_price", "targetPrice", "price_target", "priceTarget",
        ))
    high = _target_number(_pick(
        target_data, "high", "highest", "high_price_target", "highPriceTarget",
        "price_target_high", "priceTargetHigh", "highest_price_target",
        "highestPriceTarget", "high_target", "highTarget", "high_forecast",
        "highForecast", "target_high", "targetHigh",
    ))
    low = _target_number(_pick(
        target_data, "low", "lowest", "low_price_target", "lowPriceTarget",
        "price_target_low", "priceTargetLow", "lowest_price_target",
        "lowestPriceTarget", "low_target", "lowTarget", "low_forecast",
        "lowForecast", "target_low", "targetLow",
    ))
    if high is None:
        high = _target_number(_pick(
            stock, "high_price_target", "highPriceTarget", "price_target_high",
            "priceTargetHigh", "high_target", "highTarget", "target_high", "targetHigh",
        ))
    if low is None:
        low = _target_number(_pick(
            stock, "low_price_target", "lowPriceTarget", "price_target_low",
            "priceTargetLow", "low_target", "lowTarget", "target_low", "targetLow",
        ))

    if analyst_data is not None and (high is None or low is None):
        targets = _analyst_target_values(analyst_data, ticker)
        if len(targets) >= 2:
            high = high if high is not None else max(targets)
            low = low if low is not None else min(targets)
        elif not forecast_error:
            forecast_error = "TipRanks no devolvió suficientes objetivos de analistas para mostrar Alto y Bajo."

    if score is None and average is None and high is None and low is None:
        raise ValueError(f"TipRanks no devolvió Smart Score ni pronóstico para {ticker}.")

    forecast = {"high": high, "average": average, "low": low}
    if high is not None and low is not None and high < low:
        raise ValueError(f"TipRanks devolvió un rango de pronóstico no válido para {ticker}.")
    result = {
        "smart_score": {"value": score, "label": score_label} if score is not None else None,
        "forecast": forecast if any(value is not None for value in forecast.values()) else None,
    }
    if forecast_error:
        result["forecast_error"] = str(forecast_error)
    return result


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


def _news_sort_date(date_value, time_value):
    normalized_date = str(date_value or "").strip()
    lowered_date = normalized_date.lower()
    today = datetime.now().date()
    if lowered_date == "today":
        article_date = today
    elif lowered_date == "yesterday":
        article_date = today - timedelta(days=1)
    else:
        article_date = None
        for date_format in ("%b %d, %Y", "%B %d, %Y", "%b %d", "%B %d"):
            try:
                parsed_date = datetime.strptime(normalized_date, date_format).date()
                article_date = parsed_date.replace(year=today.year) if "%Y" not in date_format else parsed_date
                break
            except ValueError:
                continue
        if article_date is None:
            return datetime.min

    match = re.search(r"\b(\d{1,2}):(\d{2})\s*(am|pm)\b", str(time_value or ""), re.IGNORECASE)
    if not match:
        return datetime.combine(article_date, datetime.min.time())
    hour, minute = int(match.group(1)), int(match.group(2))
    if match.group(3).lower() == "pm" and hour != 12:
        hour += 12
    elif match.group(3).lower() == "am" and hour == 12:
        hour = 0
    return datetime.combine(article_date, datetime.min.time()).replace(hour=hour, minute=minute)


def _normalize_news(items):
    if not isinstance(items, list):
        return []
    normalized, seen = [], set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        title = " ".join(str(item.get("title") or "").split())
        url = str(item.get("url") or "").strip()
        parsed_url = urlparse(url)
        if not title or parsed_url.scheme.lower() not in {"http", "https"} or not parsed_url.netloc or url in seen:
            continue
        seen.add(url)
        date_value = " ".join(str(item.get("date") or "").split())
        time_value = " ".join(str(item.get("time") or "").split())
        source = " ".join(str(item.get("source") or "").split())
        source = re.sub(r"^by\s+", "", source, flags=re.IGNORECASE)
        normalized.append((
            _news_sort_date(date_value, time_value),
            index,
            {
                "title": title[:300],
                "url": url,
                "date": date_value,
                "time": time_value,
                "source": source,
            },
        ))
    normalized.sort(key=lambda item: item[0], reverse=True)
    return [item[2] for item in normalized[:5]]


def parse_company_news(soup):
    items = []
    for link in soup.select(".tab-zone__items .markets-company-news__item"):
        items.append({
            "title": _txt(link.select_one(".markets-company-news__item--title")),
            "url": link.get("href"),
            "date": _txt(link.select_one(".markets-company-news__item--day")),
            "time": _txt(link.select_one(".markets-company-news__item--time")),
            "source": _txt(link.select_one(".markets-company-news__item--byline")),
        })
    return _normalize_news(items)


def parse_page(html, ticker):
    soup = BeautifulSoup(html, "html.parser")
    kf = parse_keyfacts(soup)
    if kf is None:
        raise ValueError("No encontré la sección de datos clave (.markets-keyfacts) en la página.")
    price_value = _num(_txt(soup.select_one(".pricing-container .price")))
    price = {"current": price_value, "change": None, "percent_change": None} if price_value is not None else None
    return {
        "ticker": ticker,
        **kf,
        "ratings": parse_ratings(soup),
        "price": price,
        "news": parse_company_news(soup),
    }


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
        "news": _normalize_news(data.get("news")),
    }


def parse_chart_data(data, ticker):
    if not isinstance(data, dict) or not isinstance(data.get("series"), list):
        raise ValueError(f"CNN devolvió una gráfica no válida para {ticker}.")

    points = []
    for item in data["series"]:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("symbol") or "").upper()
        if symbol and symbol != ticker:
            raise ValueError(f"CNN devolvió una gráfica de {symbol}, no de {ticker}.")
        price = _num(item.get("current_price"))
        timestamp = item.get("event_time")
        if price is None or not isinstance(timestamp, str):
            continue
        try:
            datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError:
            continue
        points.append({"time": timestamp, "price": price})

    if not points:
        raise ValueError(f"CNN no devolvió puntos de precio para {ticker}.")

    quote = data.get("quote")
    if isinstance(quote, dict):
        symbol = str(quote.get("symbol") or "").upper()
        if symbol and symbol != ticker:
            raise ValueError(f"CNN devolvió una cotización de {symbol}, no de {ticker}.")
        current = _num(quote.get("current_price"))
        change = _num(quote.get("price_change_from_prev_close"))
        percent_change = _num(quote.get("percent_change_from_prev_close"))
    else:
        current, change, percent_change = None, None, None
    if current is None:
        current = points[-1]["price"]
    previous_close = _num(quote.get("prev_close_price")) if isinstance(quote, dict) else None

    return {
        "ticker": ticker,
        "points": points,
        "price": {
            "current": current,
            "change": change,
            "percent_change": percent_change,
        },
        "previous_close": previous_close,
        "updated_at": quote.get("last_updated") if isinstance(quote, dict) else None,
    }


def aggregate_portfolio_chart(charts):
    if not charts:
        raise ValueError("No hay acciones favoritas para calcular la ganancia.")

    tickers, basis_by_ticker, current_by_ticker, shares_by_ticker, events = [], {}, {}, {}, []
    for chart in charts:
        ticker = chart.get("ticker")
        if not ticker or ticker in basis_by_ticker:
            raise ValueError("La lista de gráficas contiene un ticker inválido o duplicado.")
        shares = _num(chart.get("shares"))
        if shares is None or shares <= 0:
            raise ValueError(f"La cantidad de acciones de {ticker} debe ser mayor que cero.")
        price = chart.get("price") or {}
        previous_close = _num(chart.get("previous_close"))
        current = _num(price.get("current"))
        if previous_close is None or current is None:
            raise ValueError(f"CNN no devolvió el cierre anterior y el precio actual de {ticker}.")
        basis_by_ticker[ticker] = previous_close * shares
        current_by_ticker[ticker] = current * shares
        shares_by_ticker[ticker] = shares
        tickers.append(ticker)

        for point in chart.get("points", []):
            timestamp = point.get("time")
            value = _num(point.get("price"))
            if timestamp is None or value is None:
                continue
            try:
                moment = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            except (TypeError, ValueError):
                continue
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
            events.append((moment, ticker, value))

        timestamp = chart.get("updated_at")
        try:
            moment = datetime.fromisoformat(timestamp.replace("Z", "+00:00")) if timestamp else None
        except (TypeError, ValueError):
            moment = None
        if moment is None and chart.get("points"):
            last_time = chart["points"][-1].get("time")
            try:
                moment = datetime.fromisoformat(last_time.replace("Z", "+00:00"))
            except (AttributeError, TypeError, ValueError):
                moment = None
        if moment is not None:
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
            events.append((moment, ticker, current))

    if not events:
        raise ValueError("CNN no devolvió puntos para calcular la ganancia de la cartera.")

    events.sort(key=lambda event: event[0])
    basis = sum(basis_by_ticker.values())
    portfolio = {ticker: basis_by_ticker[ticker] for ticker in tickers}
    points = [{
        "time": (events[0][0] - timedelta(milliseconds=1)).isoformat(),
        "gain": 0.0,
    }]
    for moment, ticker, current_price in events:
        portfolio[ticker] = current_price * shares_by_ticker[ticker]
        points.append({
            "time": moment.isoformat(),
            "gain": sum(portfolio.values()) - basis,
        })

    current_value = sum(current_by_ticker.values())
    gain = current_value - basis
    return {
        "tickers": tickers,
        "shares_count": sum(shares_by_ticker.values()),
        "points": points,
        "cost_basis": basis,
        "current_value": current_value,
        "gain": gain,
        "percent_gain": gain / basis * 100 if basis else None,
    }
