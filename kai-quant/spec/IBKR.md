# Interactive Brokers – Integrationsauftrag
Primärbroker für die langfristige Architektur. Zielprofil: Schweizer Privatkunde, Individual, Cash, CHF-Basiswährung, IBKR Pro Tiered als zu prüfendes Gebührenmodell. Kein echtes Konto eröffnen, finanzieren oder handeln. Kein Margin/Leverage.
Offizielle Quellen vor Implementierung erneut verifizieren:
- https://www.interactivebrokers.com/en/pricing/commissions-stocks.php
- https://www.interactivebrokers.com/en/pricing/market-data-pricing.php
- https://www.interactivebrokers.com/en/trading/free-trial.php
- https://www.interactivebrokers.com/campus/ibkr-api-page/twsapi-doc/
## Annahmen aus bisheriger Recherche (nicht als aktuelle verbindliche Tarife behandeln)
US Tiered Mindestkommission USD 0.35/Order, Schweiz CHF 1.50, Deutschland EUR 1.25; zusätzliche Drittgebühren möglich, Fractional-Regeln gesondert. Auto-FX typischerweise 0.03%, manuelles FX typischerweise mindestens USD 2. Marktdaten-Abos ggf. USD 500 Eigenkapital plus Abo, Margin/Shorts ggf. USD 2000; US-Abrechnung T+1. Reguläres Paper-Konto kann genehmigtes und finanziertes Konto voraussetzen. Prüfe konkret Schweizer Kontovertrag, Routing, Handelspapiere und aktuelle Bedingungen.
## Umsetzung
Zuerst lokaler Simulator ohne Brokerkonto. Erst danach optionaler IB Gateway/TWS Paper-Adapter, ausschließlich mit nachweislich simuliertem Konto, expliziter Freigabe und Fail-closed Prüfung der Kontoumgebung; bei unbekanntem Konto keine Orders. Keine Live-Endpunkte oder Live-Zugangsdaten. Offizielle Authentifizierung respektieren, keine Umgehung von MFA oder Wiederanmeldung. Kein öffentlich exponierter Gateway-Port. Reconnect, Heartbeat, Orderstatus, Duplikatvermeidung, Brokerabgleich und Abbruch bei Daten-/Verbindungsfehlern testen. Cloud-Betrieb erst nach Kosten-/Auth-/Sicherheitsprüfung.
## Kosten und Daten
Gebührenmodell pro Börse und Instrument, Spread, Slippage, FX, Mindestorder, Cash-Settlement, verfügbare Mittel und Börsenkalender berücksichtigen. Datenquellen auf Lizenz/API-Rechte und Echtzeit/Verzögerung prüfen. Kein Signal für kurzfristige Ausführung bei unzureichender Aktualität. Kostenpflichtige Daten oder Hosting nur nach Nutzerfreigabe. Keine Annahme, dass CHF 300 für echte Shorts oder alle Marktdaten genügt.
