# Changelog

## 0.2.1 – 2026-12-03

### Neu
- `ARCHITECTURE.md`: Ist-Architektur (Komponenten, Datenfluss, Zustände, Speicher, Fehlerbehandlung) und Entwurf
  der IBKR-Paper-Anbindung (Broker-Port, Order-Zustände, Reconnect und Abgleich), nicht umgesetzt.
- `TEST_STRATEGY.md`: Testpyramide, Coverage-Ziele je Modul, Lücken, nächste Schritte.
- `tests/test_coverage_gaps.py` (29 Tests): alle Sicherheitsprüfungen in `config.py`, `ibkr_guard.py` und
  `market_calendar.py` jetzt zu 100 % abgedeckt; Risk Gate 98 %. Gesamt-Branch-Coverage 82 % → 85 %.
- 142 automatisierte Tests (+29). Kein Produktionscode geändert, alle neuen Tests liefen ohne Fehlerbehebung grün.

## 0.2.0 – 2026-12-03

### Neu
- GitHub-Topic „stock-market“ durch das Repository-Gate geprüft (12 Kandidaten, siehe `REPO_AUDIT.md`).
  1 als Datenquelle übernommen, 8 abgelehnt, 3 in Quarantäne.
- ETF-Stammdaten offline aus FinanceDatabase (Commit `ddb8432236b4`, MIT), SHA256-geprüft
  (`kai_quant/data/etf_meta.py`, `data/financedatabase/`): Suche nach Symbol, Name oder ISIN; Filter nach Währung
  und Börse (z. B. CHF-ETFs an der SIX). Im Dashboard unter „Research & News“. Nur Stammdaten, keine Kurse.
  Fremde Beschreibungstexte werden bereinigt und auf Manipulationsmuster geprüft.
- Automatischer Audit überwacht jetzt 22 Repositories.
- 113 automatisierte Tests (+13).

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
