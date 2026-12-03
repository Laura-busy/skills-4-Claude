"""Automatisierter Repository- und Dependency-Audit (wöchentlich ausführbar).

Prüft – ohne etwas zu installieren oder zu aktualisieren:
  * GitHub (anonymer git-Zugriff): HEAD und neuester Tag je Kandidat, Vergleich mit gepinntem SHA
  * PyPI: neueste Version, Upload-Datum, bekannte Schwachstellen (PyPI-JSON "vulnerabilities", OSV-basiert)
    für jede gepinnte Version aus requirements.lock
Ergebnis: reports/repo_audit_<datum>.json. Upgrades erfolgen NIE automatisch (siehe UPDATE.md).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.request
from datetime import date
from pathlib import Path

from .config import PROJECT_ROOT, REPORT_DIR

# Freigegebene/geprüfte Stände (Stand 03.12.2026, siehe REPO_AUDIT.md)
PINNED_REPOS = {
    "kernc/backtesting.py": {"tag": "0.6.6", "sha": "9c2b8e1c99f3a860883222ba8d6d5b5cac3a932d", "status": "INTEGRATED"},
    "gerrymanoim/exchange_calendars": {"tag": "4.13.4", "sha": "eb6e13dbd430ab3dfc9770d19a419defa99b626f", "status": "INTEGRATED"},
    "QuantConnect/Lean": {"tag": None, "sha": "bbcf0cbc645931a276c63f0833f48812c1e2e738", "status": "DATA_ONLY"},
    "QuantConnect/Lean.Brokerages.InteractiveBrokers": {"tag": None, "sha": "dd2e240b29b100b544129fd9dbc8d54d0c761019", "status": "NOT_INTEGRATED"},
    "ib-api-reloaded/ib_async": {"tag": "v3.0.0", "sha": "519102de05b6180d19baecbefa8bd317c53bccb5", "status": "NOT_INTEGRATED"},
    "polakowo/vectorbt": {"tag": "v1.2.2", "sha": "16eae937db92ce990db544af5ac9434b1b1f4226", "status": "REJECTED_REDUNDANT"},
    "freqtrade/freqtrade": {"tag": "2026.11", "sha": "5defb92b6064de80c19c197f7d7668015118f4ba", "status": "NOT_INTEGRATED"},
    "alpacahq/alpaca-py": {"tag": "v0.45.0", "sha": "c42add7c0a7026e2ead3ed64e76f4def2b99fda4", "status": "NOT_INTEGRATED"},
    "alpacahq/alpaca-mcp-server": {"tag": "v2.4.1", "sha": None, "status": "REJECTED_POLICY"},
    "OpenBB-finance/OpenBB": {"tag": None, "sha": "97d575ea360144bafb71e986040f27f9df5d6cef", "status": "NOT_INTEGRATED"},
}


def _git_refs(repo: str, timeout: int = 60) -> dict:
    try:
        out = subprocess.run(["git", "ls-remote", "--tags", "--refs", f"https://github.com/{repo}"],
                             capture_output=True, text=True, timeout=timeout, check=True).stdout
        head = subprocess.run(["git", "ls-remote", f"https://github.com/{repo}", "HEAD"],
                              capture_output=True, text=True, timeout=timeout, check=True).stdout.split()[0]
    except Exception as e:  # Netzwerk nicht verfügbar -> ehrlich melden
        return {"error": f"{type(e).__name__}: {e}"}
    tags = {}
    for line in out.splitlines():
        sha, ref = line.split("\t")
        tags[ref.replace("refs/tags/", "")] = sha
    def vkey(t):
        return [int(x) if x.isdigit() else x for x in re.split(r"[.\-]", t.lstrip("v"))]
    semver = [t for t in tags if re.match(r"^v?\d+(\.\d+)+$", t)]
    latest = sorted(semver, key=vkey)[-1] if semver else None
    return {"head": head, "latest_tag": latest, "latest_tag_sha": tags.get(latest) if latest else None}


def _pypi(name: str, version: str | None = None, timeout: int = 20) -> dict:
    url = f"https://pypi.org/pypi/{name}/{version}/json" if version else f"https://pypi.org/pypi/{name}/json"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            d = json.load(r)
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
    info = d["info"]
    files = d.get("urls") or []
    return {"version": info["version"], "uploaded": files[0]["upload_time"] if files else None,
            "vulnerabilities": [{"id": v.get("id"), "aliases": v.get("aliases"), "fixed_in": v.get("fixed_in")}
                                for v in d.get("vulnerabilities", [])]}


def read_lock(path: Path = PROJECT_ROOT / "requirements.lock") -> dict[str, str]:
    pins = {}
    if not path.exists():
        return pins
    for line in path.read_text().splitlines():
        m = re.match(r"^([A-Za-z0-9_.\-]+)==([^\s;\\]+)", line.strip())
        if m:
            pins[m.group(1).lower()] = m.group(2)
    return pins


def run(check_all_lock: bool = True) -> dict:
    report = {"date": str(date.today()), "repos": {}, "packages": {}, "policy": "Keine automatischen Upgrades. "
              "Neue Versionen erst nach separatem Branch, Tests und Nutzerfreigabe (UPDATE.md)."}
    for repo, pin in PINNED_REPOS.items():
        refs = _git_refs(repo)
        changed = None
        if "error" not in refs:
            changed = (pin["tag"] is not None and refs["latest_tag"] not in (None, pin["tag"]))
        report["repos"][repo] = {"pinned": pin, "remote": refs, "new_release_available": changed}
    pins = read_lock()
    names = pins if check_all_lock else {k: pins[k] for k in ("backtesting", "exchange-calendars", "streamlit") if k in pins}
    for name, ver in sorted(names.items()):
        pinned = _pypi(name, ver)
        latest = _pypi(name)
        report["packages"][name] = {"pinned": ver, "latest": latest.get("version"),
                                    "latest_uploaded": latest.get("uploaded"),
                                    "vulnerabilities_in_pinned": pinned.get("vulnerabilities"),
                                    "error": pinned.get("error") or latest.get("error")}
    vulns = {k: v["vulnerabilities_in_pinned"] for k, v in report["packages"].items() if v["vulnerabilities_in_pinned"]}
    report["summary"] = {"packages_checked": len(report["packages"]), "packages_with_known_vulns": vulns,
                         "repos_with_new_release": [r for r, v in report["repos"].items() if v["new_release_available"]],
                         "repos_unreachable": [r for r, v in report["repos"].items() if "error" in v["remote"]]}
    return report


def main() -> int:
    rep = run()
    REPORT_DIR.mkdir(exist_ok=True)
    out = REPORT_DIR / f"repo_audit_{rep['date']}.json"
    out.write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(json.dumps(rep["summary"], indent=2))
    print(f"Bericht: {out}")
    return 1 if rep["summary"]["packages_with_known_vulns"] else 0


if __name__ == "__main__":
    sys.exit(main())
