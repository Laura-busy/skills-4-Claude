@echo off
REM KAI QUANT starten (Windows). PAPER ONLY.  Doppelklick genügt.  "start.bat --test" führt die Tests aus.
REM IBKR-Paper:  start.bat --ibkr ibkr-check   bzw.  start.bat --ibkr ibkr-paper --symbols IWM --confirm
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)" || (echo Python 3.12 oder neuer wird benoetigt: https://www.python.org/downloads/ & pause & exit /b 1)
if not exist .venv\Scripts\python.exe (
  echo Erstinstallation lokal im Ordner .venv ...
  %PY% -m venv .venv || (pause & exit /b 1)
  .venv\Scripts\python -m pip install --quiet --upgrade pip
  .venv\Scripts\python -m pip install --quiet --require-hashes -r requirements.lock || (pause & exit /b 1)
)
if "%1"=="--ibkr" goto ibkr
if "%1"=="--test" (.venv\Scripts\python -m pytest -q & pause & exit /b)
if not exist reports\validation_SPY.json .venv\Scripts\python -m kai_quant validate
echo Dashboard: http://127.0.0.1:8501  (Fenster schliessen zum Beenden)
.venv\Scripts\python -m streamlit run app\dashboard.py
pause
exit /b

:ibkr
.venv\Scripts\python -c "import ib_async" 2>nul || .venv\Scripts\python -m pip install --quiet --require-hashes -r requirements-ibkr.lock || (pause & exit /b 1)
shift
.venv\Scripts\python -m kai_quant %1 %2 %3 %4 %5 %6 %7 %8 %9
pause
