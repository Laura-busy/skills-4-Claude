# Repository-Gate (Phase 0) – Stand 03.12.2026

## Methode und Grenzen dieser Prüfung

| Prüfpunkt | Wie geprüft | Ergebnis/Grenze |
|---|---|---|
| Release, Tag, Commit-SHA | `git ls-remote --tags` / `HEAD` (anonymer Git-Zugriff), Klon des exakten Tags | ✅ belegt |
| Lizenz | LICENSE-Datei im geklonten Repo (HEAD bzw. Tag), PyPI-Metadaten | ✅ belegt für alle Kandidaten der Tabelle |
| Upstream-Tests | lokal ausgeführt auf exakt dem gepinnten Tag (Logs in `reports/logs/`) | ✅ für integrierte Pakete |
| Bekannte Schwachstellen | `pip-audit 2.10.0` gegen PyPI/OSV für alle 47 gepinnten Pakete + PyPI-JSON `vulnerabilities` | ✅ 0 Funde |
| Archiviert?, CI-Status für exakten Commit, Security Advisories, Dependents („Used by“) | GitHub-API/Web | ❌ **in der Build-Umgebung blockiert** (api.github.com/github.com-Web: HTTP 403 durch Proxy). Daher **UNVERIFIED**. Ersatzweise wurden die Upstream-Tests lokal ausgeführt; das ist stärker als ein CI-Badge, ersetzt aber keinen Nutzungsnachweis. |
| Aktivität | PyPI-Upload-Datum und Release-Anzahl | ✅ belegt |

Stars wurden nicht als Nutzungsnachweis verwendet.

## Ergebnis je Kandidat

| Repository | Gepinnt | Lizenz | Lokale Tests | Status | Begründung |
|---|---|---|---|---|---|
| [kernc/backtesting.py](https://github.com/kernc/backtesting.py) | Tag `0.6.6` = `9c2b8e1c99f3a860883222ba8d6d5b5cac3a932d`; PyPI `backtesting==0.6.6` (Upload 2026-07-22, 27 Releases) | **AGPL-3.0** | `python -m backtesting.test` wie in upstream CI (Extras `[test]`): **80 Tests, OK, Exit 0**. Ohne Test-Extras: 4 Errors (fehlendes optionales Paket `sambo` und README nicht im Wheel), keine Fehler in der Kernlogik | ✅ **INTEGRIERT** (Backtest-Engine) | Von CLAUDE.md als schlanke Alternative zu LEAN vorgesehen; Upstream-Suite lokal grün. PyPI-Quellcode entspricht dem Git-Tag bis auf eine Doku-Zeile (`__pdoc__`). **AGPL: bei privater lokaler Nutzung unkritisch; bei Weitergabe oder öffentlichem Hosting gelten Offenlegungspflichten.** Nutzungsnachweis (Dependents): UNVERIFIED (API blockiert). |
| [gerrymanoim/exchange_calendars](https://github.com/gerrymanoim/exchange_calendars) | Tag `4.13.4` = `eb6e13dbd430ab3dfc9770d19a419defa99b626f`; PyPI 2026-11-29, 50 Releases | Apache-2.0 | `tests/test_xnys_calendar.py`: **145 passed, Exit 0** | ✅ **INTEGRIERT** (NYSE-Kalender, T+1, Saisonfenster) | Ersetzt eine fehleranfällige Eigenentwicklung des Börsenkalenders. |
| [streamlit](https://pypi.org/project/streamlit/) | `1.68.0` (PyPI 2026-12-01) | Apache-2.0 | Upstream-Suite nicht ausgeführt (sehr gross); eigene UI-Tests (14) mit `streamlit.testing` + echter Serverstart + Browser-Screenshots | ✅ **INTEGRIERT** (UI) | Von CLAUDE.md vorgeschlagen; pip-audit 0 Funde. |
| pandas 3.1.2 / numpy 2.5.5 | PyPI | BSD-3 | indirekt über 100 Projekttests | ✅ INTEGRIERT | Basisbibliotheken |
| [QuantConnect/Lean](https://github.com/QuantConnect/Lean) | `bbcf0cbc645931a276c63f0833f48812c1e2e738` (2026-12-02), Apache-2.0 | Apache-2.0 | **nicht ausführbar**: Build benötigt .NET-SDK bzw. Docker-Image `quantconnect/lean`. Beide Quellen (builds.dotnet.microsoft.com, Docker Hub) sind in der Umgebung blockiert (HTTP 403) | ⚠️ **NUR DATEN** | Upstream-CI (`gh-actions.yml`) läuft auf einem self-hosted Runner mit Docker-Image; Ergebnis für diesen SHA nicht abrufbar (UNVERIFIED). Als zentrale Engine **nicht integriert** (Gate nicht bestanden: keine lokale Ausführung möglich). Genutzt werden nur die im Repo enthaltenen **historischen Beispieldaten** (siehe `data/lean_sample/PROVENANCE.md`). |
| [QuantConnect/Lean.Brokerages.InteractiveBrokers](https://github.com/QuantConnect/Lean.Brokerages.InteractiveBrokers) | HEAD `dd2e240b29b100b544129fd9dbc8d54d0c761019` | Apache-2.0 | nicht ausführbar (benötigt LEAN + .NET + IB Gateway) | ❌ NICHT INTEGRIERT | Abhängig von LEAN; Broker-Adapter ist im MVP ohnehin verboten. |
| [ib-api-reloaded/ib_async](https://github.com/ib-api-reloaded/ib_async) | `v3.0.0` = `519102de…` (PyPI 2026-12-02) | BSD-2 | nicht installiert | ❌ NICHT INTEGRIERT | Kandidat für einen späteren, separat freizugebenden IBKR-Paper-Adapter. Release ist 1 Tag alt → Quarantäne bis Bewährung. |
| [polakowo/vectorbt](https://github.com/polakowo/vectorbt) | `v1.2.2` (PyPI 2026-11-28) | **Commons Clause** + Apache-2.0 (kein Recht zum Verkauf) | nicht installiert | ❌ ABGELEHNT (redundant) | REPOSITORIES.md: nicht redundant zu backtesting.py installieren; kein nachgewiesener Zusatznutzen. |
| [freqtrade/freqtrade](https://github.com/freqtrade/freqtrade) | `2026.11` = `5defb92b…` | GPL-3.0 | nicht installiert | ❌ NICHT INTEGRIERT | Nur für Krypto vorgesehen; BTC/ETH-Daten offline nicht vorhanden. Separates Projekt empfohlen. |
| [alpacahq/alpaca-py](https://github.com/alpacahq/alpaca-py) | `v0.45.0` = `c42add7c…` | Apache-2.0 | nicht installiert | ❌ NICHT INTEGRIERT | Verfügbarkeit für Schweizer Wohnsitz unbestätigt; API-Schlüssel nötig; IBKR ist Primärbroker. |
| [alpacahq/alpaca-mcp-server](https://github.com/alpacahq/alpaca-mcp-server) | `v2.4.1` | MIT | nicht installiert | ❌ ABGELEHNT (Policy) | PRODUCT.md: keine Orderausführung über MCP. |
| [OpenBB-finance/OpenBB](https://github.com/OpenBB-finance/OpenBB) | HEAD `97d575ea…`, PyPI `openbb 5.0.0` | Apache-2.0 (LICENSE geprüft) | nicht installiert | ❌ NICHT INTEGRIERT | Daten-Provider benötigen Schlüssel/Abos; Provider-Hosts in der Umgebung blockiert. Ohne lizenzierte Quelle meldet Company Research „nicht verfügbar“, statt Werte zu erfinden. |
| QuantDinger, FinceptTerminal, TradingMCP, OpenStock, FinanceDatabase, OpenAlgo, Topic-Listen | – | – | – | 🔒 QUARANTÄNE | Nur Discovery, nicht geprüft. |

## Interactive Brokers – Prüfergebnis

* **Offizielle IBKR-Seiten** (Gebühren, Marktdaten, Free Trial, API-Doku) waren aus der Build-Umgebung **nicht
  erreichbar** (Proxy 403). Alle Tarife im Code sind als **ANNAHMEN** aus `spec/IBKR.md` markiert.
* Architekturentscheid: IBKR bleibt Primärbroker. Der MVP enthält nur `ibkr_guard.py` (fail-closed
  Paper-Prüfung, 12 Tests), **keinen** Order-Adapter.
* Voraussetzungen für einen späteren Paper-Adapter (separate Freigabe): IBKR-Konto mit Paper-Zugang (laut
  Recherche ggf. finanziertes Konto nötig), IB Gateway lokal auf 127.0.0.1:4002, Paket `ib_async` durch
  dasselbe Gate, Tests für Reconnect, Heartbeat, Orderstatus und Brokerabgleich.

## LEAN als zentrale Engine – Entscheid

LEAN wäre fachlich die stärkste Engine (inkl. IBKR-Integration). Das Gate ist aber **nicht bestanden**:
Build und Tests waren hier nicht ausführbar, und der CI-Status für den SHA war nicht abrufbar. Gemäss
CLAUDE.md („falls zu komplex oder nicht kompatibel, zunächst backtesting.py“) wurde backtesting.py
eingesetzt. Die Strategie- und Risikologik ist engine-unabhängig. Der Weg zu LEAN:
`pip install lean` (LEAN CLI, PyPI 1.0.234) + Docker lokal → Gate erneut durchführen.

## Automatischer Audit

`python -m kai_quant audit` (Code: `kai_quant/repo_audit.py`) prüft alle obigen Repos (HEAD und neuester Tag
vs. gepinnt) und alle 47 Lock-Pakete (neueste Version, bekannte Schwachstellen der gepinnten Version).
Letzter Lauf: `reports/repo_audit_2026-12-03.json`, Exit 0. Ergebnis: 47 Pakete geprüft, **0 bekannte
Schwachstellen**, keine neuen Releases ggü. Pin, alle Repos erreichbar.
