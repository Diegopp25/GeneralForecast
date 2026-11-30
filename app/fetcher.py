"""Renderiza la página con Chromium headless. CNN rellena estos bloques con JavaScript,
así que un simple requests.get() no trae los valores."""

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
_pw = _browser = None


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


async def render(url: str) -> str:
    page = await _browser.new_page(user_agent=UA)
    try:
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
    finally:
        await page.close()
