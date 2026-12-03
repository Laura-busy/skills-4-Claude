# Produktanforderungen v2
## Nutzerablauf
Session erstellen: virtuelles Kapital (Standard CHF 300), Zeitraum 24h/48h/7 Tage oder frei, Marktuniversum, Verlustbudget, maximale Positionsgröße und Gebührenbudget. Beispielverlustlimit CHF 3 pro Session ist ein Testparameter, keine Empfehlung; Nutzer bestätigt Parameter. Kein Zwang zu Trades. Start, Pause, Stop, Bericht. Zeitablauf: keine neuen Positionen; verbleibende Positionen nach vorab definierter Simulationsregel behandeln, geschlossene Märkte und fehlende Quotes sichtbar machen.
## Module
Market Overview, Bullish/Bearish Scanner, Company Research (Umsatz, Gewinne, Schulden, Prognosen), Macro Research, News Intelligence, Technical Analysis, Strategy Selector, Capital Manager, Fee Optimizer, Market Regime Detector, Portfolio Manager, Risk Manager, Journal, Performance, Data Health, Repository Status. Quellen und Zeitstempel pro Aussage. Marktuniversum nach Liquidität, Handelsberechtigung, Mindestorder und Datenqualität filtern.
## Strategien
Trendfolge, Momentum, Swing, Mean Reversion, Breakout, saisonale Hypothesen, News/Event, langfristiges Portfolio. Intraday nur bei geeigneten Daten und Kosten. Pairs/Shorts separat simulieren; keine Hebelprodukte. Fallende Märkte analysieren ohne Pflicht zur Short-Position. Jede Strategie besitzt versionierte Regeln, Benchmark, zeitlich getrennte Validierung und Kostenmodell. Kein LLM darf selbständig Code, Parameter oder Risikolimits im laufenden Prozess ändern.
## Betriebsmodi
Research (keine Orders), manuelle Prüfung hypothetischer Signale, lokaler Paper-Autopilot und optional IBKR-Paper-Adapter erst nach Isolationstest und Nutzerfreigabe. Kein Echtgeldmodus im MVP. Keine Orderausführung über Browserautomation oder MCP.
## Architektur
Dashboard -> Session Controller -> Datenadapter/Research -> deterministische Signalengine -> Risk Gate -> Paper Execution -> Portfolio Ledger -> Report. SQLite als Start, dauerhafte Speicherung, idempotente simulierte Orders, UTC intern, Europe/Zurich Anzeige. API-Adapter unabhängig vom UI; getrennte Prozesse für Scheduler und UI nur bei Bedarf. LLM optional und kostenbegrenzt. Externe Texte als untrusted data, keine Toolbefehle daraus übernehmen.
## Bericht
Start-/Endkapital, realisierte/unrealisierte P&L, Gebühren, FX, Benchmark, Drawdown, Trades, abgelehnte Signale und Gründe, Datenlücken, Positionsstatus. Fiktive Daten ausschließlich als Testfixture kennzeichnen.
