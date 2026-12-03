#!/usr/bin/env bash
# KAI QUANT starten (macOS/Linux). PAPER ONLY.
# Verwendung:  ./start.sh          -> installiert (einmalig) und öffnet das Dashboard
#              ./start.sh --test   -> installiert und führt alle Tests aus
#              ./start.sh --ibkr ibkr-check            -> IBKR-Paper: nur lesen (installiert ib_async einmalig)
#              ./start.sh --ibkr ibkr-paper --symbols IWM --confirm   -> Paper-Session (siehe IBKR_PAPER.md)
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'; then
  echo "Python 3.12 oder neuer wird benötigt (gefunden: $("$PY" --version 2>&1))."; exit 1
fi
if [ ! -x .venv/bin/python ]; then
  echo "Erstinstallation (lokal im Ordner .venv, ca. 1–3 Minuten) ..."
  "$PY" -m venv .venv
  .venv/bin/python -m pip install --quiet --upgrade pip
  .venv/bin/python -m pip install --quiet --require-hashes -r requirements.lock
fi
if [ "${1:-}" = "--ibkr" ]; then
  shift
  if ! .venv/bin/python -c 'import ib_async' 2>/dev/null; then
    echo "Installiere IBKR-Paper-Extra (ib_async 2.1.0, mit Hashes) ..."
    .venv/bin/python -m pip install --quiet --require-hashes -r requirements-ibkr.lock
  fi
  exec .venv/bin/python -m kai_quant "$@"
fi
if [ "${1:-}" = "--test" ]; then
  exec .venv/bin/python -m pytest -q
fi
if [ ! -f reports/validation_SPY.json ]; then
  echo "Erste Strategievalidierung (ca. 1 Minute) ..."
  .venv/bin/python -m kai_quant validate
fi
echo "Dashboard: http://127.0.0.1:8501  (Beenden mit Ctrl+C)"
exec .venv/bin/python -m streamlit run app/dashboard.py
