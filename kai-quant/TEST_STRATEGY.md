# Teststrategie KAI QUANT

Stand 2026-12-03, Version 0.3.0 (Gesamt-Branch-Coverage 85 %, Broker-Module 77–90 %, `ibkr_guard` 100 %). Gemessen mit `coverage` (Branch-Coverage). Das Werkzeug war nur temporär im
Scratch-Verzeichnis installiert und ist nicht Teil des Lockfiles. Log: `reports/logs/coverage.log`.

## 1. Grundsätze

- **Sicherheit vor Breite.** Jede Regel, die eine Order verhindern soll (Paper-only, Cash-Konto, Verlust- und
  Gebührenbudget, Not-Aus, IBKR-Umgebung), hat mindestens einen Test, der genau diese Regel auslöst.
  Ziel: **100 % Branch-Coverage** in `config.py`, `risk.py`, `ibkr_guard.py`.
- **Reale Daten für die Signalbasis, Fixtures nur für Szenarien.** Tagesdaten stammen aus dem
  LEAN-Sample. Synthetische Minutenpfade (Crash, Gap, Lücke) tragen `is_fixture=True` und werden in produktiven
  Ansichten abgelehnt (`check_daily` → INVALID).
- **Deterministisch und offline.** Keine Netzwerkzugriffe in Tests, keine Zufallszahlen ohne Seed, keine Uhrzeit-
  abhängigkeit (Simulationszeit statt Wanduhr).
- **Keine Tests für Trivialcode** (Dataclasses, Streamlit-Layout selbst).

## 2. Testpyramide

| Ebene | Anteil | Dateien | Laufzeit |
|---|---|---|---|
| Unit (reine Funktionen: Gebühren, Indikatoren, Gate, Kalender, Qualität, Sanitizer) | ≈ 60 % | `test_data`, `test_safety_research`, `test_coverage_gaps`, Teile `test_session_risk` | < 2 s |
| Integration (Session-Engine + SQLite-Ledger + reale LEAN-Daten, Validierung) | ≈ 30 % | `test_session_risk`, `test_strategies_validation`, `test_etf_meta` | ≈ 25 s |
| End-to-End (Dashboard über Streamlit AppTest; `start.sh --test` aus sauberer Kopie) | ≈ 10 % | `test_dashboard`, `start.sh` | ≈ 10 s |

Insgesamt 196 Tests (Stand 0.3.0): test_broker 53, test_session_risk 35, test_coverage_gaps 29, test_strategies_validation 18, test_safety_research 17,
test_data 16, test_dashboard 15, test_etf_meta 12.

## 3. Abdeckung je Bereich und Lücken

| Bereich | Testart | Ziel | Ist (vorher → jetzt) | Offene Lücke / Begründung |
|---|---|---|---|---|
| `config.py` Sicherheitsvalidierung | Unit, parametrisiert | 100 % | 84 % → **100 %** | – |
| `risk.py` Risk Gate | Unit | 100 % | 93 % → **98 %** | Z. 92 (Cash-Check nach Sizing) ist durch `cap_cash = 0.98 × settled` nicht erreichbar, bleibt als zweite Sicherung im Code |
| `ibkr_guard.py` | Unit | 100 % | 90 % → **100 %** | – |
| `market_calendar.py` (T+1, Öffnungszeiten) | Unit | 100 % | 71 % → **100 %** | – |
| `data/quality.py` | Unit | ≥ 90 % | 87 % → **94 %** | Randzweige (leeres Frame nach Fixture-Markierung) |
| `session.py` Engine | Integration | ≥ 90 % | 88 % → **92 %** | Zweige für mehrere gleichzeitige Symbole und `hold_mark_to_market` |
| `pipeline.py` | Integration | ≥ 80 % | 58 % → **74 %** | `run_validation`/`daily_session` laufen über die CLI (Subprozess, nicht gemessen) |
| `app/dashboard.py` | E2E (AppTest) | ≥ 75 % | 80 % | Upload-Dialog, Button-Callbacks mit Dateisystem |
| `__main__.py` CLI | Smoke | Exitcode 0 | 0 % in-process | wird durch `start.sh --test` und `python -m kai_quant demo` geprüft (Subprozess) |
| `repo_audit.py` | manuell / Netz | – | 20 % | braucht Netzwerk (git, PyPI); `python -m kai_quant audit` ist im TEST_REPORT dokumentiert |
| **Gesamt** | | ≥ 85 % | 82 % → **85 %** | |

## 4. Neu abgesicherte Fälle (`tests/test_coverage_gaps.py`)

| Test | Prüft |
|---|---|
| `test_config_rejects_invalid_or_unsafe_values[*]` (12) | Kapital, Dauer, Hebel > 100 %, Budgets, Stopp, End-Regel, FX, leeres Universum, Margin-Konto, Live-Modus |
| `test_build_flag_tampering_blocks_config_gate_and_ibkr` | Würde `LIVE_TRADING_ENABLED` umgestellt, blockieren Konfiguration, Kauf, Verkauf und IBKR-Guard gleichzeitig |
| `test_gate_rejects_invalid_price[*]` (4) | Preis 0, negativ, NaN, ∞ werden abgelehnt (nie mit falschen Kursen handeln) |
| `test_gate_enforces_min_order_value` | Mindestorder |
| `test_sell_blocked_when_market_closed` | Kein Verkauf ausserhalb der Handelszeit |
| `test_ibkr_guard_rejects_unknown_hostname` | Nur `localhost`/Loopback, keine fremden Hosts |
| `test_quality_flags_duplicate_or_unsorted_index` / `..._large_daily_jump` | Datenfehler werden erkannt statt verarbeitet |
| `test_market_calendar_open_hours_and_weekend_settlement` | Öffnungszeit, Wochenende, T+1 über das Wochenende |
| `test_user_csv_*` (3) + `test_csv_without_sidecar_rejected` | Eigene Daten nur mit vollständiger Herkunft; fehlerhafte Datei wird zurückgerollt |
| `test_auto_strategy_without_validation_never_trades` | Auto-Selektor wählt ohne Out-of-sample-Nachweis vor dem Stichtag nichts (kein Look-ahead) |
| `test_symbol_without_daily_data_is_logged_not_traded` | Symbol ohne Tagesdaten → Journal-Eintrag, kein Trade |

## 5. Empfohlene nächste Schritte

1. **Property-based Tests** (Hypothesis) für `risk.check_buy`: Für beliebige Preise, Budgets und Kontostände gilt
   immer: geplanter Verlust ≤ Restbudget, Kosten ≤ abgewickelte Mittel, Menge ≥ 0. Dafür braucht es eine neue
   Abhängigkeit, die zuerst durch das Repository-Gate muss.
2. **Mehrsymbol-Session** (SPY + IWM gleichzeitig) als Integrationstest, sobald `max_open_positions > 1` erlaubt wird.
3. **CI**: `./start.sh --test` als GitHub Action auf Linux, Windows und macOS (Lockfile ist universell). Erst nach
   Ihrer Freigabe, weil Actions-Minuten je nach Plan kostenpflichtig sein können.
4. **Coverage-Schwelle** in CI: Gesamt ≥ 85 %, sicherheitskritische Module 100 % (Build bricht sonst ab).

## 6. Ausführen

```bash
./start.sh --test                     # alle Tests aus sauberer Umgebung
.venv/bin/python -m pytest -q         # schnell, im bestehenden venv
.venv/bin/python -m pytest -q tests/test_coverage_gaps.py
```
