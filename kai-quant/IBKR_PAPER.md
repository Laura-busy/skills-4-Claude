# IBKR-Paper-Anbindung – Anleitung

**Nur Paper-Konto. Virtuelles Geld. Kein Echtgeld.** KAI QUANT verbindet sich ausschliesslich mit einem
IBKR-**Paper**-Konto (Kontonummer beginnt mit `DU` oder `DF`). Das passiert über TWS oder IB Gateway auf **Ihrem eigenen**
Rechner. Ein Live-Konto, ein Live-Port (7496/4001) oder ein fremder Rechner wird immer abgelehnt.

> **Stand:** Der Adapter ist mit 53 Tests gegen einen nachgebauten IB-Client geprüft. Gegen ein **echtes** TWS konnte er
> aus der Build-Umgebung noch nicht getestet werden (kein Zugang zu Ihrem Rechner). Der erste echte Test ist
> Schritt 3 unten (`ibkr-check`, nur lesend).

## 1. Voraussetzungen

1. Ein IBKR-Paper-Konto (Login in TWS oder IB Gateway mit dem **Paper**-Benutzer).
2. TWS oder IB Gateway läuft auf **demselben** Computer wie KAI QUANT und ist im Paper-Modus angemeldet.
3. API-Einstellungen in TWS (*Global Configuration → API → Settings*) bzw. im Gateway:
   - „Enable ActiveX and Socket Clients“ einschalten
   - Socket-Port **7497** (TWS Paper) oder **4002** (IB Gateway Paper)
   - „Allow connections from localhost only“ einschalten. Den Port **nie** im Router oder in der Firewall freigeben.
   - „Read-Only API“ darf für Schritt 3 eingeschaltet bleiben. Für Schritt 4 ausschalten, sonst lehnt TWS die Orders ab.
4. Python 3.12 oder neuer (wie bei der normalen Installation).

## 2. Einstellungen (einmalig)

Legen Sie im Ordner `kai-quant` eine Datei `.env` an. Sie wird **nicht** in Git gespeichert. Vorlage: `.env.example`.

```
KAI_IBKR_PAPER_APPROVED=yes
KAI_IBKR_ACCOUNT=DU1234567        # Ihre Paper-Kontonummer
KAI_IBKR_PORT=7497                # 4002 bei IB Gateway
```

Ein Passwort oder einen API-Schlüssel braucht es nicht, der Login bleibt in TWS.

## 3. Verbindung prüfen (nur lesen, sendet keine Order)

```bash
./start.sh --ibkr ibkr-check --symbols IWM          # Windows: start.bat --ibkr ibkr-check --symbols IWM
```

Beim ersten Aufruf wird das Zusatzpaket `ib_async 2.1.0` installiert, lokal im Ordner `.venv`, mit Prüfsummen
aus `requirements-ibkr.lock`. Die Verbindung ist **schreibgeschützt**.

Erwartete Ausgabe (Beispiel):

```json
{ "paper_check": "OK", "konten": ["DU1234567"], "server_zeit": "...",
  "bestand_universum": {"IWM": 0.0}, "fremde_positionen_im_universum": {},
  "daten": {"IWM": {"bars": 21, "letzter_bar": "...", "status": "OK", "quelle": "IBKR TWS API reqHistoricalData ..."}},
  "harte_order_obergrenze_usd": 500.0 }
```

| Meldung | Bedeutung | Was tun |
|---|---|---|
| `Keine Nutzerfreigabe` | `KAI_IBKR_PAPER_APPROVED=yes` fehlt | `.env` prüfen |
| `Port … ist ein Live-Port` / `unbekannt` | falscher Port | 7497 (TWS Paper) oder 4002 (Gateway Paper) |
| `Konto … nicht als Paper-Konto erkennbar` / `Nicht-Paper-Konto` | Live-Login oder falsche Nummer | in TWS mit dem **Paper**-Benutzer anmelden |
| `Keine Verbindung zu TWS/Gateway` | TWS läuft nicht oder die API ist aus | Punkt 1.3 prüfen |
| `daten: NICHT VERFÜGBAR` | keine Marktdatenberechtigung für historische Daten | ohne Daten **keine Orders**. Ein Marktdaten-Abo kostet Geld und nur Sie entscheiden darüber |
| `fremde_positionen_im_universum` nicht leer | Das Paper-Konto hält das Symbol schon | anderes Symbol wählen oder Position im Paper-Konto schliessen |

## 4. Paper-Session starten

Erst **ein** Zyklus zum Ausprobieren:

```bash
./start.sh --ibkr ibkr-paper --symbols IWM --capital 300 --hours 48 --strategy trend_sma --once --confirm
```

Danach ohne `--once`: KAI QUANT prüft dann alle 5 Minuten (`--interval`). Beenden mit Ctrl+C. Fortsetzen mit
`--resume <Session-ID>` (die ID steht in der Ausgabe).

### Was in einem Zyklus passiert

1. **Not-Aus und Pause** prüfen (Dashboard oder `python -m kai_quant kill`).
2. **Heartbeat** zu TWS. Ohne Antwort: Status `HALTED_CONNECTION`, keine Orders.
3. **Abgleich:** offene Orders, Schutzstopps und Bestand beim Broker gegen das KAI-QUANT-Ledger. Bei jeder Abweichung
   `HALTED_RECONCILE`, keine Orders.
4. Nur während der regulären US-Handelszeit, **einmal pro Handelstag** und Symbol:
   - Tagesdaten von IBKR laden. Der unvollständige Tagesbar von heute wird verworfen. Der letzte Bar muss der
     Vortag sein, sonst keine Order.
   - Signal der gewählten Strategie auf Basis des Vortagesschlusses.
   - Das **Risk Gate** rechnet mit Ihrem virtuellen Kapital (CHF 300), Verlustbudget, Gebührenbudget und T+1.
   - **Limit-Order** (DAY) maximal 0.5 % über dem Vortagesschluss. Steigt der Kurs stärker, wird nichts gekauft.
   - Nach dem Kauf liegt ein **Schutzstopp** (GTC) direkt bei IBKR. Er greift auch, wenn KAI QUANT nicht läuft.
5. Verlustlimit, Zeitlimit oder Not-Aus: Schutzstopp stornieren, Position verkaufen, Session beenden.

### Feste Schranken im Adapter

Diese Schranken gelten zusätzlich zum Risk Gate und lassen sich nicht über Einstellungen ändern.

- nur Paper-Konten, nur localhost, nur Ports 7497 und 4002, Prüfung vor **jeder** Order
- höchstens **USD 500** pro Order
- nur ganze Stück
- nur Symbole, die Sie mit `--symbols` freigegeben haben
- nur Limit- und Stopp-Orders, keine Market-Orders, kein Handel ausserhalb der regulären Handelszeit
- dieselbe Order (gleiche `orderRef`) wird nie doppelt gesendet

**Hinweis zur Symbolwahl:** Mit CHF 300 und ganzen Stück sind teure ETFs (z. B. SPY) zu gross für das Verlustbudget.
Das Risk Gate lehnt sie mit „Positionsgrösse 0“ ab. IWM ist im Beispiel nur gewählt, weil ein Stück ins Budget passt.
Das ist **keine Anlageempfehlung**.

## 5. Status und was zu tun ist

| Status | Bedeutung | Ihre Aktion |
|---|---|---|
| `RUNNING` | läuft | – |
| `PAUSED` | Pause, Schutzstopps bleiben aktiv | Dashboard: fortsetzen |
| `HALTED_CONNECTION` | TWS nicht erreichbar | TWS prüfen, `--resume <ID>` |
| `HALTED_RECONCILE` | Order unklar oder Bestand weicht ab | Paper-Konto in TWS ansehen. Session bleibt gestoppt, neue Session starten, wenn alles klar ist |
| `HALTED_BROKER_GUARD` | Paper-Prüfung während der Session fehlgeschlagen (z. B. anderer Login) | TWS-Login prüfen |
| `HALTED_RISK` | Schutzstopp liess sich nicht platzieren, Position wird geschlossen | Journal ansehen |
| `HALTED_LOSS_LIMIT` | Verlustbudget erreicht | Session ist beendet |
| `HALTED_EMERGENCY_DONE` | Not-Aus ausgeführt, alles geschlossen | `python -m kai_quant unkill` vor einer neuen Session |
| `EXPIRED` | Zeitlimit erreicht, Positionen geschlossen | Bericht im Dashboard unter „Journal & Performance“ |

Alle Orders, Ausführungen, Signale und Gründe sehen Sie im Dashboard unter **Journal & Performance**.

## 6. Kosten

Ein Paper-Konto kostet nichts, und die Orders sind virtuell. Die angezeigten Gebühren sind Werte von IBKR bzw. Annahmen.
Historische Marktdaten können je nach Konto eine Berechtigung voraussetzen. Ein Abo wird **nicht** automatisch
abgeschlossen.
