# Testbericht KAI QUANT – 03.12.2026

Umgebung: Linux-Container, Python 3.13.18, Installation ausschliesslich aus `requirements.lock`
(48 Pakete mit SHA256-Hashes). Alle Ausgaben stammen aus tatsächlichen Läufen. Die Logs liegen in
`reports/logs/`.

## 1. Zusammenfassung

| Prüfung | Befehl | Exit | Ergebnis |
|---|---|---|---|
| Projekt-Testsuite | `python -m pytest -v` | **0** | **196 passed** (23.9 s) – `reports/logs/pytest_full.log` |
| Installation aus Lockfile + Tests, saubere Kopie | `./start.sh --test` | **0** | 196 passed – `reports/logs/start_sh_test.log` |
| Dashboard-Start über Startskript | `./start.sh` → `GET /_stcore/health` | – | `ok` / HTTP 200 (inkl. automatischer Erstvalidierung) |
| Browser-Smoke-Test (Chromium/Playwright) | 5 Ansichten Desktop + iPhone 13, Session über UI gestartet | – | 0 Exceptions, 0 JS-Fehler |
| Upstream backtesting.py 0.6.6 (wie CI, mit `[test]`) | `python -m backtesting.test` | **0** | 80 Tests OK |
| Upstream backtesting.py ohne Test-Extras | `python -m backtesting.test` | 1 | 4 Errors: fehlendes optionales `sambo` (3×), README nicht im Wheel (1×) – Umgebungsursache, kein Kernfehler |
| Upstream exchange_calendars 4.13.4 (XNYS) | `pytest tests/test_xnys_calendar.py` | **0** | 145 passed |
| Schwachstellen-Scan | `pip-audit==2.10.0 -r requirements.lock --require-hashes` | **0** | No known vulnerabilities found |
| Repository-/Dependency-Audit | `python -m kai_quant audit` | **0** | 48 Pakete, 0 Schwachstellen, 22 Repos erreichbar, keine neuen Releases ggü. Pin |
| CLI-Läufe | `health`, `validate`, `demo`, `signals`, `session` (3 Szenarien) | alle **0** | siehe Abschnitt 4 |
| Windows-Startskript `start.bat` | – | – | **nicht getestet** (kein Windows verfügbar) |

## 2. Abdeckung der Abnahmekriterien durch Tests (196 Tests)

| Bereich | Tests (Datei) |
|---|---|
| Daten: LEAN-Format, Skalierung, Split-/Dividendenfaktoren, Minutendaten/Zeitzone, Herkunftspflicht, CSV ohne Herkunft abgelehnt | `test_data.py` (16) |
| Datenqualität: NaN, ≤0, OHLC-inkonsistent, veraltet → STALE, Fixture nie produktiv, QQQQ-Lücke erkannt | `test_data.py` |
| Börsenkalender: Santa-Claus-Fenster 2019 exakt, T+1 über Wochenende/Feiertag | `test_data.py` |
| **Kein Look-ahead:** Zielposition aller 5 Strategien identisch bei abgeschnittener Historie | `test_strategies_validation.py` |
| Ausführung frühestens zur nächsten Eröffnung inkl. Spread/Slippage (Preis exakt geprüft) | `test_execution_next_open_and_costs` |
| Gebühren: Minimum, 1 %-Deckel, Fixed-Tarif, Fee-Optimizer, Skalierung für Fractional-Backtest | `test_strategies_validation.py` |
| Walk-forward: Parameterwahl nur mit Trainingsdaten vor Testfenster/Holdout; Reproduzierbarkeit | `test_walk_forward_selects_only_on_train`, `test_backtest_reproducible` |
| Regime/Selektor nutzt nur Validierungsfenster vor Stichtag; BEAR → keine Einstiege | `test_regime_*` |
| **CHF 300 / 48h-Session** auf realen Minutendaten, Buchhaltungsidentität, Kosten, Benchmark | `test_chf300_48h_session_on_real_minute_data` |
| Risk Gate blockiert: Pause, Not-Aus, Daten schlecht, Markt zu, Pyramidisierung, Max-Positionen, Verlustbudget, Gebührenbudget, Kleinstorder, ganze Aktien, Short, Überverkauf, Nicht-Paper | `test_gate_*` (13) |
| Cash-Settlement T+1: nur abgewickelte Mittel handelbar | `test_gate_uses_only_settled_cash_t_plus_1` |
| Kombiniertes geplantes Risiko mehrerer Positionen ≤ Budget (Regression) | `test_combined_planned_risk_within_budget` |
| Stopp intraday; **Gap unter Stopp → Ausführung zum Eröffnungskurs, Verlust > Budget** (Verlustlimit keine Garantie) | `test_stop_loss_triggers_intraday`, `test_gap_executes_below_stop_loss_limit_not_guaranteed` |
| Verlustlimit stoppt Session, keine neuen Orders trotz neuem LONG-Signal | `test_loss_limit_halts_and_no_new_orders` |
| Not-Aus (Session), Kill-Switch-Datei, globaler Not-Aus-Button im UI | `test_emergency_stop_*`, `test_kill_switch_file`, `test_global_kill_switch_button` |
| Fehlende/veraltete Daten (Minutenlücke), ungültiger Bar, Datenende vor Deadline | `test_stale_data_*`, `test_invalid_bar_skipped`, `test_data_end_before_deadline` |
| Marktschluss bei Zeitlimit → Glattstellung zur nächsten Eröffnung; Alternativregel „halten“ | `test_market_closed_at_deadline_*`, `test_hold_mark_to_market_end_rule` |
| **Neustart nach Absturz** (Rollback der Transaktion, identisches Endergebnis) | `test_crash_and_restart_gives_identical_result` |
| **Verbindungsabbruch** → HALTED_CONNECTION, Wiederaufnahme | `test_connection_loss_halts_then_resumes` |
| **Doppelte Orders/Bars** blockiert | `test_duplicate_bars_and_orders_blocked` |
| **Falsche Kontoumgebung** (Live-Port, Nicht-DU-Konto, Remote-Host, 0.0.0.0, fehlende Freigabe, Broker meldet Live-Konto/keine Konten) | `test_ibkr_guard_*` (11) |
| Keine Echtgeldwege im Code; keine Secrets; `.env.example` ohne Werte | `test_no_live_order_paths_in_code`, `test_no_secrets_committed` |
| Prompt-Injection in externen Texten erkannt, kein Einfluss auf Orders; keine erfundenen Fundamentaldaten | `test_sanitizer_*`, `test_company_research_does_not_invent` |
| Dashboard: alle 11 Seiten rendern, Session über Formular, Bestätigungspflicht, ETF-Suche CHF/SIX | `test_dashboard.py` (15) |
| ETF-Stammdaten: SHA256-Prüfung, manipulierte/fehlende Datei abgelehnt, Watchlist-Symbole, unbekanntes Symbol nicht erfunden, CHF/SIX-Filter, delistete ETFs ausgeschlossen, ISIN-Suche, Fremdtext bereinigt | `test_etf_meta.py` (12) |
| Abdeckungslücken geschlossen: alle Konfigurations-Sperren, Manipulation des Build-Flags, ungültige Preise, Mindestorder, Verkauf bei geschlossenem Markt, fremder IBKR-Host, Duplikate/Sprünge, T+1 übers Wochenende, eigene CSV nur mit Herkunft (Rollback), Auto-Selektor ohne Validierung handelt nicht, Symbol ohne Tagesdaten | `test_coverage_gaps.py` (29) – Branch-Coverage 82 % → 85 %, siehe `TEST_STRATEGY.md` |
| **IBKR-Paper-Adapter** gegen nachgebauten IB-Client: nur Paper (Freigabe, Ports, Host, Konto vor und nach dem Verbinden), Kontowechsel, Build-Flag, readonly, harte Schranken (USD 500, ganze Stück, Universum), Duplikate, Ablehnung, Senden mit Fehler, keine Antwort, Teilausführung, Heartbeat, Datenherkunft | `test_broker.py` |
| **Broker-Session**: Kauf + Schutzstopp beim Broker, Gap unter Stopp (Verlust > Budget), unklare Order → HALTED_RECONCILE, fremde Position → Halt, veraltete Daten, heutiger Teilbar verworfen, Verbindungsabbruch + Fortsetzen, Neustart ohne Doppelorder/Doppelbuchung, Not-Aus, Marktschluss, Zeitlimit, Pause, Stopp in TWS storniert/abgelehnt, FLAT-Signal, Teilausführung + Storno | `test_broker.py` (53 inkl. CLI) |
| Strukturtest: Orderversand nur im Paper-Adapter, genau eine Stelle, jeder Weg ruft zuerst `_assert_paper()` | `test_no_live_order_paths_in_code`, `test_every_order_path_checks_paper_first` |

## 3. Während der Entwicklung gefundene und behobene Fehler

| # | Fehler | Gefunden durch | Behebung |
|---|---|---|---|
| 1 | QQQ-Daten 2004–2011 fehlen (Ticker QQQQ), +47 % Scheinsprung am 2011-03-23; EEM-Faktorinkonsistenz | Datenqualitätsprüfung | `usable_segment()` verwendet nur den letzten sauberen Abschnitt (QQQ ab 2011-03-23, EEM ab 2003-04-11) |
| 2 | Börsenkalender endete 1 Jahr in der Zukunft → Absturz der Seite „Saison-Scanner“ (Fenster 2027/28) | Dashboard-Test | Kalender bis Ende des übernächsten Jahres |
| 3 | UI-Test klickte per Index den globalen Not-Aus und legte `KILL_SWITCH` im Projekt an | Seitenleisten-Hinweis „Not-Aus aktiv“ | Buttons per Beschriftung, Testordner isoliert; eigener Test für den Not-Aus-Button |
| 4 | **Risiko-Fehler:** Jede neue Position durfte das gesamte Rest-Verlustbudget nutzen → bei 2 Positionen doppeltes Budget geplant; 30-Tage-Session stoppte nach 3 Tagen am Verlustlimit | CLI-Session 2020-02-14 | Budget wird auf freie Positionsplätze verteilt + Regressionstest |
| 5 | Folge von 4: Bei CHF 300 / CHF 3 Budget / 2 Plätzen macht der Fee-Optimizer jeden Trade unmöglich (Kosten > 1 %) | Testsuite (12 rote Tests) | Standard `max_open_positions = 1` (dokumentiert) |
| 6 | Secret-Scan-Test durchsuchte die Fremdpakete in `.venv-check` | Test im Lockfile-Venv | Ausschluss aller `.venv*`-Ordner |
| 7 | Testannahme falsch: CHF-49-Order sollte zulässig sein, Fee-Optimizer lehnt korrekt ab (1.3 %) | Test | Test korrigiert und als Fee-Optimizer-Fall ergänzt |

## 4. Tatsächliche Ergebnisse (historische Simulation, keine Prognose)

### 4.1 Paper-Sessions (CHF 300 virtuell, Verlustbudget CHF 3, Stopp 1 %, USDCHF 0.80 Annahme)

| Session | Daten | Ergebnis | Benchmark Buy-and-hold | Bemerkung |
|---|---|---|---|---|
| **48h Demo** (`demo`) | SPY-Minuten 07.10.2013 09:30 ET → 09.10. 09:30 ET | **CHF −2.73** (2 Trades, Kosten CHF 0.86), Status EXPIRED | CHF −3.98 | Kauf zur Eröffnung, Stopp am 08.10. 14:08 ET |
| 30 Tage, `auto`, SPY+IWM ab 14.02.2020 | Tagesdaten | **CHF −2.73**; danach Rest-Verlustbudget CHF 0.27 → 17 Signale abgelehnt (übrige: Ziel bereits erreicht) | **CHF −86.01 (−28.7 %)** | Verlustbudget schützte vor dem Covid-Crash |
| 7 Tage, Santa Claus, SPY ab 20.12.2019 | Tagesdaten | **CHF +0.50** (Kosten 0.86) | CHF +1.10 | Glattstellung zum ersten Kurs bei Sessionende |
| 30 Tage, `auto`, SPY+IWM+QQQ ab 01.03.2017 | Tagesdaten | **CHF −2.73**; IWM/QQQ: keine validierte Strategie vor Stichtag → kein Handel | CHF −3.54 | Selektor ohne Look-ahead |

### 4.2 Walk-forward-Validierung (Kapital USD 375 ≈ CHF 300; OOS = verkettete 1-Jahres-Testfenster; Holdout 01.04.2019–31.03.2021)

**SPY** (OOS 2004-01-02 … 2018-12-31)

| Strategie | OOS netto % | OOS MaxDD % | OOS Sharpe | Trades | B&H netto % | B&H MaxDD % | Holdout % | Holdout B&H % |
|---|---|---|---|---|---|---|---|---|
| trend_sma | +83.3 | −19.3 | +0.44 | 55 | +163.5 | −54.8 | +16.6 | +41.2 |
| momentum | +23.4 | −27.2 | +0.19 | 101 | +163.5 | −54.8 | +23.3 | +41.2 |
| mean_reversion | +19.0 | −11.0 | +0.25 | 98 | +163.5 | −54.8 | −10.1 | +41.2 |
| breakout | +44.8 | −27.1 | +0.33 | 48 | +163.5 | −54.8 | +19.2 | +41.2 |
| santa_claus | −6.4 | −13.1 | −0.18 | 30 | +163.5 | −54.8 | −0.5 | +41.2 |

**IWM** (OOS 2006-05-26 … 2018-05-25)

| Strategie | OOS netto % | OOS MaxDD % | OOS Sharpe | Trades | B&H netto % | B&H MaxDD % | Holdout % | Holdout B&H % |
|---|---|---|---|---|---|---|---|---|
| trend_sma | +14.9 | −40.5 | +0.15 | 59 | +115.8 | −57.3 | +28.7 | +43.2 |
| momentum | +24.0 | −31.1 | +0.21 | 72 | +115.8 | −57.3 | +10.1 | +43.2 |
| mean_reversion | +24.2 | −13.5 | +0.31 | 59 | +115.8 | −57.3 | +1.5 | +43.2 |
| breakout | −17.7 | −33.9 | −0.06 | 41 | +115.8 | −57.3 | +21.7 | +43.2 |
| santa_claus | +10.0 | −11.4 | +0.25 | 12 | +115.8 | −57.3 | −2.3 | +43.2 |

**QQQ** (nur ab 2011-03-23 sauber → OOS 2017-03-23 … 2019-03-22, statistisch schwach)

| Strategie | OOS netto % | OOS MaxDD % | OOS Sharpe | Trades | B&H netto % | B&H MaxDD % | Holdout % | Holdout B&H % |
|---|---|---|---|---|---|---|---|---|
| trend_sma | +31.0 | −10.8 | +1.10 | 7 | +41.3 | −22.0 | +39.9 | +72.7 |
| momentum | +24.6 | −13.7 | +0.88 | 6 | +41.3 | −22.0 | +49.9 | +72.7 |
| mean_reversion | −1.8 | −9.3 | −0.06 | 23 | +41.3 | −22.0 | −10.8 | +72.7 |
| breakout | +20.0 | −14.0 | +0.90 | 5 | +41.3 | −22.0 | +34.5 | +72.7 |
| santa_claus | −2.5 | −8.8 | −0.18 | 2 | +41.3 | −22.0 | −0.9 | +72.7 |

**Santa-Claus-Fenster (netto nach Kosten, je Jahr):** SPY 1998–2020: 23 Jahre, 65 % positiv,
Ø +0.41 % (brutto +0.79 %). IWM 2000–2020: 21 Jahre, 57 % positiv, Ø +0.35 %. QQQ 2011–2020: 10 Jahre,
40 % positiv, Ø +0.02 %. Kosten je Fenster ≈ USD 0.92 (Kommission + FX).

**Stresstest Holdout trend_sma SPY:** Basis +16.6 % → Spread/Slippage ×3: +16.0 % · Fixed-Tarif: +14.5 % ·
Mindestkommission ×2: +15.5 % · **CHF-Aufwertung 10 %: +6.0 % in CHF**. (Die Spalte „Kosten_USD“ enthält
nur Kommission + FX, Spread/Slippage stecken im Ausführungspreis.)

**Interpretation:** Keine Strategie schlägt Buy-and-hold bei der Nettorendite. Trendfolge und Mean Reversion
senken den Drawdown deutlich. Die Ergebnisse gelten nur für diese ETFs und Zeiträume. Das ETF-Universum wurde
rückblickend gewählt (Auswahlverzerrung möglich). **Keine Profitabilitäts- oder Live-Freigabe.**

Annahmen: Sharpe = Mittel/Std der Tagesrenditen × √252, risikofreier Zins 0. Dividenden über LEAN-Preisfaktoren
(rückwärts adjustiert, keine separate Dividendenbuchung). Fractional Shares in 0.0001-Schritten.

## 5. Verbleibende Blocker / nicht geprüft

1. **Keine aktuellen Marktdaten**: Kurs-Hosts (Yahoo, Stooq, FRED, Nasdaq) in der Build-Umgebung blockiert.
   Mitgelieferte Daten enden am 31.03.2021. Lösung: CSV-Import mit Herkunft im Dashboard, oder eine
   lizenzierte Datenquelle nach Kostenfreigabe.
2. **LEAN** nicht ausführbar (.NET/Docker-Quellen blockiert) → Gate nicht bestanden, nicht integriert.
3. **IBKR-Tarife, Marktdaten- und Kontobedingungen nicht live verifiziert** (Seiten blockiert) → als Annahmen
   markiert. Kein IBKR-Adapter (bewusst, MVP).
4. **GitHub-API** (CI-Status je SHA, Advisories, Dependents) blockiert → Nutzungsnachweise UNVERIFIED.
5. Keine historische USDCHF-Reihe → FX nur als konstante Annahme + Stress.
6. Short-/Pairs-Simulation mit Leihkosten, News-Feeds, Unternehmens- und Makrodaten, Telegram, KI-Research:
   **nicht implementiert** (keine lizenzierte Quelle bzw. Freigabe). Das UI zeigt „nicht verfügbar“.
7. `start.bat` (Windows) nicht ausgeführt.
8. Tagesbar-Sessions: Der Zeitpunkt des Stopps innerhalb des Tages ist unbekannt. Der Fill wird zum Stoppkurs
   (bzw. bei Gap zur Eröffnung) mit dem Zeitstempel der Eröffnung gebucht.
