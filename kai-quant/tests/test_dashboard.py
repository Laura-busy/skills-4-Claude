"""Smoke-Tests des Dashboards mit streamlit.testing (rendert jede Seite ohne Browser)."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app" / "dashboard.py")
PAGES = ["Übersicht", "Chancen-Finder", "Signal-Center", "Saison-Scanner", "Backtests & Validierung",
         "Paper Trading", "Journal & Performance", "Risiko & Kosten", "Research & News",
         "Datenqualität", "Repository-Status"]


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("KAI_QUANT_DB", str(tmp_path / "ui.sqlite3"))
    import kai_quant.config as C
    monkeypatch.setattr(C, "DB_PATH", tmp_path / "ui.sqlite3")
    monkeypatch.setattr(C, "PROJECT_ROOT", tmp_path)          # Not-Aus-Datei im Testordner
    import kai_quant.pipeline as P
    monkeypatch.setattr(P, "REPORT_DIR", tmp_path / "reports")
    return AppTest.from_file(APP, default_timeout=120)


def submit(at):
    [b for b in at.button if b.label == "Session starten"][0].click().run()


def test_global_kill_switch_button(app, tmp_path):
    at = app.run()
    [b for b in at.sidebar.button if "NOT-AUS" in b.label][0].click().run()
    assert (tmp_path / "KILL_SWITCH").exists()
    at.sidebar.radio[0].set_value("Paper Trading").run()
    at.checkbox[0].check()
    submit(at)
    assert any("Not-Aus aktiv" in e.value for e in at.error)


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders(app, page):
    at = app.run()
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, [e.value for e in at.exception]
    assert "PAPER ONLY" in at.markdown[0].value


def test_paper_session_via_ui(app):
    at = app.run()
    at.sidebar.radio[0].set_value("Paper Trading").run()
    at.checkbox[0].check()
    submit(at)
    assert not at.exception, [e.value for e in at.exception]
    heads = [s.value for s in at.subheader]
    assert any("Ergebnis S-" in h for h in heads), heads


def test_paper_session_requires_confirmation(app):
    at = app.run()
    at.sidebar.radio[0].set_value("Paper Trading").run()
    submit(at)
    assert any("bestätigen" in e.value for e in at.error)


def test_research_page_shows_chf_etfs(app):
    at = app.run()
    at.sidebar.radio[0].set_value("Research & News").run()
    assert not at.exception
    df = at.dataframe[0].value
    assert len(df) > 0 and set(df["currency"]) == {"CHF"} and set(df["exchange"]) == {"EBS"}
    [t for t in at.text_input if t.label.startswith("Suche")][0].input("SMI").run()
    assert "CSSMI.SW" in set(at.dataframe[0].value["symbol"])
