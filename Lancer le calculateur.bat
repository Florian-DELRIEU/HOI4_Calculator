@echo off
rem Lance le calculateur HOI4 depuis les sources (toujours la version a jour).
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"

"%PY%" -c "import PySide6" >nul 2>&1
if not errorlevel 1 goto lancer

echo Premiere utilisation : installation du calculateur, patientez...
if not exist "%PY%" py -3 -m venv .venv
if not exist "%PY%" python -m venv .venv
if not exist "%PY%" goto echec
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 goto echec

:lancer
start "" ".venv\Scripts\pythonw.exe" main.py
exit /b 0

:echec
echo.
echo Installation impossible. Verifiez que Python 3.12 ou plus recent est installe
echo et que la connexion Internet fonctionne.
pause
exit /b 1
