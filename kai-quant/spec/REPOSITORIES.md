# Kandidatenliste — öffentliche Quellen, keine lokale Testfreigabe
Stand 03.12.2026. Alle Kandidaten haben Status PENDING_LOCAL_VERIFICATION. Öffentliche Testdateien/Workflows sind nicht gleich nachgewiesene erfolgreiche CI. Nutzungsindikatoren sind nicht gleich Zahl aktiver Trader.

| Projekt | Rolle | Öffentlicher Beleg |
|---|---|---|
| https://github.com/QuantConnect/Lean | Alternative Engine | https://github.com/QuantConnect/Lean/blob/master/Tests/AlgorithmRunner.cs ; Anbieterplattform und ca. 22.8k Stars im Suchsnapshot |
| https://github.com/freqtrade/freqtrade | Optional Krypto | https://github.com/freqtrade/freqtrade/blob/develop/docs/strategy-101.md ; https://github.com/freqtrade/freqtrade-strategies ; Upstream-Tests und CI noch prüfen |
| https://github.com/polakowo/vectorbt | Alternative Research Engine | https://github.com/polakowo/vectorbt/actions/workflows/tests.yml ; https://github.com/polakowo/vectorbt/releases ; ca. 10k Stars im Suchsnapshot |
| https://github.com/kernc/backtesting.py | MVP-Kandidat | https://github.com/kernc/backtesting.py/blob/master/backtesting/test/_test.py ; https://github.com/kernc/backtesting.py/blob/master/CHANGELOG.md ; Downstream-Nutzung noch prüfen |
| https://github.com/alpacahq/alpaca-py | Optional offizielles SDK | https://github.com/alpacahq/alpaca-py/releases ; https://github.com/alpacahq/alpaca-py/blob/master/docs/trading.rst ; Paper-Sandbox |

Keine Repository-Quelltexte in diesem Paket; Claude Code lädt nach Audit die exakt geprüften Versionen. Lizenzbedingungen vor Nutzung/Weitergabe prüfen. Kein Signal-Repo ohne Gate zulassen.

## Ergänzungen v2 — ebenfalls PENDING_LOCAL_VERIFICATION
- https://github.com/QuantConnect/Lean.Brokerages.InteractiveBrokers — offizielle LEAN-Brokerintegration; Kompatibilität und Paper-Isolation prüfen.
- https://github.com/OpenBB-finance/OpenBB — Research und Datenadapter; Datenrechte, Kosten und Aktualität prüfen.
- https://github.com/alpacahq/alpaca-mcp-server — optionaler Forschungskandidat, nicht für Echtgeldorders.
- https://github.com/topics/stock-market sowie Topics algorithmic-trading, trading-signals, quantitative-finance, backtesting, technical-analysis, stock-analysis und paper-trading als Discovery-Quellen.
- QuantDinger, FinceptTerminal, TradingMCP, OpenStock, FinanceDatabase, OpenAlgo: reine Discovery-Kandidaten, keine Freigabe ohne identischen Gate-Prozess.
Priorität: LEAN + IBKR-Integration; OpenBB nur falls nötig. Backtesting.py/VectorBT nicht redundant installieren. Keine Stars als alleiniger Nutzungsnachweis.
