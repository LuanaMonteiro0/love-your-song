@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m loveyoursong
    exit /b 0
)

if exist "dist\Love Your Song.exe" (
    start "" "dist\Love Your Song.exe"
    exit /b 0
)

where py >nul 2>nul
if %errorlevel%==0 (
    start "" py -3 -m loveyoursong
    exit /b 0
)

where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw -m loveyoursong
    exit /b 0
)

echo Python 3 nao encontrado. Para preparar o projeto, execute nesta pasta:
echo   py -3 -m venv .venv
echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
pause
exit /b 1
