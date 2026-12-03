# KAI QUANT – Trading-Research & Paper-Trading (PAPER ONLY)

> **Nur Simulation mit virtuellem Geld.** Keine Echtgeldorders, keine Broker-Verbindung, keine Anlageberatung,
> keine Gewinngarantie. Erfolgreiche Tests sind **keine** Freigabe für Echtgeld.

KAI QUANT analysiert Märkte automatisch, prüft Strategien auf historischen Daten (Walk-forward, Holdout,
Benchmark, Kosten), erzeugt nachvollziehbare Signale und simuliert Paper-Trading-Sessions (Standard: **CHF 300
virtuell**) mit Risikoprüfung, Positionsüberwachung, Not-Aus und Bericht.

---

## Schnellstart (einfachste Variante)

**Voraussetzung:** Python 3.12 oder neuer ([python.org/downloads](https://www.python.org/downloads/)).
Keine Konten, keine API-Schlüssel, kein Internet nach der Installation nötig.

| System | Starten |
|---|---|
| **Windows** | Ordner `kai-quant` öffnen → Doppelklick auf **`start.bat`** |
| **macOS / Linux** | Terminal im Ordner `kai-quant` → `./start.sh` |

Beim ersten Start wird alles lokal in den Unterordner `.venv` installiert (1–3 Minuten). Danach öffnet sich
das Dashboard unter **http://127.0.0.1:8501** im Browser (sonst die Adresse manuell öffnen). Beenden: Fenster
schliessen bzw. `Ctrl+C`.

Tests ausführen: `./start.sh --test` (Windows: `start.bat --test`).

### Erste Schritte im Dashboard

1. **Übersicht** – Watchlist, Kurse, Regime (Datenstand wird oben angezeigt).
2. **Backtests & Validierung** – Ergebnisse je Strategie im Vergleich zu Buy-and-hold.
3. **Paper Trading** – Startkapital (Standard CHF 300), Dauer (24h/48h/7 Tage/30 Tage/frei), Verlust- und
   Gebührenbudget, Stopp, Strategie wählen → Häkchen „Ich bestätige …“ → **Session starten**.
4. **Journal & Performance** – jeder Trade, jedes Signal, jede Ablehnung mit Grund; Export CSV/JSON.
5. **🛑 NOT-AUS** in der Seitenleiste stoppt alle Sessions sofort.

Das Dashboard ist auf dem Handy lesbar (Menü über `>>` oben links).

### Kommandozeile (optional)

```bash
.venv/bin/python -m kai_quant validate     # Walk-forward/Holdout/Saison/Stress für SPY, IWM, QQQ
.venv/bin/python -m kai_quant demo         # CHF-300/48h-Session auf echten SPY-Minutendaten
.venv/bin/python -m kai_quant session --start 2020-02-14 --days 30 --symbols SPY,IWM --strategy auto
.venv/bin/python -m kai_quant signals      # Signale aller Strategien (letzter Datenstand)
.venv/bin/python -m kai_quant health       # Datenqualität
.venv/bin/python -m kai_quant audit        # Repository-/Abhängigkeits-Audit (Internet nötig)
.venv/bin/python -m kai_quant kill         # Not-Aus setzen  (unkill = aufheben)
```
(Windows: `.venv\Scripts\python -m kai_quant …`)

---

**IBKR-Paper-Konto** (optional, Anleitung `IBKR_PAPER.md`):

```bash
./start.sh --ibkr ibkr-check --symbols IWM            # nur lesen, keine Orders
./start.sh --ibkr ibkr-paper --symbols IWM --capital 300 --hours 48 --once --confirm
```

## Was die Anwendung tut

| Modul | Umsetzung |
|---|---|
| Marktübersicht / Watchlist | Kurse, 1M/3M/12M-Rendite, Regime, Quelle je Instrument |
| Chancen-Finder (Bullish/Bearish) | deterministischer Scan (SMA50/200, Momentum, RSI, Drawdown, Volatilität); jede Aussage mit Quelle + Datum |
| Market Regime Detector | BULL / BEAR / SIDEWAYS + Volatilität |
| Strategy Selector (`auto`) | wählt nur Strategien, die in Walk-forward-Fenstern **vor** dem Stichtag positiv validiert waren; BEAR → keine Einstiege |
| Strategien (versioniert) | Trendfolge SMA, absolutes Momentum, Mean Reversion (RSI2), Donchian-Breakout/Swing, Santa-Claus-Saisonfenster |
| Signal-Center | BUY/SELL/HOLD/NO_SIGNAL mit Zeit, Quelle, Regel, Parametern, Risikohinweis, Gültigkeit |
| Validierung | backtesting.py: Ausführung zur nächsten Eröffnung, IBKR-Kostenmodell, Spread/Slippage, Walk-forward 5J/1J, 2 Jahre Holdout, Buy-and-hold-Benchmark, Stress (Kosten, Tarif, FX) |
| Risk Gate | Paper-only, Cash-Konto, kein Hebel/Short, Positionsgrösse aus Verlustbudget, Gebührenbudget, Mindestorder, Fee-Optimizer, T+1-Abwicklung, Datenqualität, Marktöffnung |
| Paper Execution & Ledger | SQLite, idempotente Orders, atomare Checkpoints (Neustart/Absturz-sicher), Stopp-Überwachung mit Gap-Logik, Verlustlimit, Pause, Not-Aus |
| Bericht | Start-/Endkapital, realisierte/unrealisierte P&L, Gebühren, FX, Benchmark, Drawdown, Trades, abgelehnte Signale + Gründe, Datenlücken, Positionen; Export JSON/CSV/Markdown |
| Research & News | ETF-Stammdaten und Suche (z. B. CHF-ETFs an der SIX, offline, ohne Kurse); externe Texte werden bereinigt und auf Manipulation geprüft und beeinflussen nie Orders; Fundamentaldaten: „nicht verfügbar“ statt erfundener Werte |
| Datenqualität | NaN, ≤0-Preise, OHLC-Konsistenz, Lücken ggü. NYSE-Kalender, Sprünge, Veraltung → NO_SIGNAL; CSV-Import nur mit Herkunftsangabe |
| Repository-Status | gepinnte Versionen/SHAs, wöchentlicher Audit ohne Auto-Upgrade |

## Daten

* **Mitgeliefert (offline):** reale historische Kurse aus dem QuantConnect-LEAN-Repository
  (Commit `bbcf0cbc6459`): SPY, IWM, QQQ, EEM täglich bis **31.03.2021**, SPY-Minutendaten 07.–11.10.2013.
  Details: [`data/lean_sample/PROVENANCE.md`](data/lean_sample/PROVENANCE.md).
* **Wichtig:** Das sind **keine aktuellen Kurse**. Die Signale zeigen den historischen Stand. Für aktuelle Daten
  eigene CSV-Dateien importieren (Dashboard → Datenqualität → CSV-Import, Herkunft ist Pflicht).
* DIA, SMH, XLK, XLY, GLD sowie BTC/ETH sind auf der Watchlist, aber ohne lokale Daten → nur per Import.
* FX: Es gibt offline keine USDCHF-Historie. CHF wird über eine **konstante Annahme (0.80, im UI änderbar)**
  umgerechnet; das Währungsrisiko wird als Stressszenario ausgewiesen.

## Wichtigste Ergebnisse (ehrlich)

* Auf SPY/IWM/QQQ schlägt **keine** Strategie Buy-and-hold bei der Nettorendite (Out-of-sample und Holdout).
  Trendfolge reduziert aber den maximalen Drawdown deutlich (SPY: −19 % statt −55 %).
* Santa-Claus-Fenster SPY 1998–2020: in 65 % der Jahre positiv, Ø netto +0.41 % pro Fenster
  (Ø brutto +0.79 %). Mindestgebühren fressen bei CHF 300 etwa die Hälfte davon.
* Mit CHF 300 und einem Verlustbudget von CHF 3 ist wirtschaftlich nur **eine Position gleichzeitig** sinnvoll.
  Ein einziger Stopp (≈ CHF −2.70 inkl. ≈ CHF 0.86 Kosten) verbraucht fast das ganze Budget.
* Vollständige Zahlen: [`TEST_REPORT.md`](TEST_REPORT.md).

## Kostenübersicht

| Posten | Kosten |
|---|---|
| KAI QUANT, Python-Pakete (Open Source) | CHF 0 |
| Mitgelieferte historische Daten | CHF 0 |
| Betrieb lokal | CHF 0 (eigener Computer) |
| IBKR-Paper-Konto (optional, `IBKR_PAPER.md`) | CHF 0 – virtuelles Geld; historische Marktdaten können eine Berechtigung erfordern (kein automatisches Abo) |
| Echtzeit-Marktdaten | **nicht genutzt** – kostenpflichtig, laut Spezifikation ggf. USD 500 Eigenkapital + Abo |
| KI-API (Claude) | **nicht genutzt** – verbrauchsabhängig |
| Cloud-Hosting | **nicht genutzt** |

Simulierte Handelskosten (IBKR Pro Tiered, **Annahmen**, nicht live verifiziert): USD 0.0035/Aktie, mind.
USD 0.35, max. 1 % des Orderwerts; Auto-FX 0.03 %; Spread 2 bp + Slippage 3 bp je Seite.
Roundtrip (Kauf + Verkauf) bei CHF 187 Orderwert: **CHF 0.86 (0.46 %)**, bei CHF 240: CHF 0.94 (0.39 %).

## Sicherheit

* `PAPER_ONLY = True`, kein Live-Order-Code im Projekt (per Test geprüft), kein Hebel, keine Shorts.
* IBKR: **nur Paper-Konto** (`kai_quant/broker/ibkr_paper.py`, Anleitung `IBKR_PAPER.md`). Akzeptiert nur localhost,
  Paper-Ports (7497/4002), Konten mit Präfix `DU`/`DF` und `KAI_IBKR_PAPER_APPROVED=yes`. Die Prüfung läuft vor und nach
  dem Verbinden und vor **jeder** Order. Harte Obergrenze USD 500 pro Order, nur ganze Stück, nur Limit- und
  Stopp-Orders, Duplikatschutz. Es gibt keinen Live-Pfad (per Strukturtest geprüft).
* Keine Schlüssel im Code; `.env.example` ohne Werte.
* LLM/Claude ist nicht Teil der Laufzeit. Alle Signale und Limits sind deterministisch.
* Stopps und Verlustlimits sind **keine Garantie**. Bei Kurslücken wird zum schlechteren Eröffnungskurs
  ausgeführt (getestet).

## Wartung, Updates, Rollback

* Wöchentlich: `python -m kai_quant audit` → `reports/repo_audit_<datum>.json` (neue Releases, bekannte
  Schwachstellen). **Keine automatischen Upgrades.**
* Update-Ablauf (siehe `spec/UPDATE.md`): neuer Git-Branch → Version in `requirements.in` ändern →
  `uv pip compile requirements.in --universal --generate-hashes --python-version 3.12 -o requirements.lock` →
  `./start.sh --test` + `python -m kai_quant validate` (Ergebnisse mit dem eingefrorenen Stand vergleichen) →
  erst nach Freigabe mergen.
* **Rollback:** `git checkout <letzter-guter-commit> -- requirements.lock`, dann Ordner `.venv` löschen und
  `./start.sh` neu starten. Die Datenbank `kai_quant.sqlite3` bleibt erhalten. Für einen vollständigen
  Rollback des Codes `git revert <commit>`.

## Projektstruktur

```
kai_quant/        Anwendung (Daten, Strategien, Validierung, Risk Gate, Session, Bericht, Audit)
app/dashboard.py  Streamlit-Dashboard
kai_quant/broker/ Broker-Schnittstelle: SimBroker (Standard), IBKRPaperBroker (nur Paper)
tests/            196 automatisierte Tests (Teststrategie: TEST_STRATEGY.md)
ARCHITECTURE.md   Architektur inkl. IBKR-Paper-Anbindung
IBKR_PAPER.md     Anleitung IBKR-Paper-Konto (ibkr-check, ibkr-paper)
requirements-ibkr.lock  optionales Lock mit ib_async 2.1.0 (Hashes)
data/lean_sample/ reale historische Daten + Herkunft + SHA256
data/financedatabase/ ETF-Stammdaten (FinanceDatabase, MIT) + Herkunft + SHA256
reports/          Validierungsergebnisse, Audit, Testlogs
spec/             ursprüngliche Projektspezifikation (CLAUDE.md, PRODUCT.md, IBKR.md, …)
TEST_REPORT.md · REPO_AUDIT.md · ACCEPTANCE_STATUS.md · CHANGELOG.md
```
