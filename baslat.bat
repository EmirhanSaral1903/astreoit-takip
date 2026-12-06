@echo off
REM Asteroit Takip Paneli - tek tikla baslatici
cd /d "%~dp0"

REM Kurulum tamamlanmissa (.venv\kurulum_tamam dosyasi varsa) dogrudan baslat
if exist ".venv\kurulum_tamam" goto calistir

REM Sistemde Python bul: once "py" baslaticisi, sonra "python"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo HATA: Python bulunamadi. https://www.python.org adresinden Python 3.10+ kurun
    echo ve kurulumda "Add Python to PATH" kutusunu isaretleyin.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Sanal ortam olusturuluyor...
    %PY% -m venv .venv || goto hata
)
echo Paketler yukleniyor (ilk calistirmada birkac dakika surebilir)...
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto hata
echo ok> ".venv\kurulum_tamam"

:calistir
".venv\Scripts\python.exe" app.py
pause
exit /b 0

:hata
echo.
echo HATA: Kurulum tamamlanamadi. Internet baglantinizi kontrol edip tekrar deneyin.
pause
exit /b 1
