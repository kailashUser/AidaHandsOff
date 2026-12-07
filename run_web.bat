@echo off
title AIDA HandsOff
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo [AIDA] Python environment not found: .venv\Scripts\python.exe
  echo        Create it first:  py -3.12 -m venv .venv  then  .venv\Scripts\pip install -r requirements.txt
  pause
  exit /b 1
)

netstat -ano | findstr /r /c:"127.0.0.1:8020 .*LISTENING" >nul
if not errorlevel 1 (
  echo [AIDA] Port 8020 is already in use - AIDA may already be running.
  echo        Opening http://127.0.0.1:8020 . Close the other window first if you want a fresh start.
  start "" http://127.0.0.1:8020
  pause
  exit /b 0
)

echo [AIDA] Starting on http://127.0.0.1:8020  (close this window to stop)
start "" /b cmd /c "timeout /t 3 >nul & start "" http://127.0.0.1:8020"
".venv\Scripts\python.exe" -m uvicorn web_api:app --host 127.0.0.1 --port 8020

echo.
echo [AIDA] The server stopped. If there is an error above, send it to Claude.
pause
