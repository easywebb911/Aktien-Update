#!/usr/bin/env python3
"""Frühausstieg des Tageslaufs bei Doppellauf (Easy-Entscheid 17.12.2026).

Anlass: Holt der Nachhol-Wächter einen fehlenden Postclose nach und startet
GitHub den verspäteten Zeitplan-Lauf (``37 21 * * 1-5``) später doch noch,
läuft für denselben Berichtstag D ein zweiter Postclose. Der Tagesschutz
(08.12.2026) hält Backtest und ``suw_daily`` sauber; trotzdem kostet der
zweite Lauf einen Haiku-Durchgang, kann in ``options_chain_raw.jsonl`` Zeilen
einer abweichenden Top-10 anhängen (07.12.2026: FUBO) und überschreibt die
Anzeige.

Regel (``decide``, pure) — aussteigen NUR wenn ALLES zutrifft:
  1. Auslöser ist der Zeitplan (``schedule``). Hand-Start, Wächter-Start und
     Redeploy (alle ``workflow_dispatch``) laufen IMMER normal.
  2. Aufgelöste Phase ist ``postclose``.
  3. ``backtest_history.json`` auf origin/main hat für den Berichtstag D
     (``trading_date.report_trading_date``) mindestens einen
     Nicht-Bootstrap-Eintrag.
Unbekannt (Datei unlesbar, Abruf scheitert, Ausnahme) → NIE aussteigen.

Schreibt ``skip=true|false`` nach ``$GITHUB_OUTPUT``. Endet immer mit 0.
Liest nur; ändert keine Datei. Grenze: startet der zweite Lauf, während der
erste noch rechnet, sieht er noch keine Einträge und läuft normal (wie bisher).
Rückweg: Revert.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date, datetime, timezone

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


def _log(msg: str) -> None:
    print(f"[fruehausstieg] {msg}", flush=True)


def _is_bootstrap(e: dict) -> bool:
    return e.get("source") == "bootstrap" or bool(e.get("bootstrap"))


def decide(*, event_name: str, run_phase: str, report_day: date | None,
           backtest_dates: set[str] | None) -> dict:
    """Pure Entscheidung. ``backtest_dates`` = Datumswerte ``TT.MM.JJJJ`` der
    Nicht-Bootstrap-Einträge auf main, ``None`` = unbekannt."""
    out = {"skip": False, "grund": "", "tag": report_day.isoformat() if report_day else None}
    if event_name != "schedule":
        out["grund"] = "kein_zeitplan_lauf"
        return out
    if run_phase != "postclose":
        out["grund"] = "nicht_postclose"
        return out
    if report_day is None:
        out["grund"] = "berichtstag_unbekannt"
        return out
    if backtest_dates is None:
        out["grund"] = "bestand_unbekannt"
        return out
    if report_day.strftime("%d.%m.%Y") in backtest_dates:
        out["skip"] = True
        out["grund"] = "postclose_schon_vorhanden"
        return out
    out["grund"] = "postclose_fehlt"
    return out


def backtest_dates_on_main() -> set[str] | None:
    """Datumswerte (Nicht-Bootstrap) aus ``backtest_history.json`` auf origin/main."""
    try:
        f = subprocess.run(["git", "fetch", "-q", "origin", "main"],
                           capture_output=True, text=True, timeout=60)
        if f.returncode != 0:
            _log(f"git fetch fehlgeschlagen: {f.stderr.strip()[:160]}")
            return None
        r = subprocess.run(["git", "show", "origin/main:backtest_history.json"],
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            _log(f"backtest_history.json nicht lesbar: {r.stderr.strip()[:160]}")
            return None
        data = json.loads(r.stdout)
        if not isinstance(data, list):
            _log("backtest_history.json: unerwartete Form")
            return None
        return {str(e.get("date")) for e in data if isinstance(e, dict) and not _is_bootstrap(e)}
    except Exception as exc:  # noqa: BLE001
        _log(f"backtest_history.json: {type(exc).__name__}")
        return None


def main(now_utc: datetime | None = None) -> int:
    res = {"skip": False, "grund": "interner_fehler", "tag": None}
    try:
        event_name = os.environ.get("EVENT_NAME", "")
        run_phase = os.environ.get("RUN_PHASE", "")
        # Abruf nur, wenn Regel 1 und 2 schon zutreffen (sonst kein Netz nötig).
        if event_name == "schedule" and run_phase == "postclose":
            import config
            import trading_date as td
            now = now_utc or datetime.now(timezone.utc)
            day = td.report_trading_date(now, config.US_MARKET_HOLIDAYS)
            res = decide(event_name=event_name, run_phase=run_phase, report_day=day,
                         backtest_dates=backtest_dates_on_main())
        else:
            res = decide(event_name=event_name, run_phase=run_phase, report_day=None,
                         backtest_dates=None)
    except Exception as exc:  # noqa: BLE001
        res = {"skip": False, "grund": f"interner_fehler: {type(exc).__name__}", "tag": None}
    if res["skip"]:
        _log(f"AUSSTIEG — Postclose für {res['tag']} steht schon auf main "
             "(zweiter Zeitplan-Lauf). Kein Bericht, kein Commit, kein KI-Anstoß.")
    else:
        _log(f"Lauf normal ({res['grund']}).")
    out_path = os.environ.get("GITHUB_OUTPUT")
    if out_path:
        try:
            with open(out_path, "a", encoding="utf-8") as fh:
                fh.write(f"skip={'true' if res['skip'] else 'false'}\n")
                fh.write(f"grund={res['grund']}\n")
        except OSError as exc:
            _log(f"GITHUB_OUTPUT nicht schreibbar: {type(exc).__name__} — Lauf normal")
    # Sichtbarkeit am iPhone: ein Ausstieg steht zusätzlich in der Lauf-Zusammenfassung.
    sum_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if res["skip"] and sum_path:
        try:
            with open(sum_path, "a", encoding="utf-8") as fh:
                fh.write(f"Frühausstieg: Postclose für {res['tag']} steht schon auf main — "
                         "dieser Zeitplan-Lauf hat nichts gerechnet und nichts geschrieben.\n")
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
