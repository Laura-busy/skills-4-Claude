# Datenherkunft – ETF-Stammdaten

| Feld | Wert |
|---|---|
| Quelle | https://github.com/JerBouma/FinanceDatabase, Datei `compression/etfs.bz2` |
| Commit | `ddb8432236b4ca145cefd505e44fb748eefd58b5` (2026-11-29) |
| Bezogen | 2026-12-03 per `git clone --sparse` (anonymer Git-Zugriff) |
| Lizenz | MIT (`LICENSE-FinanceDatabase-MIT.txt`) |
| Integrität | `SHA256SUMS`; wird beim Laden automatisch geprüft |
| Inhalt | 32'270 ETF-Einträge: Name, Währung, Beschreibung, Kategorie, Anbieter, Börse, MIC, ISIN, delisted |

**Nur Stammdaten, keine Kurse.** Das Python-Paket `financedatabase` wird bewusst **nicht** installiert: Es lädt die
Daten zur Laufzeit vom `main`-Branch nach (nicht gepinnt) und zieht weitere Abhängigkeiten (u. a. `financetoolkit`,
`polars`). Hier wird nur die gepinnte Datei genutzt, offline und unverändert.

Bekannte Grenzen: Felder können veraltet oder leer sein (Beschreibung 13 %, Kategorie 18 %, ISIN 23 % fehlend).
Beschreibungen sind Fremdtext und werden vor der Anzeige mit `research.sanitize_external_text` bereinigt.
