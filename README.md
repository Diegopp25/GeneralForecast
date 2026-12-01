# Stock Board

Lee los datos clave, rangos y calificaciones de analistas de CNN Markets y los muestra en un panel
con menú lateral. Busca por ticker o nombre de empresa, selecciona un resultado para agregarlo y
quítalo con la `x`; la selección se guarda en `stocks.json`.

La búsqueda usa la API pública de Yahoo Finance para encontrar tickers. Los datos del panel se
consultan en la API de CNN desde Chromium; si esa API no está disponible, se usa Playwright para
leer la página de CNN como alternativa.

## Instalación (una vez)
```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
```

## Ejecutar
```bash
# Solo desde tu computador:
uvicorn app.main:app --host 127.0.0.1 --port 8000
# Computador + celular (misma red WiFi):
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Abre http://localhost:8000. Desde el celular: `http://IP-DE-TU-PC:8000`
(IP en Windows: `ipconfig`; en Mac/Linux: `ip a` / `ifconfig`). Si no abre, permite Python en el firewall.

> Con `--host 0.0.0.0` cualquiera conectado a tu misma WiFi puede abrir el panel (no hay login).
> Úsalo solo en redes de confianza.

## Si CNN cambia su HTML
Solo se toca `app/parser.py`. Prueba con `python -m pytest tests` (usa los HTML de ejemplo en `tests/samples/`).
