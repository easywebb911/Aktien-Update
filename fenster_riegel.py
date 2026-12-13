"""Technischer Riegel der Fenster-Rollregel §7·0b (SESSION_HANDOVER §7·0b,
CLAUDE.md „Fenster-Rollregel“; Easy-Entscheid 24.11.2026, gebaut 11.12.2026).

EINE Frage, EINE Funktion: Darf ein Skript für eine Zeile Folgekurse,
Renditen oder Treffer lesen?

    folgekurse_erlaubt(einstieg, quelle=…, freeze_family=…, block_md5_geprueft=…)

Regeln, solange ``config.FENSTER_STICHTAG_1`` None ist:

* Quelle ``pool_schatten`` / ``sucher_schatten``: **nie** (bis Stichtag 1 nur
  Merkmale und Zählungen, für keinen Ticker).
* Quelle ``top10`` mit Einstieg **vor** dem Blindfenster 1 (< 24.10.2026):
  erlaubt (altes Fenster, offen).
* Quelle ``top10`` mit Einstieg **im** Blindfenster 1 (≥ 24.10.2026): nur für
  einen eingetragenen, eingefrorenen Test (``freeze_family`` in
  ``FREEZE_FAMILIEN_BLINDFENSTER_1``) UND nur, nachdem das Skript die MD5 seines
  Freeze-Blocks geprüft hat (``block_md5_geprueft=True``).
* Alles andere (unbekannte Quelle, kein Datum): nein.

Ist ``FENSTER_STICHTAG_1`` gesetzt, bricht die Funktion ab
(``RiegelNichtDefiniert``): die Regeln ab Stichtag 1 (Suchfeld 1, Blindfenster 2,
Pool-Schatten 1 offen) werden erst mit einem eigenen PR gebaut — kein stiller
Übergang.

Der Riegel ändert keine Daten und rechnet nichts. Er ersetzt die Sorgfalt nicht:
er weiß nicht, was ein Skript mit erlaubten Zeilen tut. Den Gebrauch in neuen
Dateien erzwingt ``scripts/lint_fenster_riegel.py``.
"""
from __future__ import annotations

from datetime import date, datetime

import config

BLINDFENSTER_1_AB = date(2026, 10, 24)

QUELLE_TOP10 = "top10"
QUELLE_POOL_SCHATTEN = "pool_schatten"
QUELLE_SUCHER_SCHATTEN = "sucher_schatten"
QUELLEN = frozenset({QUELLE_TOP10, QUELLE_POOL_SCHATTEN, QUELLE_SUCHER_SCHATTEN})

# Eingefrorene Tests, deren Population Einstiege im Blindfenster 1 enthält
# (SESSION_HANDOVER §5, Familien-Namen wie in eval_results.jsonl). Ein neuer
# Eintrag braucht einen Freeze-Block mit MD5-Pin im Auswertungs-Skript.
FREEZE_FAMILIEN_BLINDFENSTER_1 = frozenset({
    "paper_c_replikation",
    "paper_c_handelbar",
    "hyp_nov26_s2",
    "hi_rendite",
    "landkarte_k1k2",
    "suw",
    "exit_b1_nachfolger",
    "h5",
})


class RiegelNichtDefiniert(RuntimeError):
    """Stichtag 1 gesetzt, Regeln danach noch nicht gebaut — Abbruch."""


def _as_date(x) -> date | None:
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    return None


_UNSET = object()


def folgekurse_erlaubt(einstieg, *, quelle: str, freeze_family: str | None = None,
                       block_md5_geprueft: bool = False, stichtag_1=_UNSET) -> bool:
    """True nur, wenn Folgekurse/Renditen/Treffer dieser Zeile gelesen werden
    dürfen (Regeln im Modul-Docstring). ``stichtag_1`` überschreibt
    ``config.FENSTER_STICHTAG_1`` nur in Tests."""
    st = getattr(config, "FENSTER_STICHTAG_1", None) if stichtag_1 is _UNSET else stichtag_1
    if st is not None:
        raise RiegelNichtDefiniert(
            "FENSTER_STICHTAG_1 ist gesetzt — Regeln ab Stichtag 1 sind noch nicht "
            "gebaut (eigener PR nötig).")
    d = _as_date(einstieg)
    if d is None or quelle not in QUELLEN:
        return False
    if quelle != QUELLE_TOP10:
        return False
    if d < BLINDFENSTER_1_AB:
        return True
    return (freeze_family in FREEZE_FAMILIEN_BLINDFENSTER_1) and block_md5_geprueft is True


def anzeige_verdeckt_ab(*, stichtag_1=_UNSET) -> date | None:
    """Für ANZEIGEN (Backtest-Panel, Knaller-Label, Digest-Beispielzeilen):
    ab welchem Einstiegsdatum Top-10-Folgekurse/Renditen/Treffer verdeckt
    werden (Easy-Entscheid 13.12.2026). Keine eigene Regel — fragt
    ``folgekurse_erlaubt`` ohne Freeze-Familie (eine Anzeige ist kein
    eingefrorener Test): ist der erste Tag des Blindfensters gesperrt, liefert
    sie ``BLINDFENSTER_1_AB`` (frühere Tage sind laut ``folgekurse_erlaubt``
    offen); ist er offen, ``None`` (nichts verdecken). Ist ``FENSTER_STICHTAG_1`` gesetzt
    (``RiegelNichtDefiniert``), bleibt konservativ ``BLINDFENSTER_1_AB`` —
    die Anzeige ab Stichtag 1 wird mit den Regeln danach gebaut."""
    try:
        erster = folgekurse_erlaubt(BLINDFENSTER_1_AB, quelle=QUELLE_TOP10,
                                    stichtag_1=stichtag_1)
    except RiegelNichtDefiniert:
        return BLINDFENSTER_1_AB
    if erster:
        return None
    return BLINDFENSTER_1_AB


def anzeige_verdeckt(einstieg, *, stichtag_1=_UNSET) -> bool:
    """True, wenn eine Anzeige Folgekurse/Renditen/Treffer dieser Top-10-Zeile
    verdecken muss (Datum ≥ ``anzeige_verdeckt_ab()``). Unlesbares Datum →
    True (lieber verdecken)."""
    ab = anzeige_verdeckt_ab(stichtag_1=stichtag_1)
    if ab is None:
        return False
    d = _as_date(einstieg)
    if d is None and isinstance(einstieg, str):
        s = einstieg.strip()
        try:
            if "." in s:
                dd, mm, yy = s.split(".")
                d = date(int(yy), int(mm), int(dd))
            else:
                d = date.fromisoformat(s[:10])
        except (ValueError, TypeError):
            d = None
    if d is None:
        return True
    return d >= ab
