# Abnahmestatus (gegen spec/ACCEPTANCE.md)

Legende: ✅ erfüllt und durch Test/Lauf belegt · ⚠️ teilweise (Grund angegeben) · ❌ offen

| Kriterium | Status | Beleg |
|---|---|---|
| Repositories: Nutzungsnachweise, exakter SHA, CI, lokale Tests, Lizenz, Security, gepinnte Versionen; sonst nicht integrieren | ⚠️ | SHA, Lizenz, lokale Upstream-Tests (80 OK / 145 passed), Topic „stock-market“ (12 Kandidaten) geprüft, pip-audit 0 Funde, Lockfile mit Hashes: ✅. CI-Status je SHA und Dependents: **UNVERIFIED** (GitHub-API blockiert). LEAN deshalb **nicht** integriert. → `REPO_AUDIT.md` |
| Offline-Demo startet ohne Secrets oder kostenpflichtige Dienste | ✅ | `./start.sh` aus sauberer Kopie, Health HTTP 200; keine Schlüssel nötig |
| Session CHF 300 / 48h vollständig simulierbar (dokumentierte historische Daten) | ✅ | `python -m kai_quant demo`; Test `test_chf300_48h_session_on_real_minute_data`; Daten: `data/lean_sample/PROVENANCE.md` |
| Bullish/Bearish-Research mit Quellen und Datenqualität; keine erfundenen Fakten | ⚠️ | Technischer Scan mit Quelle und Datum je Aussage ✅ (`test_scanner_statements_have_source_and_date`). Fundamental-, Makro- und News-Daten: keine lizenzierte Quelle → „nicht verfügbar“ statt erfunden |
| Out-of-sample, Walk-forward, Gebühren, FX und Benchmark dokumentiert | ✅ / ⚠️ FX | `TEST_REPORT.md` §4.2; FX nur konstante Annahme + Stress (keine USDCHF-Historie offline) |
| Cash-Settlement, Mindestorder, fehlende/veraltete Daten, Marktschluss und Zeitlimit getestet | ✅ | `test_gate_uses_only_settled_cash_t_plus_1`, `test_min_order_and_whole_shares`, `test_stale_data_*`, `test_invalid_bar_skipped`, `test_market_closed_at_deadline_*`, `test_data_end_before_deadline` |
| Risk Gate blockiert unzulässige Orders; Verlustlimit keine Garantie gegen Gaps; Not-Aus getestet | ✅ | `test_gate_blocks[*]`, `test_gap_executes_below_stop_loss_limit_not_guaranteed`, `test_emergency_stop_*`, `test_kill_switch_file`, `test_global_kill_switch_button` |
| Keine Echtgeldwege; Tests für falsche Kontoumgebung, doppelte Orders, Neustart, Verbindungsabbruch | ✅ | Seit 0.3.0 gibt es einen IBKR-**Paper**-Adapter (Freigabe 03.12.2026), aber keinen Live-Pfad: `test_no_live_order_paths_in_code`, `test_every_order_path_checks_paper_first`, `test_connect_rejects_*`, `test_account_switch_*`, `test_restart_does_not_double_order_or_double_book`, `test_ibkr_guard_*`, `test_duplicate_bars_and_orders_blocked`, `test_crash_and_restart_gives_identical_result`, `test_connection_loss_halts_then_resumes` |
| Report, Export, mobile UI, verständliche Startanleitung, Kostenübersicht | ✅ | Bericht JSON/CSV/MD; Screenshots iPhone 13 ohne Fehler; `README.md` (Schnellstart, Kosten) |
| TEST_REPORT.md mit tatsächlichen Befehlen, Exitcodes, Fehlern und verbleibenden Blockern | ✅ | `TEST_REPORT.md`, Logs in `reports/logs/` |
| REPO_AUDIT.md, CHANGELOG.md, Lockfile, .env.example, Rollback-Anleitung | ✅ | Dateien vorhanden; Rollback in `README.md` |

| IBKR-Paper: Reconnect, Heartbeat, Orderstatus, Duplikatvermeidung, Brokerabgleich, Abbruch bei Daten- und Verbindungsfehlern (spec/IBKR.md) | ✅ / ⚠️ | 53 Tests gegen nachgebauten IB-Client (`test_broker.py`). **Gegen ein echtes TWS noch nicht verifiziert** → `ibkr-check` auf Ihrem Rechner (IBKR_PAPER.md) |

**Keine Profitabilitäts- oder Live-Freigabe.** Kein Kriterium wurde allein aufgrund einer Beschreibung als
bestanden markiert.
