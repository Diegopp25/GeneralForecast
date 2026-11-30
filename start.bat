@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"
if exist "..\.venv\Scripts\activate.bat" call "..\.venv\Scripts\activate.bat"
start "" /min powershell -NoProfile -Command "for($i=0;$i -lt 60;$i++){try{Invoke-WebRequest http://127.0.0.1:8000/api/stocks -UseBasicParsing -TimeoutSec 1 | Out-Null; Start-Process http://localhost:8000; break}catch{Start-Sleep 1}}"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause