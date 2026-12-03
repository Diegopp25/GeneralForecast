"""Obtiene datos de CNN y TipRanks; CNN rellena sus bloques con JavaScript,
así que un simple requests.get() no trae los valores."""

import asyncio
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from . import parser

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
STOCK_URL = "https://edition.cnn.com/markets/stocks/{ticker}"
API_BASE = "https://production.dataviz.cnn.io"
CHART_API_BASE = f"{API_BASE}/charting/instruments"
TIPRANKS_MCP_URL = "https://mcp.tipranks.com/mcp/"
_pw = _browser = None


class CNNApiError(Exception):
    pass


class CNNRenderError(Exception):
    pass


class CNNChartApiError(Exception):
    pass


class TipRanksApiError(Exception):
    pass


async def start():
    global _pw, _browser
    from playwright.async_api import async_playwright  # import perezoso: los tests no lo necesitan
    _pw = await async_playwright().start()
    _browser = await _pw.chromium.launch(headless=True)


async def stop():
    if _browser:
        await _browser.close()
    if _pw:
        await _pw.stop()


async def fetch_api_data(ticker: str) -> dict:
    from playwright.async_api import Error as PlaywrightError

    page = None
    try:
        page = await _browser.new_page(user_agent=UA)
        await page.goto(STOCK_URL.format(ticker=ticker),
                        wait_until="domcontentloaded", timeout=30_000)
        data = await page.evaluate(
            """async ({profileUrl, ratingsUrl}) => {
                const responses = await Promise.all([fetch(profileUrl), fetch(ratingsUrl)]);
                for (const response of responses) {
                    if (!response.ok) throw new Error(`CNN API respondió ${response.status}`);
                }
                const [profiles, ratings] = await Promise.all(responses.map(r => r.json()));
                return {
                    profile: Array.isArray(profiles) ? profiles[0] : profiles,
                    ratings: Array.isArray(ratings) ? ratings[0] : ratings,
                    news: Array.from(document.querySelectorAll(
                        ".tab-zone__items .markets-company-news__item"
                    ), item => ({
                        title: item.querySelector(".markets-company-news__item--title")?.textContent?.trim(),
                        url: item.href,
                        date: item.querySelector(".markets-company-news__item--day")?.textContent?.trim(),
                        time: item.querySelector(".markets-company-news__item--time")?.textContent?.trim(),
                        source: item.querySelector(".markets-company-news__item--byline")?.textContent?.trim()
                    }))
                };
            }""",
            {
                "profileUrl": f"{API_BASE}/quote/profile/{ticker}",
                "ratingsUrl": f"{API_BASE}/quote/analystratings/{ticker}",
            },
        )
        if not data or not data.get("profile"):
            raise CNNApiError(f"CNN no tiene datos API para {ticker}.")
        return data
    except CNNApiError:
        raise
    except PlaywrightError as e:
        raise CNNApiError(f"No pude consultar la API de CNN para {ticker}: {e}") from e
    finally:
        if page:
            await page.close()


async def fetch_chart_data(ticker: str, period: str):
    from playwright.async_api import Error as PlaywrightError

    page = None
    try:
        page = await _browser.new_page(user_agent=UA)
        await page.goto(STOCK_URL.format(ticker=ticker),
                        wait_until="domcontentloaded", timeout=30_000)
        data = await page.evaluate(
            """async ({seriesUrl, quoteUrl}) => {
                const responses = await Promise.all([fetch(seriesUrl), fetch(quoteUrl)]);
                for (const response of responses) {
                    if (!response.ok) throw new Error(`CNN respondió ${response.status}`);
                }
                const [series, quote] = await Promise.all(responses.map(response => response.json()));
                return {series, quote};
            }""",
            {
                "seriesUrl": f"{CHART_API_BASE}/{ticker}/{period}/false",
                "quoteUrl": f"{CHART_API_BASE}/latest/report_range/{ticker}/1D",
            },
        )
        if not isinstance(data, dict) or not isinstance(data.get("series"), list):
            raise CNNChartApiError(f"CNN no devolvió una gráfica válida para {ticker}.")
        return data
    except CNNChartApiError:
        raise
    except PlaywrightError as error:
        raise CNNChartApiError(f"No pude consultar la gráfica de CNN para {ticker}: {error}") from error
    finally:
        if page:
            await page.close()


async def render(url: str) -> str:
    from playwright.async_api import Error as PlaywrightError

    page = None
    try:
        page = await _browser.new_page(user_agent=UA)
        await page.route("**/*", lambda r: r.abort()
                         if r.request.resource_type in {"image", "media", "font"} else r.continue_())
        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        await page.wait_for_selector(".markets-keyfacts__value", timeout=20_000)
        donut = await page.query_selector(".markets-donut-chart")
        if donut:  # puede cargar de forma perezosa al entrar en pantalla
            await donut.scroll_into_view_if_needed()
            try:
                await page.wait_for_function(
                    "() => { const v = document.querySelector('.markets-donut-chart__legend--key-value');"
                    " return v && /%/.test(v.textContent); }", timeout=8_000)
            except Exception:
                pass  # sin datos de analistas: se mostrará "sin datos"
        return await page.content()
    except PlaywrightError as e:
        raise CNNRenderError(f"No pude renderizar {url}: {e}") from e
    finally:
        if page:
            await page.close()


def _mcp_response(response, request_id):
    body = response.read().decode("utf-8")
    if not body:
        return None

    content_type = response.headers.get("Content-Type", "")
    if "text/event-stream" in content_type:
        messages = []
        for line in body.splitlines():
            if line.startswith("data:"):
                try:
                    decoded = json.loads(line[5:].strip())
                    if isinstance(decoded, dict):
                        messages.append(decoded)
                except json.JSONDecodeError:
                    continue
        message = next((item for item in messages if item.get("id") == request_id), None)
        if message is None and messages:
            message = messages[-1]
    else:
        message = json.loads(body)

    if message is None:
        return None
    if not isinstance(message, dict):
        raise TipRanksApiError("TipRanks devolvió una respuesta MCP no válida.")
    if "error" in message:
        error = message["error"]
        detail = error.get("message", "respuesta MCP no válida") if isinstance(error, dict) else str(error)
        raise TipRanksApiError(f"TipRanks MCP: {detail}")
    return message.get("result")


def _call_tipranks_tool(tool_name, arguments):
    api_key = os.environ.get("TIPRANKS_API_KEY", "").strip()
    if not api_key:
        raise TipRanksApiError(
            "Falta configurar TIPRANKS_API_KEY para consultar Smart Score y pronóstico."
        )

    session_id = None
    protocol_version = "2025-03-26"

    def send(payload, request_id):
        headers = {
            "Accept": "application/json, text/event-stream",
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        if payload["method"] != "initialize":
            headers["MCP-Protocol-Version"] = protocol_version
            if session_id:
                headers["Mcp-Session-Id"] = session_id
        request = Request(
            TIPRANKS_MCP_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
        )
        try:
            with urlopen(request, timeout=20) as response:
                return _mcp_response(response, request_id), response.headers.get("Mcp-Session-Id")
        except HTTPError as error:
            detail = error.read().decode("utf-8", "replace").strip()
            message = detail[:300] or error.reason
            raise TipRanksApiError(
                f"TipRanks respondió HTTP {error.code}: {message}"
            ) from error
        except (URLError, TimeoutError, json.JSONDecodeError) as error:
            raise TipRanksApiError(f"No pude consultar TipRanks: {error}") from error

    initialize = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "Stock Board", "version": "1.0"},
        },
    }
    initialize_result, session_id = send(initialize, 1)
    protocol_version = (
        initialize_result.get("protocolVersion", "2025-03-26")
        if isinstance(initialize_result, dict) else "2025-03-26"
    )

    send({"jsonrpc": "2.0", "method": "notifications/initialized"}, None)
    result, _ = send({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments},
    }, 2)

    if not isinstance(result, dict):
        raise TipRanksApiError("TipRanks devolvió una respuesta vacía o no válida.")
    if result.get("isError"):
        messages = [
            item.get("text", "") for item in result.get("content", [])
            if item.get("type") == "text"
        ]
        raise TipRanksApiError("TipRanks: " + (" ".join(messages) or "falló la consulta."))
    if isinstance(result.get("structuredContent"), (dict, list)):
        return result["structuredContent"]
    for item in result.get("content", []):
        if item.get("type") == "text":
            try:
                return json.loads(item["text"])
            except json.JSONDecodeError as error:
                raise TipRanksApiError(
                    "TipRanks devolvió datos que no están en formato JSON."
                ) from error
    raise TipRanksApiError("TipRanks no incluyó datos en la respuesta.")


async def fetch_tipranks_data(ticker: str):
    asset_data = await asyncio.to_thread(
        _call_tipranks_tool, "get_assets_data", {"tickers": ticker}
    )
    if not parser.needs_forecast_extremes(asset_data, ticker):
        return asset_data

    result = {"_assets_data": asset_data}
    try:
        result["_analyst_ratings"] = await asyncio.to_thread(
            _call_tipranks_tool, "get_recent_analyst_ratings", {"ticker": ticker}
        )
    except TipRanksApiError as error:
        result["_analyst_ratings_error"] = str(error)
    return result
