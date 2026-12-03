# Architektur KAI QUANT

Stand 2026-12-03, Version 0.3.0. Teil A beschreibt die historische Simulation. Teil B beschreibt die IBKR-Paper-Anbindung.
Teil B ist seit 0.3.0 nach Ihrer Freigabe („Papierkonto steht bereit“) **umgesetzt** und gegen einen nachgebauten IB-Client
getestet. Gegen ein echtes TWS ist sie noch **nicht** verifiziert.

---

## 1. Anforderungen

### Funktional
- Research: Tagesdaten laden, Qualität prüfen, technischer Scan mit Quelle und Datum je Aussage, ETF-Stammdaten.
- Strategien: 5 versionierte, regelbasierte Strategien. Walk-forward-, Holdout- und Benchmark-Validierung.
  Regime-Selektor ohne Look-ahead.
- Paper-Session: CHF 300 virtuell, Zeitlimit (z. B. 48 h), Risk Gate, T+1, Stopps, Not-Aus, Bericht und Export.
- Dashboard (11 Bereiche, mobil) und CLI (`health`, `validate`, `demo`, `session`, `signals`, `audit`, `kill`, `unkill`).

### Nicht funktional

| Eigenschaft | Anforderung | Umsetzung |
|---|---|---|
| Sicherheit | Kein Echtgeld, kein Hebel, fail-closed | Konstanten in `config.py`, mehrfach geprüft (Config, Gate, IBKR-Guard). Getestet inkl. Flag-Manipulation |
| Determinismus | gleicher Input → gleiches Ergebnis | Simulationszeit statt Wanduhr, keine Zufallszahlen. `test_session_is_reproducible` |
| Robustheit | Absturz, Datenlücke, Verbindungsabbruch | atomare SQLite-Checkpoints, `resume()`, `HALTED_*`-Zustände |
| Nachvollziehbarkeit | jede Entscheidung begründet | Tabellen `signals` und `journal` mit Gründen, Herkunft pro Datensatz |
| Kosten | keine kostenpflichtigen Dienste | rein lokal, offline. Daten aus öffentlichen Repositories mit Lizenz |
| Portabilität | Windows, macOS, Linux | universelles Lockfile mit Hashes, `start.sh` und `start.bat` |

### Rahmenbedingungen
Eine Person, lokaler Rechner, Python 3.11 oder neuer, keine Cloud. Ein LLM darf Code, Parameter oder Limits zur Laufzeit
nicht ändern.

---

## Teil A – Ist-Architektur

### 2. Komponenten

```
                      ┌──────────────────────── Benutzer ────────────────────────┐
                      │                                                          │
              ┌───────▼────────┐                                        ┌────────▼───────┐
              │  Streamlit UI  │  app/dashboard.py                      │      CLI       │ python -m kai_quant
              │ (11 Bereiche)  │                                        │  __main__.py   │
              └───────┬────────┘                                        └────────┬───────┘
                      │  liest Berichte/DB, setzt Steuerbefehle (PAUSE/STOP)     │
                      └──────────────────────┬───────────────────────────────────┘
                                             ▼
                                   ┌───────────────────┐
                                   │    pipeline.py    │  Orchestrierung (Universum laden, Validierung, Sessions)
                                   └───┬─────┬─────┬───┘
            ┌──────────────────────────┘     │     └─────────────────────────────┐
            ▼                                ▼                                   ▼
 ┌─────────────────────┐        ┌──────────────────────────┐        ┌──────────────────────────┐
 │ Datenschicht        │        │ Strategie & Validierung  │        │ Session-Engine           │
 │ data/lean.py        │        │ indicators, strategies   │        │ session.py               │
 │ data/csv_adapter.py │───────▶│ signals, regime          │───────▶│  ├─ risk.py (Gate)       │
 │ data/quality.py     │        │ validation.py            │        │  ├─ fees.py              │
 │ data/provenance.py  │        │ (backtesting.py 0.6.6)   │        │  ├─ market_calendar.py   │
 │ data/etf_meta.py    │        └──────────────────────────┘        │  │  (exchange_calendars) │
 └─────────┬───────────┘                                            │  └─ report.py            │
           │                                                        └────────────┬─────────────┘
           ▼                                                                     ▼
 data/lean_sample (SHA256)                                          ┌──────────────────────────┐
 data/financedatabase (SHA256)                                      │ db.py – SQLite-Ledger    │
 data/user (CSV + .meta.json)                                       │ sessions, orders, fills, │
                                                                    │ signals, journal, equity │
                                                                    └──────────────────────────┘
 Querschnitt: config.py (Sicherheitskonstanten) · ibkr_guard.py (nur Prüfung, kein Order-Adapter)
              research.py (Sanitizer gegen Prompt-Injection) · repo_audit.py (Dependency-/Repo-Audit)
```

### 3. Datenfluss einer Paper-Session

```
Tagesdaten (real, adjustiert) ──► quality.usable_segment ──► check_daily (OK/WARN/STALE/INVALID)
                                                                     │
Minutenbars (Feed) ──► SessionEngine.run ──► _apply_controls (Kill-Datei, UI-Steuerbefehl)
                                             │
                     neuer Handelstag? ──► _strategy_for (fest | Regime + Validierung VOR Stichtag)
                                             │
                                             ▼
                               signals.generate(as_of = Vortag)  → Tabelle signals (mit Gründen)
                                             │ LONG
                                             ▼
                               risk.check_buy(AccountSnapshot, cfg)  → Ablehnung mit Gründen
                                             │ genehmigt
                                             ▼
                      Ausführung frühestens zur nächsten Eröffnung + Spread/Slippage + Gebühren + FX
                                             │
                      orders (client_order_id = Hash, idempotent) → fills → T+1-Abwicklung
                                             │
                      Stopp / Verlustlimit / Zeitlimit / Datenlücke → Glattstellung oder HALTED_*
                                             │
                      Checkpoint (state_json, atomare Transaktion) → report.py → JSON/CSV/MD
```

### 4. Zustandsmaschine der Session

```
 CREATED ──start──► RUNNING ──pause──► PAUSED ──resume──► RUNNING
                      │  │
                      │  ├─ Verlustbudget erreicht ─────► HALTED_LOSS_LIMIT   (keine neuen Orders)
                      │  ├─ Feed-Abbruch ───────────────► HALTED_CONNECTION   (resume() → RUNNING)
                      │  ├─ Not-Aus / Kill-Datei ───────► HALTED_EMERGENCY    (glattgestellt, endgültig)
                      │  ├─ Zeitlimit ──► EXPIRED_CLOSING ──(nächste Eröffnung)──► EXPIRED
                      │  │               (End-Regel „halten“: direkt EXPIRED, Bewertung zum Marktwert)
                      │  └─ Datenende vor Zeitlimit ────► COMPLETED_DATA_END
                      │
                      └─ Daten je Symbol veraltet/fehlerhaft: Status bleibt RUNNING, aber data_ok[symbol] = False
                         → Risk Gate lehnt neue Positionen ab, Journal „DATA_STALE“; frische Bars heben die Sperre auf
```

### 5. Speicher: SQLite statt Server-Datenbank

| Tabelle | Zweck | Schlüssel / Schutz |
|---|---|---|
| `sessions` | Konfiguration, Status, `state_json` (Checkpoint), `control` (UI → Engine) | `session_id` |
| `orders` | simulierte Orders | `client_order_id` PRIMARY KEY verhindert doppelte Orders; `CHECK qty > 0`, `side IN (BUY, SELL)` |
| `fills` | Ausführungen inkl. Kommission, FX, Spread und Slippage, Cash-Effekt | – |
| `signals` | jedes Signal mit Entscheidung und Gründen | – |
| `journal` | Ereignisse (WARN, HALT, Steuerbefehle) | – |
| `equity` | Equity-Kurve | `(session_id, sim_time)` |

UI und Engine sprechen nur über die Datenbank miteinander (Spalte `control`). Damit gibt es keinen
gemeinsamen Prozesszustand und keine offenen Ports.

### 6. Fehlerbehandlung (Ist)

| Fehler | Verhalten | Test |
|---|---|---|
| fehlende oder veraltete Daten | `data_ok[symbol] = False`, Journal `DATA_STALE`, keine neuen Positionen | `test_stale_data_*` |
| ungültiger Bar (OHLC, NaN, ≤ 0) | Bar wird übersprungen und protokolliert | `test_invalid_bar_skipped` |
| Absturz mitten in der Verarbeitung | Rollback, `resume()` ab Checkpoint, identisches Ergebnis | `test_crash_and_restart_gives_identical_result` |
| doppelter Bar oder doppelte Order | Bar wird ignoriert, `client_order_id`-Konflikt | `test_duplicate_bars_and_orders_blocked` |
| Gap unter Stopp | Ausführung zum Eröffnungskurs, Verlust kann über dem Budget liegen (offen ausgewiesen) | `test_gap_executes_below_stop_*` |
| Fremdtext mit Anweisungen | wird bereinigt und als verdächtig markiert, nie ausgeführt | `test_sanitizer_flags_prompt_injection`, `test_etf_meta.py` |

---

## Teil B – IBKR-Paper-Anbindung (umgesetzt in 0.3.0)

### 7. Ziel und Grenzen

- **Ziel:** Dieselbe Session-Engine soll statt gegen den lokalen Simulator gegen ein **IBKR-Paper-Konto** (DU…/DF…) laufen
  können. Damit lassen sich echte Orderbestätigungen, Teilausführungen und Ablehnungen beobachten.
- **Nicht Ziel:** Live-Handel, Margin, Shorts, Cloud-Betrieb, kostenpflichtige Marktdaten. Für all das gibt es im Code
  keinen Pfad. `test_no_live_order_paths_in_code` erlaubt Orderversand nur in `broker/ibkr_paper.py` und dort genau
  einmal. `test_every_order_path_checks_paper_first` belegt per Syntaxbaum, dass jeder Weg dorthin zuerst
  `_assert_paper()` aufruft.
- **Dateien:** `kai_quant/broker/{base,sim,ibkr_paper}.py`, `kai_quant/broker_session.py`, `kai_quant/ibkr_cli.py`,
  Tests in `tests/test_broker.py` mit `tests/fake_ib.py`.

### 8. Broker-Port (Ports & Adapters)

```
                         ┌─────────────────────────────┐
                         │       SessionEngine         │  unverändert: Signale, Risk Gate, Ledger
                         └──────────────┬──────────────┘
                                        │ BrokerPort (Protokoll)
              ┌─────────────────────────┼──────────────────────────┐
              ▼                         ▼                          ▼
   ┌────────────────────┐   ┌───────────────────────┐   ┌───────────────────────────┐
   │ SimBroker (heute)  │   │ ReplayBroker (Tests)  │   │ IBKRPaperBroker (Ziel)    │
   │ Fills aus Bars     │   │ aufgezeichnete Events │   │ nur nach Freigabe         │
   └────────────────────┘   └───────────────────────┘   │  ├─ ibkr_guard (vor jedem │
                                                        │  │   Connect + periodisch)│
                                                        │  ├─ Heartbeat / Reconnect │
                                                        │  └─ Abgleich (Reconcile)  │
                                                        └────────────┬──────────────┘
                                                                     │ localhost:7497 / 4002 (nur Paper-Ports)
                                                                     ▼
                                                        TWS / IB Gateway (Paper), vom Nutzer gestartet
```

```python
class BrokerPort(Protocol):                                   # kai_quant/broker/base.py
    def submit(self, intent: OrderIntent) -> OrderUpdate: ...  # idempotent über client_order_id (= IBKR orderRef)
    def poll(self, client_order_id: str) -> OrderUpdate: ...
    def cancel(self, client_order_id: str) -> None: ...
    def positions(self) -> dict[str, float]: ...
    def open_order_refs(self) -> set[str]: ...
    def executed_refs(self) -> dict[str, float]: ...
# IBKRPaperBroker zusätzlich: connect(), heartbeat(), wait(), submit_stop(), daily_bars()
```

Die historische `SessionEngine` (Teil A) bucht über `SimBroker`. Die zyklische `BrokerSession` arbeitet mit jedem
Broker (`IBKRPaperBroker` oder `SimBroker` für einen Trockenlauf) und führt ein eigenes Teil-Ledger für das virtuelle
Kapital. Das Paper-Konto dient nur der Ausführung.

### 9. Zustandsmaschine einer Order

```
 INTENT ──Risk Gate ok──► PENDING_SUBMIT ──ack──► SUBMITTED ──teilweise──► PARTIAL ──rest──► FILLED
    │                          │                     │                        │
    └─abgelehnt─► BLOCKED      └─timeout─► UNKNOWN ──Reconcile──► (SUBMITTED | FILLED | REJECTED)
                                                     └─cancel─► CANCELLED      REJECTED (Broker)
```

`UNKNOWN` ist der entscheidende Zustand. Solange eine Order unklar ist, werden **keine neuen Orders** gesendet. Die
Engine gleicht zuerst über `open_orders()` und `positions()` ab. Grundsatz: lieber eine verpasste Chance als eine
Doppelorder.

### 10. Zuverlässigkeit (umgesetzt)

| Thema | Umsetzung | Test |
|---|---|---|
| Paper-Prüfung | vor dem Verbinden (Port, Host, Freigabe, Konto), nach dem Verbinden (gemeldete Konten), vor **jeder** Order | `test_connect_*`, `test_account_switch_*` |
| Heartbeat | jeder Zyklus (`reqCurrentTime`). Fehler → `HALTED_CONNECTION`, keine Orders | `test_connection_loss_halts_then_resume` |
| Reconnect | bewusst **kein** automatisches Wiederverbinden. Neustart mit `--resume` durchläuft alle Prüfungen erneut | ebd. |
| Reconcile | offene Orders, Schutzstopps und Bestand (Universum) gegen Ledger. Abweichung → `HALTED_RECONCILE`, keine automatische Korrektur | `test_unknown_order_halts_for_reconcile`, `test_foreign_position_*` |
| Duplikate | `orderRef` = client_order_id. Vor dem Senden Suche in Trades und Ausführungen. Gebuchte `execId`s werden gespeichert | `test_duplicate_client_order_id_*`, `test_restart_does_not_double_*` |
| Kontowechsel | Paper-Prüfung vor jeder Order schlägt fehl → `HALTED_BROKER_GUARD` | `test_account_switch_mid_session_halts` |
| Marktdaten | Tagesbars von IBKR mit Herkunft. Unvollständiger heutiger Bar wird verworfen. Letzter Bar ≠ Vortag → keine Order | `test_stale_daily_data_blocks_orders`, `test_incomplete_bar_*` |
| Schutzstopp | GTC-Stopp beim Broker nach jedem Kauf. Nicht platzierbar → `HALTED_RISK` + Glattstellung | `test_session_buys_once_and_places_broker_stop`, `test_stop_gap_*` |
| Not-Aus | Stopp stornieren, verkaufen, `HALTED_EMERGENCY_DONE` | `test_kill_switch_cancels_stop_and_flattens` |
| Harte Schranken | USD 500 pro Order, ganze Stück, freigegebene Symbole, Limit +0.5 % | `test_adapter_hard_limits_block_before_sending` |

### 11. Beobachtung

Was es heute gibt: `journal` und `signals` in SQLite sowie Bereiche für Status und Ereignisse im Dashboard. Ziel: Ampeln im
Dashboard für Verbindung, letzter Heartbeat, Datenalter und Abgleichsstatus. Externe Dienste wie Datadog oder Honeycomb
sind **nicht** vorgesehen: Sie kosten Geld und würden Kontodaten nach aussen senden.

### 12. Last und Skalierung

Ein Konto, 1 bis 8 Symbole, Minutenbars: unter 10 Ereignisse pro Sekunde. SQLite mit WAL reicht um Grössenordnungen aus.
Horizontale Skalierung ist **nicht** nötig. Eine Session läuft in einem Prozess. Hochverfügbarkeit ist bewusst kein
Ziel: Bei einem Ausfall wird gestoppt, nicht übernommen.

---

## 13. Abwägungen (Architekturentscheidungen)

| Entscheidung | Gewählt | Verworfen | Begründung / Preis |
|---|---|---|---|
| Engine | eigene Session-Engine + backtesting.py | LEAN | LEAN hat das Repository-Gate nicht bestanden (dotnet und Docker blockiert, CI unbelegt). Preis: eigene Engine muss selbst getestet werden (142 Tests) |
| Speicher | SQLite | PostgreSQL | kein Server, eine Datei, transaktional. Preis: nur ein Schreiber |
| UI ↔ Engine | über DB-Spalte `control` | REST oder WebSocket | keine offenen Ports, absturzsicher. Preis: Reaktion erst beim nächsten Bar |
| Zeit | Simulationszeit | Wanduhr | reproduzierbar und testbar. Preis: Live-Betrieb braucht später eine Uhr-Abstraktion |
| Positionen | max. 1 offen (Standard) | mehrere | bei CHF 300 und Mindestgebühren wirtschaftlich nicht sinnvoll. Behebt einen Fehler mit kombiniertem Risiko |
| ETF-Metadaten | gepinnte Datei mit SHA256 | PyPI-Paket `financedatabase` | Paket lädt ungepinnt zur Laufzeit nach. Preis: Updates nur manuell |
| IBKR-Bibliothek (Ziel) | offen: offizielle `ibapi` prüfen | – | Kandidaten durchlaufen zuerst das Repository-Gate (Lizenz, SHA, Tests). Keine Wahl ohne Nachweis |

## 14. Was bei Wachstum neu zu bewerten ist

1. **Mehrere Konten oder Sessions gleichzeitig:** SQLite hat dann mehrere Schreiber, also auf PostgreSQL oder eine Datei
   pro Session wechseln.
2. **Intraday-Signale:** brauchen lizenzierte Echtzeitdaten (kostenpflichtig, also Ihre Freigabe) und eine Uhr-Abstraktion.
3. **Cloud-Betrieb:** erst nach Prüfung von Kosten, Authentifizierung und Sicherheit (spec/IBKR.md). Gateway nie öffentlich,
   nur per Tunnel. Secrets in einem Secret-Store.
4. **Mehr als 1 Position:** Risikobudget pro Platz aufteilen ist bereits umgesetzt. Dazu kommen Korrelationsgrenzen.
5. **LEAN erneut prüfen,** sobald dotnet oder Docker verfügbar sind und CI-Status je SHA belegt werden kann.

## 15. Umsetzungsstand IBKR-Paper-Anbindung

| # | Schritt | Stand |
|---|---|---|
| 1 | Broker-Port, `SimBroker` aus `session.py` herausgelöst | ✅ 0.3.0, alle bisherigen Tests unverändert grün |
| 2 | Tests für UNKNOWN, Teilfill, Reject, Disconnect, Reconcile (nachgebauter IB-Client statt ReplayBroker) | ✅ 53 Tests in `tests/test_broker.py` |
| 3 | IBKR-Bibliothek durch das Repository-Gate | ✅ ib_async 2.1.0 (BSD-2), optionales Lock. Upstream-Tests nicht ausgeführt (siehe REPO_AUDIT.md) |
| 4 | `IBKRPaperBroker` gegen Ihr Paper-Konto | ✅ umgesetzt. ⏳ **erster echter Lauf auf Ihrem Rechner** (`ibkr-check`, dann `ibkr-paper --once`) |
| 5 | Marktdaten-Abo | ⛔ nur mit Ihrer Freigabe (kostenpflichtig) |
