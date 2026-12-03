# Abnahmecheckliste
- [ ] Repositories: reale Nutzungsnachweise, exakter SHA, CI, lokale Tests, Lizenz, Security, gepinnte Versionen; sonst nicht integrieren.
- [ ] Offline-Demo startet ohne Secrets oder kostenpflichtige Dienste.
- [ ] Session CHF 300 / 48h vollständig simulierbar (mit dokumentierten historischen Daten oder expliziten Fixtures).
- [ ] Bullish/Bearish Research mit Quellen und Datenqualität; keine erfundenen Fakten.
- [ ] Out-of-sample, Walk-forward, Gebühren, FX und Benchmark dokumentiert.
- [ ] Cash-Settlement, Mindestorder, fehlende/veraltete Daten, Marktschluss und Zeitlimit getestet.
- [ ] Risk Gate blockiert unzulässige Orders; Verlustlimit ist keine Garantie gegen Gaps; Not-Aus getestet.
- [ ] Keine Echtgeldwege; Tests für falsche Kontoumgebung, doppelte Orders, Neustart und Verbindungsabbruch.
- [ ] Report, Export, mobile UI, verständliche Startanleitung, Kostenübersicht.
- [ ] TEST_REPORT.md mit tatsächlichen Befehlen, Exitcodes, Fehlern und verbleibenden Blockern.
- [ ] REPO_AUDIT.md, CHANGELOG.md, Lockfile, .env.example, Rollback-Anleitung.
Kein Punkt gilt allein aufgrund einer Beschreibung als bestanden. Keine Profitabilitäts- oder Live-Freigabe ableiten.
