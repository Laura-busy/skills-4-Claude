# KAI QUANT – Autonomous Trading Intelligence — Claude Code Arbeitsauftrag
Stand: 03.12.2026. Forschungs- und Paper-Trading-Projekt, kein Echtgeldhandel.

## Auftrag
Baue eine lokal ausführbare, später optional auf einem geeigneten Cloud-Server betreibbare private Research- und Trading-Simulationsanwendung mit IBKR als primärem Broker. Beginne mit einem Audit, nicht mit der Installation aller Kandidaten. Arbeite eigenständig innerhalb des Projektordners; keine globalen Installationen, kostenpflichtigen Dienste, Brokerzugriffe oder Echtgeldorders ohne separate Freigabe. Keine Secrets in Git. Keine bestehenden Projekte überschreiben.

## Phase 0: Repository-Gate
Lies REPOSITORIES.md. Prüfe über offizielle GitHub-API/Pages: archiviert?, letzter stabiler Release, Commit-SHA, Lizenz, offene Sicherheitswarnungen, letzte erfolgreiche CI für exakt den gewählten Commit, tatsächliche Nutzung (öffentliche Integrationen/Downstream-Projekte; Stars allein reichen nicht). Dokumentiere URLs, Datum und Belege. Falls unklar, Status UNVERIFIED und nicht integrieren. Prüfe Quellcode und Installationsskripte vor Ausführung. Isolierte Umgebung, keine Secrets, minimale Rechte. Pinne Versionen und Hashes. Führe dokumentierte Upstream-Tests und lokale Smoke-Tests aus; protokolliere tatsächliche Ausgaben, niemals Tests erfinden. Erst nach bestandenem Gate integrieren. Keine pauschale Behauptung profitabler Signale.

## Phase 1: Minimaler Aufbau
Python, lokales SQLite, einfache Streamlit-Oberfläche als vorgeschlagener Start; LEAN als bevorzugte zentrale Engine prüfen; falls zu komplex oder nicht kompatibel, zunächst backtesting.py als schlanke Alternative einsetzen. VectorBT nur bei nachgewiesenem Zusatznutzen. OpenBB als optionalen Research-Adapter prüfen. Freqtrade separat nur für Krypto; Alpaca optional als Paper-/Datenadapter nach Prüfung der Verfügbarkeit und Kosten in der Schweiz. Zunächst lokale historische CSV-Daten mit klarer Herkunft, keine API nötig. Keine Fake-Kurse in produktiven Ansichten; synthetische Fixtures nur in Tests. Datenadapter mit Zeitstempel, Zeitzone, Währung, Aktualität und Quellenangabe. Keine Live-Order-Schnittstelle implementieren.

## Phase 2: Signale und Strategien
Implementiere zunächst ETF-Trendfolge, Momentum/Swing und saisonale Muster (Santa-Claus-Fenster: letzte fünf Handelstage Dezember und erste zwei Januar; Börsenkalender verwenden). Watchlist SPY, QQQ, IWM, DIA, SMH, XLK, XLY, GLD; BTC/ETH optional getrennt. Weitere Forschungsstrategien: Mean Reversion, Breakout, Crypto Spot, Earnings, Pairs, Arbitrage; erst nach separater Machbarkeitsprüfung. Signale BUY/SELL/HOLD als hypothetische Modellereignisse, jeweils Zeit, Datenquelle, Regel, Parameter, Risikohinweis und Gültigkeit. Fehlende/veraltete Daten: NO_SIGNAL. Kein LLM als alleiniger Signalgeber. Kein Hebel und keine realen Shorts; bearish Research und isolierte Short-Simulation mit realistischen Leihkosten, Verfügbarkeit und Verlustszenarien zulässig.

## Phase 3: Validierung
Zeitlich getrennte Trainings-/Validierungs-/Testperioden, Walk-forward, keine Zukunftsdaten, keine Survivorship-Verzerrung bei dynamischen Universen, Dividenden/Splits korrekt behandeln. Gebühren, Spread, Slippage, Ausführung frühestens nächste handelbare Periode, Benchmark Buy-and-hold, CHF-Währungsrisiko. Kennzahlen: Nettorendite, Maximum Drawdown, Sharpe (Annahmen offenlegen), Trade-Anzahl, Verlustserien, Exposure, Out-of-sample-Ergebnis. Sensitivität und Stressszenarien; keine Optimierung auf Testdaten. Saisonale Hypothesen auf mehreren Jahren prüfen. Kein Profitversprechen. Paper-Kapital frei konfigurierbar, Standard CHF 300 virtuell. Beispielhafte Risikolimits konfigurierbar und als Annahmen markieren. Stopps sind keine garantierten Ausführungspreise.

## Phase 4: Dashboard
Market Overview, Watchlist, Opportunity Finder, Signal Center, Seasonal Scanner, Backtests, Risk Manager, Paper Trading, Journal, Performance, Datenqualität und Repository-Status. Optional Nachrichten mit Quellen/Datum, Telegram-Benachrichtigung nur nach Freigabe. Keine Meldung als garantierte Kaufchance. Export CSV/JSON. Mobile lesbar. Klarer PAPER ONLY-Banner.

## Phase 5: Tests und Abnahme
Tests für Signalregeln, Zeitgrenzen, fehlende Daten, Gebühren, Ausführung ohne Look-ahead, Portfolio-Buchhaltung, Risikolimits, deaktivierte Echtgeldwege, reproduzierbare Backtests. Starte App lokal und dokumentiere tatsächlichen Smoke-Test. Liefere README mit Installations-/Startbefehlen, Lockfile, .env.example ohne Schlüssel, TEST_REPORT.md, REPO_AUDIT.md, CHANGELOG.md, Kostenübersicht, offene Blocker. Bei fehlendem Netzwerk/Zugang: keine erfundenen Ergebnisse; reproduzierbaren Offline-Modus liefern. Keine Freigabe für Echtgeld durch erfolgreiche Tests.

## Updates
Lies UPDATE.md für jeden Updateauftrag. Abschlussbericht auf Deutsch: was gebaut, welche Tests tatsächlich bestanden/fehlgeschlagen, welche Repos freigegeben, welche Kosten/Blocker, wie starten. Erst Phase 0 durchführen, dann nur geprüfte Abhängigkeiten auswählen und MVP umsetzen.

## Verbindliche Ergänzungen v2
Lies PRODUCT.md, IBKR.md und ACCEPTANCE.md vor Implementierung. Bei Konflikten gelten die strengeren Sicherheitsregeln; CHF 300 ist ausschließlich virtuelles Startkapital im MVP. Kein Live-Order-Adapter und keine Echtgeld-Schlüssel. Claude Code baut die Anwendung, nicht die laufende Handelslogik. Die Anwendung arbeitet eigenständig mit deterministischen Regeln; LLM-Ausgaben bleiben unverbindliche Research-Eingaben.
