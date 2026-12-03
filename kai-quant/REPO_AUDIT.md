# Repository-Gate (Phase 0) – Stand 03.12.2026

## Methode und Grenzen dieser Prüfung

| Prüfpunkt | Wie geprüft | Ergebnis/Grenze |
|---|---|---|
| Release, Tag, Commit-SHA | `git ls-remote --tags` / `HEAD` (anonymer Git-Zugriff), Klon des exakten Tags | ✅ belegt |
| Lizenz | LICENSE-Datei im geklonten Repo (HEAD bzw. Tag), PyPI-Metadaten | ✅ belegt für alle Kandidaten der Tabelle |
| Upstream-Tests | lokal ausgeführt auf exakt dem gepinnten Tag (Logs in `reports/logs/`) | ✅ für integrierte Pakete |
| Bekannte Schwachstellen | `pip-audit 2.10.0` gegen PyPI/OSV für alle 48 gepinnten Pakete + PyPI-JSON `vulnerabilities` | ✅ 0 Funde |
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
| [ib-api-reloaded/ib_async](https://github.com/ib-api-reloaded/ib_async) | `v2.1.0` = `ab629f34…` (PyPI 2025-12-08) | BSD-2 (LICENSE geprüft) | Upstream-Tests **nicht ausgeführt**: Ausführen heruntergeladenen Codes wurde in der Build-Umgebung blockiert. Eigene 53 Tests gegen einen Nachbau der genutzten API (`tests/fake_ib.py`). Echter Test: `ibkr-check` auf Ihrem Rechner | ✅ **INTEGRIERT (optional)** nach Nutzerfreigabe 03.12.2026 | Nur in `requirements-ibkr.lock` (Hashes, pip-audit 0 Funde), wird erst mit `./start.sh --ibkr` installiert und nur in `broker/ibkr_paper.py` geladen. Abhängigkeiten `aeventkit 2.1.0` (BSD-2, `df0b9e44…`) und `nest-asyncio 1.6.0` (BSD). Verlangt `tzdata<2026` → im IBKR-Lock `tzdata 2025.3` statt `2026.6` (keine Regeländerung für New York/Zürich). **v2.2.0 und v3.0.0 (beide 02.12.2026) in Quarantäne** gemäss UPDATE.md. |
| [ibapi (PyPI)](https://pypi.org/project/ibapi/) | `9.81.1.post1` (2020) | proprietär (IB API License) | – | ❌ ABGELEHNT | Inoffizieller, veralteter PyPI-Upload. Die offizielle TWS-API ist nur über die IBKR-Webseite erhältlich (Build-Umgebung: 403). |
| [erdewit/ib_insync](https://github.com/erdewit/ib_insync) | `0.9.86` (2023) | BSD | – | ❌ ABGELEHNT (nicht gewartet) | Wird seit 2024 nicht mehr gepflegt. ib_async ist die gepflegte Fortführung. |
| [polakowo/vectorbt](https://github.com/polakowo/vectorbt) | `v1.2.2` (PyPI 2026-11-28) | **Commons Clause** + Apache-2.0 (kein Recht zum Verkauf) | nicht installiert | ❌ ABGELEHNT (redundant) | REPOSITORIES.md: nicht redundant zu backtesting.py installieren; kein nachgewiesener Zusatznutzen. |
| [freqtrade/freqtrade](https://github.com/freqtrade/freqtrade) | `2026.11` = `5defb92b…` | GPL-3.0 | nicht installiert | ❌ NICHT INTEGRIERT | Nur für Krypto vorgesehen; BTC/ETH-Daten offline nicht vorhanden. Separates Projekt empfohlen. |
| [alpacahq/alpaca-py](https://github.com/alpacahq/alpaca-py) | `v0.45.0` = `c42add7c…` | Apache-2.0 | nicht installiert | ❌ NICHT INTEGRIERT | Verfügbarkeit für Schweizer Wohnsitz unbestätigt; API-Schlüssel nötig; IBKR ist Primärbroker. |
| [alpacahq/alpaca-mcp-server](https://github.com/alpacahq/alpaca-mcp-server) | `v2.4.1` | MIT | nicht installiert | ❌ ABGELEHNT (Policy) | PRODUCT.md: keine Orderausführung über MCP. |
| [OpenBB-finance/OpenBB](https://github.com/OpenBB-finance/OpenBB) | HEAD `97d575ea…`, PyPI `openbb 5.0.0` | Apache-2.0 (LICENSE geprüft) | nicht installiert | ❌ NICHT INTEGRIERT | Daten-Provider benötigen Schlüssel/Abos; Provider-Hosts in der Umgebung blockiert. Ohne lizenzierte Quelle meldet Company Research „nicht verfügbar“, statt Werte zu erfinden. |
| [JerBouma/FinanceDatabase](https://github.com/JerBouma/FinanceDatabase) | `ddb8432236b4ca145cefd505e44fb748eefd58b5` (2026-11-29) | MIT | eigene Tests (12 + 1 UI), SHA256-Prüfung beim Laden | ✅ **NUR DATEN** (ETF-Stammdaten) | Siehe Abschnitt „GitHub-Topic stock-market“. |

## GitHub-Topic „stock-market“ (Discovery-Quelle, Gate 03.12.2026)

Quelle: https://github.com/topics/stock-market (8'714 Repos; die ersten 40 nach Sterne-Sortierung gesichtet). Stars
sind **kein** Nutzungsnachweis. Geprüft wurden die 12 Kandidaten, die für KAI QUANT fachlich überhaupt in Frage
kommen. Jeweils `git clone --no-checkout` des HEAD, Lizenzdatei, letzter Commit, Anzahl CI-Workflows und Testdateien.
CI-Ergebnis je SHA und Dependents: **UNVERIFIED** (GitHub-API blockiert).

| Repository | HEAD-SHA | Letzter Commit | Lizenz | CI-Workflows / Testdateien | Status | Begründung |
|---|---|---|---|---|---|---|
| JerBouma/FinanceDatabase | `ddb8432236b4` | 2026-11-29 | MIT | 5 / 46 | ✅ **NUR DATEN** | Einziger Kandidat mit echtem Zusatznutzen: 32'270 ETF-Stammdaten, davon 1'042 aktiv in CHF an der SIX. Genutzt wird **nur die gepinnte Datei** `compression/etfs.bz2` (SHA256 geprüft), nicht das PyPI-Paket, weil `financedatabase 2.5.2` die Daten zur Laufzeit ungepinnt vom `main`-Branch lädt und `financetoolkit` (FMP-API-Schlüssel) sowie `polars` nachzieht. Datenmängel: z. B. „Lyxor SPI“ als *Financials* kategorisiert; 23 % ohne ISIN. |
| Fincept-Corporation/FinceptTerminal | `914134de5fd2` | 2026-11-19 | AGPL-3.0 | 8 / 261 | ❌ ABGELEHNT | Komplettes Terminal; redundant zu Dashboard/Research; zusätzliche AGPL-Pflichten. |
| Open-Dev-Society/OpenStock | `bb7dd20950f8` | 2026-12-02 | AGPL-3.0 | 1 / 24 | ❌ ABGELEHNT | Web-App mit Finnhub-Schlüssel; redundant. |
| marketcalls/openalgo | `1c88438ec6f9` | 2026-12-02 | AGPL-3.0 | 2 / 738 | ❌ ABGELEHNT | Orderausführungsplattform für indische Broker; nicht IBKR/Schweiz; Ausführungspfad verboten. |
| OpenByteInc/QuantDinger | `3c8c5b22db62` | 2026-12-01 | Apache-2.0 | 8 / 476 | ❌ ABGELEHNT | Ganzes Trading-„Betriebssystem“ inkl. LLM-Agenten und Live-Ausführung; redundant und widerspricht „kein LLM ändert Parameter/Orders“. |
| atilaahmettaner/tradingmcp | `c442b0dcff62` | 2026-12-02 | MIT | 4 / 18 | ❌ ABGELEHNT (Policy) | MCP-Server; Datenquellen in der Umgebung blockiert; keine Orders über MCP. |
| Jakeschincariol/day-trader-skill | `3d0f4ef6986f` | 2026-10-20 | MIT | 0 / 54 | ❌ ABGELEHNT | Daytrading-Prompts; bei CHF 300 frisst die Mindestgebühr den Ertrag; kein CI. |
| achannarasappa/ticker | `3e659aad5595` | 2026-06-28 | GPL-3.0 | 9 / 50 | ❌ ABGELEHNT | Terminal-Kursticker (Go), Live-Kurse von Yahoo (blockiert); redundant. |
| shashankvemuri/Finance | `20799035c34d` | 2026-09-11 | MIT | 1 / 17 | ❌ ABGELEHNT | Lose Skriptsammlung ohne Versionierung. |
| xbtlin/ai-berkshire | `0086b173b9bf` | 2026-12-03 | MIT | 0 / 6 | 🔒 QUARANTÄNE | LLM-Research-Prompts; kein CI; Ausgaben wären ungeprüfte Behauptungen. Neu prüfen, wenn ein Research-LLM freigegeben ist. |
| raro42/ai-stock-checker | `5580ea21d34d` | 2026-12-03 | MIT | 0 / 182 | 🔒 QUARANTÄNE | Junges Projekt ohne CI; benötigt externe KI-/Daten-Schlüssel. |
| ValueCell-ai/valuecell | `9793e9c0563f` | 2026-02-11 | Apache-2.0 | 4 / 40 | 🔒 QUARANTÄNE | Multi-Agent-Finanzplattform; seit 10 Monaten ohne Commit; benötigt LLM-Schlüssel. |

Alle 12 sind in `repo_audit.PINNED_REPOS` erfasst und werden bei jedem `python -m kai_quant audit` auf neue
Commits/Releases geprüft. Quarantäne bedeutet: nicht installiert, kein Code übernommen.

## Interactive Brokers – Prüfergebnis

* **Offizielle IBKR-Seiten** (Gebühren, Marktdaten, Free Trial, API-Doku) waren aus der Build-Umgebung **nicht
  erreichbar** (Proxy 403). Alle Tarife im Code sind als **ANNAHMEN** aus `spec/IBKR.md` markiert.
* Architekturentscheid: IBKR bleibt Primärbroker.
* **0.3.0 (Nutzerfreigabe „Papierkonto steht bereit“, 03.12.2026):** Paper-Adapter `broker/ibkr_paper.py` mit
  `ib_async 2.1.0`. Fail-closed vor und nach dem Verbinden und vor jeder Order. Harte Schranken (USD 500 pro Order,
  ganze Stück, nur Limit- und Stopp-Orders, nur freigegebene Symbole). Heartbeat, Abgleich von Orders und Bestand,
  Duplikatschutz über `orderRef`. Anleitung: `IBKR_PAPER.md`.
* Nicht verifiziert: Verhalten gegen ein **echtes** TWS bzw. IB Gateway (aus der Build-Umgebung nicht erreichbar),
  Marktdatenberechtigung für `reqHistoricalData`, Fractional-Orders über die API (deshalb gesperrt).

## LEAN als zentrale Engine – Entscheid

LEAN wäre fachlich die stärkste Engine (inkl. IBKR-Integration). Das Gate ist aber **nicht bestanden**:
Build und Tests waren hier nicht ausführbar, und der CI-Status für den SHA war nicht abrufbar. Gemäss
CLAUDE.md („falls zu komplex oder nicht kompatibel, zunächst backtesting.py“) wurde backtesting.py
eingesetzt. Die Strategie- und Risikologik ist engine-unabhängig. Der Weg zu LEAN:
`pip install lean` (LEAN CLI, PyPI 1.0.234) + Docker lokal → Gate erneut durchführen.

## Automatischer Audit

`python -m kai_quant audit` (Code: `kai_quant/repo_audit.py`) prüft alle obigen Repos (HEAD und neuester Tag
vs. gepinnt) und alle 48 Lock-Pakete (neueste Version, bekannte Schwachstellen der gepinnten Version).
Letzter Lauf: `reports/repo_audit_2026-12-03.json`, Exit 0. Ergebnis: 52 Pakete geprüft (Basis-Lock 48 inkl. `colorama` nur Windows, plus IBKR-Lock: `ib-async`, `aeventkit`, `nest-asyncio`, `tzdata 2025.3`), 24 Repos; neue Releases bei ib_async/eventkit gemeldet (Quarantäne, kein Upgrade), **0 bekannte
Schwachstellen**, keine neuen Releases ggü. Pin, alle Repos erreichbar.
