import asyncio, json, math, re, time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import fetcher, parser

BASE = Path(__file__).resolve().parent.parent
STOCKS_FILE = BASE / "stocks.json"
URL = "https://edition.cnn.com/markets/stocks/{t}"
SEARCH_URL = "https://query1.finance.yahoo.com/v1/finance/search"
TTL = 600  # segundos que se reutiliza un resultado antes de volver a consultar CNN
CHART_TTL = 30
CHART_PERIODS = {"1D", "5D", "1M", "6M", "YTD", "1Y", "5Y"}
TIPRANKS_TTL = 7 * 24 * 60 * 60  # evita consumir rápidamente la cuota mensual de TipRanks
TICKER_RE = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")  # el ticker arma la URL: solo caracteres seguros
cache: dict[str, tuple[float, dict]] = {}
chart_cache: dict[tuple[str, str], tuple[float, dict]] = {}
tipranks_cache: dict[str, tuple[float, dict]] = {}
sem = asyncio.Semaphore(2)


@asynccontextmanager
async def lifespan(_):
    await fetcher.start()
    yield
    await fetcher.stop()


app = FastAPI(lifespan=lifespan)


def norm(t: str) -> str:
    t = t.strip().upper()
    if not TICKER_RE.match(t):
        raise HTTPException(422, "Ticker inválido")
    return t


def load() -> list[dict]:
    if not STOCKS_FILE.exists():
        return []
    stored = json.loads(STOCKS_FILE.read_text())
    items = []
    for item in stored:
        if isinstance(item, str):
            items.append({"ticker": norm(item), "name": "", "favorite": False, "shares": 0.0})
        elif isinstance(item, dict):
            raw_shares = item.get("shares", 0)
            if isinstance(raw_shares, bool) or not isinstance(raw_shares, (int, float)):
                raise ValueError(f"Cantidad de acciones no válida en stocks.json para {item.get('ticker')}.")
            try:
                shares = float(raw_shares)
            except OverflowError as error:
                raise ValueError(
                    f"Cantidad de acciones no válida en stocks.json para {item.get('ticker')}."
                ) from error
            if not math.isfinite(shares) or shares < 0:
                raise ValueError(f"Cantidad de acciones no válida en stocks.json para {item.get('ticker')}.")
            items.append({
                "ticker": norm(item["ticker"]),
                "name": str(item.get("name", "")),
                "favorite": bool(item.get("favorite", False)),
                "shares": shares,
            })
        else:
            raise ValueError("Formato no válido en stocks.json")
    return items


def save(items: list[dict]):
    STOCKS_FILE.write_text(json.dumps(items, ensure_ascii=False))


class NewStock(BaseModel):
    ticker: str
    name: str = ""


class FavoriteUpdate(BaseModel):
    favorite: bool


class SharesUpdate(BaseModel):
    shares: float = Field(ge=0, allow_inf_nan=False)


@app.get("/api/stocks")
def list_stocks():
    return load()


def search_yahoo(query: str) -> list[dict]:
    params = urlencode({"q": query, "quotesCount": 8, "newsCount": 0})
    request = Request(f"{SEARCH_URL}?{params}", headers={"User-Agent": fetcher.UA})
    try:
        with urlopen(request, timeout=8) as response:
            payload = json.loads(response.read())
    except (URLError, TimeoutError, json.JSONDecodeError) as e:
        raise HTTPException(502, f"No pude buscar acciones: {e}") from e

    results, seen = [], set()
    for quote in payload.get("quotes", []):
        ticker = quote.get("symbol", "").upper()
        name = quote.get("longname") or quote.get("shortname") or ""
        if (quote.get("quoteType") == "EQUITY" and TICKER_RE.fullmatch(ticker)
                and ticker not in seen and name):
            results.append({
                "ticker": ticker,
                "name": name[:160],
                "exchange": quote.get("exchDisp", ""),
            })
            seen.add(ticker)
    return results


@app.get("/api/search")
async def search_stocks(q: str):
    query = q.strip()
    if not query:
        return []
    if len(query) > 80:
        raise HTTPException(422, "La búsqueda no puede superar 80 caracteres")
    return await asyncio.to_thread(search_yahoo, query)


@app.post("/api/stocks")
def add_stock(body: NewStock):
    t, items = norm(body.ticker), load()
    name = body.name.strip()[:160]
    existing = next((item for item in items if item["ticker"] == t), None)
    if existing is None:
        items.append({"ticker": t, "name": name, "favorite": False, "shares": 0.0})
        save(items)
    elif name and not existing["name"]:
        existing["name"] = name
        save(items)
    return load()


@app.patch("/api/stocks/{ticker}/favorite")
def update_favorite(ticker: str, body: FavoriteUpdate):
    t = norm(ticker)
    items = load()
    stock = next((item for item in items if item["ticker"] == t), None)
    if stock is None:
        raise HTTPException(404, "Acción no encontrada")
    stock["favorite"] = body.favorite
    save(items)
    return {"ticker": t, "favorite": stock["favorite"]}


@app.patch("/api/stocks/{ticker}/shares")
def update_shares(ticker: str, body: SharesUpdate):
    t = norm(ticker)
    items = load()
    stock = next((item for item in items if item["ticker"] == t), None)
    if stock is None:
        raise HTTPException(404, "Acción no encontrada")
    stock["shares"] = body.shares
    save(items)
    return {"ticker": t, "shares": stock["shares"]}


@app.delete("/api/stocks/{ticker}")
def delete_stock(ticker: str):
    t = norm(ticker)
    save([item for item in load() if item["ticker"] != t])
    cache.pop(t, None)
    for key in [key for key in chart_cache if key[0] == t]:
        chart_cache.pop(key, None)
    tipranks_cache.pop(t, None)
    return load()


async def cached_chart_data(ticker: str, selected_period: str, refresh: bool = False):
    key = (ticker, selected_period)
    hit = chart_cache.get(key)
    if hit and not refresh and time.time() - hit[0] < CHART_TTL:
        return hit[1]
    async with sem:
        hit = chart_cache.get(key)
        if hit and not refresh and time.time() - hit[0] < CHART_TTL:
            return hit[1]
        try:
            payload = await fetcher.fetch_chart_data(ticker, selected_period)
            data = parser.parse_chart_data(payload, ticker)
        except (fetcher.CNNChartApiError, ValueError, TypeError) as error:
            raise HTTPException(502, str(error)) from error
        data["range"] = selected_period
        chart_cache[key] = (time.time(), data)
        return data


@app.get("/api/stocks/{ticker}/chart")
async def get_stock_chart(ticker: str, period: str = "1D", refresh: bool = False):
    t, selected_period = norm(ticker), period.upper()
    if selected_period not in CHART_PERIODS:
        raise HTTPException(422, "Período de gráfica inválido")
    return await cached_chart_data(t, selected_period, refresh)


@app.get("/api/portfolio/chart")
async def get_portfolio_chart(refresh: bool = False):
    favorites = [
        stock for stock in load()
        if stock["favorite"] and stock["shares"] > 0
    ]
    if not favorites:
        return {
            "tickers": [],
            "points": [],
            "cost_basis": 0,
            "current_value": 0,
            "gain": 0,
            "percent_gain": None,
            "shares_count": 0,
        }

    async def load_favorite_chart(stock):
        ticker = stock["ticker"]
        try:
            chart = await cached_chart_data(ticker, "1D", refresh)
            return {**chart, "shares": stock["shares"]}
        except HTTPException as error:
            raise HTTPException(502, f"No pude cargar {ticker}: {error.detail}") from error

    charts = await asyncio.gather(*(load_favorite_chart(stock) for stock in favorites))
    try:
        return parser.aggregate_portfolio_chart(charts)
    except ValueError as error:
        raise HTTPException(502, f"No pude calcular la ganancia de favoritos: {error}") from error


@app.get("/api/stocks/{ticker}")
async def get_stock(ticker: str, refresh: bool = False):
    t = norm(ticker)
    hit = cache.get(t)
    if hit and not refresh and time.time() - hit[0] < TTL:
        return hit[1]
    async with sem:
        try:
            data = parser.parse_api_data(await fetcher.fetch_api_data(t), t)
        except (fetcher.CNNApiError, ValueError, TypeError) as api_error:
            try:
                html = await fetcher.render(URL.format(t=t))
                data = parser.parse_page(html, t)
            except (fetcher.CNNRenderError, ValueError, TypeError) as fallback_error:
                raise HTTPException(
                    502,
                    f"No pude leer {t} en CNN. API: {api_error}; "
                    f"alternativa Playwright: {fallback_error}",
                ) from fallback_error
    data.update(url=URL.format(t=t), fetched_at=datetime.now(timezone.utc).isoformat())
    cache[t] = (time.time(), data)
    return data


@app.get("/api/stocks/{ticker}/tipranks")
async def get_stock_tipranks(ticker: str):
    t = norm(ticker)
    hit = tipranks_cache.get(t)
    if hit and time.time() - hit[0] < TIPRANKS_TTL:
        return {"ticker": t, "tipranks": hit[1]}

    async with sem:
        hit = tipranks_cache.get(t)
        if hit and time.time() - hit[0] < TIPRANKS_TTL:
            return {"ticker": t, "tipranks": hit[1]}
        try:
            data = parser.parse_tipranks_data(await fetcher.fetch_tipranks_data(t), t)
        except (fetcher.TipRanksApiError, ValueError, TypeError) as error:
            raise HTTPException(502, str(error)) from error
        tipranks_cache[t] = (time.time(), data)
        return {"ticker": t, "tipranks": data}


app.mount("/", StaticFiles(directory=BASE / "static", html=True), name="static")
