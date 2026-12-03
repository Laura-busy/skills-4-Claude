# Changelog

## 0.1.0 – 2026-12-03 (MVP, PAPER ONLY)

### Neu
- Repository-Gate durchgeführt (`REPO_AUDIT.md`). Integriert: backtesting.py 0.6.6, exchange_calendars 4.13.4,
  Streamlit 1.68.0. LEAN nur als Datenquelle (Engine-Gate nicht bestanden).
- Reale historische Daten (LEAN-Repository, Commit `bbcf0cbc6459`) mit Herkunft und SHA256.
- Datenadapter (LEAN, CSV mit Herkunftspflicht), Datenqualität, automatischer Ausschluss anomaler Abschnitte.
- 5 versionierte Strategien, Signal-Center, Regime-Detector, Strategy-Selector ohne Look-ahead.
- Validierung: Walk-forward, Holdout, Benchmark, Saisonstudie, Stress-/Sensitivitätstest.
- Risk Gate, Paper-Execution, SQLite-Ledger (idempotent, atomare Checkpoints), T+1, Stopps mit Gap-Logik,
  Verlustlimit, Pause, Not-Aus (Session, global, Datei), Zeitlimit-Regeln.
- Session-Bericht und Export (JSON/CSV/Markdown); Dashboard mit 11 Bereichen, mobil lesbar.
- IBKR: fail-closed Paper-Umgebungsprüfung (kein Order-Adapter).
- Automatischer Repository-/Dependency-Audit (`python -m kai_quant audit`), Lockfile mit Hashes
  (Windows/macOS/Linux), Startskripte.
- 100 automatisierte Tests.

### Behoben (während Entwicklung, siehe TEST_REPORT.md §3)
- Kombiniertes Positionsrisiko konnte das Verlustbudget überschreiten. Standard ist jetzt 1 offene Position.
- Börsenkalender-Horizont für Saisonfenster des Folgejahres.
