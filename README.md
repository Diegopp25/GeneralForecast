# General Forecast

## Descripción

**GeneralForecast** es una aplicación web que reúne en un solo panel la información clave de acciones de las bolsas de valores: precio actual, gráfica por período, rango de 52 semanas, calificaciones de analistas y noticias recientes de cada acción. De forma opcional, muestra el Smart Score de TipRanks. Su propósito es facilitar el seguimiento de una selección personal de acciones: marcar favoritas, comparar su evolución y calcular la ganancia o pérdida combinada según cuántas acciones de cada una de ellas se tenga, sin tener que saltar entre varias páginas financieras. Obtiene los datos de Yahoo Finance, CNN Markets y TipRanks, y funciona desde el computador o el celular.

## Arquitectura

Stock Board es una aplicación monolítica modular: la interfaz, la API y la lógica se ejecutan
juntas en un único servidor FastAPI.

```text
Navegador (PC o celular)
  ├─ Interfaz estática: HTML, CSS y JavaScript
  └─ API REST (/api)
       └─ FastAPI (app/main.py)
            ├─ Búsqueda de acciones: API pública de Yahoo Finance
            ├─ Datos de mercado y noticias recientes: CNN desde Chromium
            │    └─ Alternativa: Playwright renderiza la página de CNN
            ├─ Serie de precios y gráficas: endpoint de charting de CNN
            ├─ Smart Score y objetivos: API oficial de TipRanks (bajo demanda)
            ├─ Interpretación de datos: app/parser.py
            ├─ Lista de acciones: stocks.json
            ├─ Caché CNN: 10 minutos
            └─ Caché TipRanks: 7 días
```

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


## Configurar TipRanks

Las tarjetas Smart Score y pronóstico requieren una clave de API de TipRanks. Crea una clave en
[mcp.tipranks.com/dev/signup](https://mcp.tipranks.com/dev/signup) y configúrala como variable de
entorno; no la escribas en `stocks.json` ni en el código.

En PowerShell, antes de iniciar la app:
```powershell
$env:TIPRANKS_API_KEY = "tr_live_tu_clave"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Sin la clave, el resto del panel seguirá disponible y las tarjetas indicarán cómo configurarla.
TipRanks aplica límites de uso a su API. Abrir o actualizar el panel no consume llamadas de
TipRanks; cada ticker se consulta solo bajo demanda y los resultados exitosos se reutilizan durante
siete días. Obtener también Alto y Bajo puede requerir una segunda llamada por ticker.


La interfaz está en `static/index.html`; las consultas web se gestionan en `app/fetcher.py`.
La lista persiste en `stocks.json`, pero la caché se pierde al reiniciar el servidor. No usa una
base de datos ni tiene autenticación. Si se expone a la red local con `--host 0.0.0.0`, úsalo
solo en una red de confianza.

## Si CNN cambia su HTML
Solo se toca `app/parser.py`. Prueba con `python -m pytest tests` (usa los HTML de ejemplo en `tests/samples/`).
