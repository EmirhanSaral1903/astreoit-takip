@echo off
REM Asteroit Takip Paneli - tek tikla baslatici
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Sanal ortam bulunamadi, olusturuluyor...
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -m venv .venv
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)
".venv\Scripts\python.exe" app.py
pause
