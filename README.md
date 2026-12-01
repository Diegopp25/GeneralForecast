# Stock Board

Lee los datos clave, rangos y calificaciones de analistas de CNN Markets y los muestra en un panel
con menú lateral que se puede ocultar y volver a mostrar. Busca por ticker o nombre de empresa,
selecciona un resultado para agregarlo y quítalo con la `x`; la selección se guarda en `stocks.json`.
Marca una acción con `☆` en la lista o en su detalle para incluirla en **Favoritos**; esa sección
muestra solo las acciones marcadas y reúne su gráfica de precio, precio actual, rango de 52 semanas
y calificación de analistas. La gráfica usa los períodos 1D, 5D, 1M, 6M, YTD, 1Y y 5Y, y se
actualiza cada minuto mientras la vista está abierta. Las acciones guardadas antes de usar favoritos
empiezan desmarcadas.
La sección **Ganancia de favoritos** permite indicar cuántas acciones (incluidas fracciones) tienes
de cada favorita y grafica la ganancia o pérdida combinada desde el cierre anterior; se actualiza
cada minuto. Las posiciones existentes sin cantidad configurada empiezan en cero.

La búsqueda usa la API pública de Yahoo Finance para encontrar tickers. Los datos del panel se
consultan en la API de CNN desde Chromium; si esa API no está disponible, se usa Playwright para
leer la página de CNN como alternativa. El Smart Score y el pronóstico de precio a 12 meses son
opcionales: se consultan en la API oficial de TipRanks solo cuando se pulsa «Consultar TipRanks».
La serie de la gráfica se consulta en el endpoint de charting usado por la página de CNN; es un
endpoint no documentado y podría cambiar sin aviso.
Los resultados exitosos se almacenan en caché durante siete días para reducir el uso de cuota. Si
el resumen no incluye los extremos, se consultan los objetivos de analistas para obtener los valores
Alto y Bajo.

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

## Arquitectura

Stock Board es una aplicación monolítica modular: la interfaz, la API y la lógica se ejecutan
juntas en un único servidor FastAPI.

```text
Navegador (PC o celular)
  ├─ Interfaz estática: HTML, CSS y JavaScript
  └─ API REST (/api)
       └─ FastAPI (app/main.py)
            ├─ Búsqueda de acciones: API pública de Yahoo Finance
            ├─ Datos de mercado: API de CNN desde Chromium
            │    └─ Alternativa: Playwright renderiza la página de CNN
            ├─ Serie de precios y gráficas: endpoint de charting de CNN
            ├─ Smart Score y objetivos: API oficial de TipRanks (bajo demanda)
            ├─ Interpretación de datos: app/parser.py
            ├─ Lista de acciones: stocks.json
            ├─ Caché CNN: 10 minutos
            └─ Caché TipRanks: 7 días
```

La interfaz está en `static/index.html`; las consultas web se gestionan en `app/fetcher.py`.
La lista persiste en `stocks.json`, pero la caché se pierde al reiniciar el servidor. No usa una
base de datos ni tiene autenticación. Si se expone a la red local con `--host 0.0.0.0`, úsalo
solo en una red de confianza.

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
