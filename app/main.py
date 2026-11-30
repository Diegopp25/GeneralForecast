import asyncio, json, re, time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from . import fetcher, parser

BASE = Path(__file__).resolve().parent.parent
STOCKS_FILE = BASE / "stocks.json"
URL = "https://edition.cnn.com/markets/stocks/{t}"
TTL = 600  # segundos que se reutiliza un resultado antes de volver a consultar CNN
TICKER_RE = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")  # el ticker arma la URL: solo caracteres seguros
cache: dict[str, tuple[float, dict]] = {}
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


def load() -> list[str]:
    return json.loads(STOCKS_FILE.read_text()) if STOCKS_FILE.exists() else []


def save(items: list[str]):
    STOCKS_FILE.write_text(json.dumps(items))


class NewStock(BaseModel):
    ticker: str


@app.get("/api/stocks")
def list_stocks():
    return load()


@app.post("/api/stocks")
def add_stock(body: NewStock):
    t, items = norm(body.ticker), load()
    if t not in items:
        save(items + [t])
    return load()


@app.delete("/api/stocks/{ticker}")
def delete_stock(ticker: str):
    t = norm(ticker)
    save([x for x in load() if x != t])
    cache.pop(t, None)
    return load()


@app.get("/api/stocks/{ticker}")
async def get_stock(ticker: str, refresh: bool = False):
    t = norm(ticker)
    hit = cache.get(t)
    if hit and not refresh and time.time() - hit[0] < TTL:
        return hit[1]
    try:
        async with sem:
            html = await fetcher.render(URL.format(t=t))
        data = parser.parse_page(html, t)
    except Exception as e:
        raise HTTPException(502, f"No pude leer {t} en CNN: {e}")
    data.update(url=URL.format(t=t), fetched_at=datetime.now(timezone.utc).isoformat())
    cache[t] = (time.time(), data)
    return data


app.mount("/", StaticFiles(directory=BASE / "static", html=True), name="static")
