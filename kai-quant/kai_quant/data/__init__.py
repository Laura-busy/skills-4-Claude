"""Datenadapter. Jede Zeitreihe trägt Herkunft, Währung, Zeitzone und Abrufzeit in `df.attrs`."""
from .provenance import Provenance, attach_provenance, get_provenance  # noqa: F401
