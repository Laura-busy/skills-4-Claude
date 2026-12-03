# Datenherkunft

| Feld | Wert |
|---|---|
| Quelle | https://github.com/QuantConnect/Lean, Verzeichnis `Data/equity/usa/` |
| Commit | `bbcf0cbc645931a276c63f0833f48812c1e2e738` (2026-12-02) |
| Bezogen | 2026-12-03 per `git clone --sparse` (anonymer Git-Zugriff) |
| Lizenz | Repository Apache-2.0 (`LICENSE-LEAN-Apache-2.0.txt`); Nutzungsbedingungen von QuantConnect für Daten vor einer Weitergabe prüfen |
| Integrität | `SHA256SUMS` (prüfen im Ordner `kai-quant` mit `sha256sum -c data/lean_sample/SHA256SUMS`) |

## Inhalt

| Datei | Inhalt | Zeitraum |
|---|---|---|
| `daily/spy.zip` | SPY, täglich, unadjustiert | 1998-01-02 – 2021-03-31 |
| `daily/iwm.zip` | IWM, täglich | 2000-05-26 – 2021-03-31 |
| `daily/qqq.zip` | QQQ, täglich – **Lücke 2004-12 bis 2011-03** (Ticker QQQQ fehlt im Sample) | verwendet ab 2011-03-23 |
| `daily/eem.zip` | EEM, täglich – frühe Lücken/Faktorinkonsistenz | verwendet ab 2003-04-11 |
| `factor_files/*.csv` | Dividenden-/Split-Faktoren (LEAN-Format) | |
| `minute/spy/2013100{7..11}_trade.zip` | SPY-Minutenbars (Trade), Zeit America/New_York | 07.–11.10.2013 |

Format laut LEAN: Preise × 10'000. Tagesbar `YYYYMMDD 00:00,o,h,l,c,v`; Minutenbar `ms seit Mitternacht,o,h,l,c,v`.
Faktor-Datei: Der Faktor einer Zeile gilt für alle Handelstage ≤ Zeilendatum (z. B. durch Test
`test_split_adjustment_removes_qqq_split_jump` belegt).

Schwere Anomalien (Lücke > 5 Handelstage oder Tagessprung > 25 %) werden automatisch erkannt. Verwendet wird
nur der letzte saubere Abschnitt (`kai_quant/data/quality.py::usable_segment`). Daten werden nie interpoliert
oder verändert.
