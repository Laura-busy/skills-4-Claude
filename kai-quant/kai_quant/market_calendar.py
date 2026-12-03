"""Börsenkalender (NYSE) über exchange_calendars 4.13.4 (geprüft, siehe REPO_AUDIT.md)."""
from __future__ import annotations

from functools import lru_cache

import exchange_calendars as xcals
import pandas as pd


@lru_cache(maxsize=4)
def nyse(start: str = "1995-01-01", end: str | None = None):
    # Standard-Ende von exchange_calendars ist heute+1 Jahr; für Saisonfenster des Folgejahres erweitern.
    end = end or f"{pd.Timestamp.today().year + 2}-12-31"
    return xcals.get_calendar("XNYS", start=start, end=end)


def sessions(start, end) -> pd.DatetimeIndex:
    return nyse().sessions_in_range(pd.Timestamp(start), pd.Timestamp(end))


def is_session(day) -> bool:
    return nyse().is_session(pd.Timestamp(day).normalize())


def is_open_at(ts_utc: pd.Timestamp) -> bool:
    ts = pd.Timestamp(ts_utc)
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    return bool(nyse().is_open_at_time(ts, side="left"))


def next_session(day) -> pd.Timestamp:
    """Nächster Handelstag strikt nach `day` (für T+1-Abwicklung)."""
    cal = nyse()
    d = pd.Timestamp(day).normalize()
    if cal.is_session(d):
        return cal.next_session(d)
    return cal.date_to_session(d, direction="next")


def santa_claus_window(year: int) -> list[pd.Timestamp]:
    """Letzte 5 Handelstage im Dezember `year` + erste 2 Handelstage im Januar `year+1`."""
    dec = sessions(f"{year}-12-01", f"{year}-12-31")
    jan = sessions(f"{year + 1}-01-01", f"{year + 1}-01-31")
    return list(dec[-5:]) + list(jan[:2])
