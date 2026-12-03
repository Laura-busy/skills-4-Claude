# Changelog

## 0.3.0 – 2026-12-03 (IBKR-Paper, nach Nutzerfreigabe)

### Neu
- Broker-Schnittstelle `kai_quant/broker/`: `SimBroker` (aus der Session-Engine herausgelöst, Ergebnisse unverändert)
  und `IBKRPaperBroker` (nur Paper-Konto, fail-closed). `BrokerSession` führt Paper-Sessions zyklisch gegen den
  Broker: Heartbeat, Abgleich von Orders und Bestand, Schutzstopp beim Broker, Not-Aus, Zeit- und Verlustlimit.
- Befehle `ibkr-check` (nur lesen) und `ibkr-paper`, Start mit `./start.sh --ibkr …` bzw. `start.bat --ibkr …`.
  Einstellungen in der lokalen `.env` (nur `KAI_IBKR_*`, keine Passwörter). Anleitung `IBKR_PAPER.md`.
- `requirements-ibkr.lock` (ib_async 2.1.0, aeventkit 2.1.0, nest-asyncio 1.6.0; Hashes; pip-audit 0 Funde).
  ib_async 2.2.0 und 3.0.0 (vom 02.12.2026) bleiben in Quarantäne.
- 54 neue Tests (Adapter gegen nachgebauten IB-Client, Broker-Session, CLI, Strukturtest „jede Order prüft zuerst Paper“).
  Insgesamt 196.

### Behoben (während Entwicklung)
- Teilausgeführte Order, deren Rest storniert wurde (z. B. DAY-Rest am Tagesende), galt als dauerhaft offen. Die Session
  hätte danach keine Orders mehr gesendet und keinen Schutzstopp gesetzt. Jetzt gilt sie als abgeschlossen, und die
  ausgeführte Menge wird gebucht und geschützt (`test_partial_fill_books_only_filled_qty_and_protects_it`).

### Geändert
- `test_no_live_order_paths_in_code`: Orderversand ist **nur** im Paper-Adapter erlaubt, an genau einer Stelle. Ein neuer
  AST-Test belegt, dass jeder Weg dorthin zuerst die Paper-Prüfung aufruft. Begründung: ausdrückliche Freigabe
  „Papierkonto steht bereit“. Grundlage: spec/IBKR.md, optionaler Paper-Adapter mit Freigabe.
- Dashboard: Kostenübersicht und Journal zeigen den Broker (SIM oder IBKR-PAPER) und den Haltegrund.

### Nicht verifiziert
- Lauf gegen ein echtes TWS bzw. IB Gateway (aus der Build-Umgebung nicht erreichbar). Erster echter Test: `ibkr-check`.
- Upstream-Tests von ib_async: nicht ausgeführt, weil die Build-Umgebung das Ausführen heruntergeladenen Codes blockiert.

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
