"""Parsers puros (sin red): reciben HTML ya renderizado y devuelven dicts.
Si CNN cambia su HTML, solo hay que tocar este archivo."""
import re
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
    return {"ticker": ticker, **kf, "ratings": parse_ratings(soup)}
