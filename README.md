# Stock Board

Lee los bloques "About / Key stock statistics" y "analyst ratings" de CNN Markets y los muestra
en un panel con menú lateral. Agregar una acción = escribir su ticker en el menú (se guarda en `stocks.json`).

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
