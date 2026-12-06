@echo off
cd /d %~dp0
.venv\Scripts\python -m uvicorn web_api:app --host 127.0.0.1 --port 8020
