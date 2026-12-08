"""Mock-Test Score-Abgleich ohne verworfene Läufe (Easy-Entscheid 08.12.2026).

Anlass: S16 rot mit 5 Abweichungen vom 03.12.2026, davon 4 aus dem Lauf
16:09 ET, den der Vintage-Guard schon verworfen hatte (vor dem finalen Schluss).
Ohne Netz (Kurse gestubbt, yfinance als leeres Modul).

 1  run_valid: 03.12.2026 16:09 ET → verworfen; 16:43 ET und Nachtlauf 00:31 ET
    → gültig; ohne Guard / unlesbarer Zeitpunkt → gültig (konservativ).
 2  run_score_check: verworfener Lauf wird nicht abgerufen/nachgerechnet,
    gezählt (verworfene_laeufe) und als erledigt zurückgegeben; gültiger Lauf
    desselben Tags wird weiter geprüft.
 3  Gegenprobe: gate_fn=None (altes Verhalten) rechnet beide Läufe nach.
 5  S16: guard_verfuegbar False → warn; True/fehlend → kein Fail.
 4  Echte Daten: in score_inflation_log.jsonl ist der Lauf 03.12.2026 21:09 UTC
    verworfen, 21:43 UTC gültig (sofern die Zeilen vorhanden sind).
"""
from __future__ import annotations

import json
import pathlib
import sys
import types
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
for _m in ("yfinance",):
    if _m not in sys.modules:
        sys.modules[_m] = types.ModuleType(_m)

import score_check as sc  # noqa: E402
from backtest_history import _vintage_gate_decision as VG  # noqa: E402

_fails: list[str] = []


def check(name, cond, detail=""):
    print(f"  {'OK ' if cond else 'FAIL'} {name}" + ("" if cond else f" — {str(detail)[:300]}"))
    if not cond:
        _fails.append(name)


D = date(2026, 12, 3)
EARLY = "2026-12-03T21:09:00Z"   # 16:09 ET — vor dem finalen Schluss
LATE = "2026-12-03T21:43:00Z"    # 16:43 ET — gültig
NIGHT = "2026-12-04T05:31:00Z"   # 00:31 ET — Nachtlauf, gültig


def _row(t, ts):
    return {"run_phase": "postclose", "ticker": t, "run_ts": ts, "letzte_zeile": "vollstaendig",
            "sub_scores": {}, "drivers_raw": {}}


def test_valid():
    print("1 run_valid")
    check("16:09 ET verworfen", sc.run_valid(EARLY, D, VG) is False)
    check("16:43 ET gültig", sc.run_valid(LATE, D, VG) is True)
    check("Nachtlauf 00:31 ET gültig", sc.run_valid(NIGHT, D, VG) is True)
    check("ohne Guard gültig", sc.run_valid(EARLY, D, None) is True)
    check("unlesbarer Zeitpunkt gültig", sc.run_valid("kaputt", D, VG) is True)


def test_run():
    print("2–3 run_score_check")
    rows = [_row("A", EARLY), _row("B", EARLY), _row("A", LATE)]
    calls = []

    def fetch(tickers, d):
        calls.append(tuple(tickers))
        return {}, []
    blk, done = sc.run_score_check(rows, date(2026, 12, 4), set(), fetch=fetch,
                                   rsi_fn=lambda c: 50.0, gate_fn=VG)
    check("nur der gültige Lauf wird abgerufen", calls == [("A",)], calls)
    check("verworfene_laeufe = 1", blk["verworfene_laeufe"] == 1, blk)
    check("verworfener Lauf als erledigt gemeldet", EARLY in done and LATE in done, done)
    check("Guard verfügbar vermerkt", blk["guard_verfuegbar"] is True)
    blk2, done2 = sc.run_score_check(rows, date(2026, 12, 4), set(done), fetch=fetch, gate_fn=VG)
    check("zweiter Lauf: nichts mehr offen", done2 == [] and blk2["verworfene_laeufe"] == 0, (done2, blk2))
    calls.clear()
    blk3, _ = sc.run_score_check(rows, date(2026, 12, 4), set(), fetch=fetch,
                                 rsi_fn=lambda c: 50.0, gate_fn=None)
    check("Gegenprobe ohne Guard: beide Läufe abgerufen", len(calls) == 2
          and blk3["verworfene_laeufe"] == 0 and blk3["guard_verfuegbar"] is False, calls)
    check("Standard lädt den Guard (auto)", sc._default_gate() is VG)


def test_real():
    print("4 echte Läufe 03.12.2026")
    p = ROOT / "score_inflation_log.jsonl"
    ts_set = set()
    with open(p, encoding="utf-8") as fh:
        for ln in fh:
            try:
                o = json.loads(ln)
            except ValueError:
                continue
            if o.get("run_phase") == "postclose" and str(o.get("run_ts", "")).startswith("2026-12-03T21"):
                ts_set.add(o["run_ts"])
    early = [t for t in ts_set if t[11:16] < "21:20"]
    late = [t for t in ts_set if t[11:16] >= "21:20"]
    if not ts_set:
        print("  (keine Zeilen 03.12. im Log — übersprungen)")
        return
    check("früher Lauf 03.12. verworfen", early and all(not sc.run_valid(t, D, VG) for t in early), early)
    check("später Lauf 03.12. gültig", all(sc.run_valid(t, D, VG) for t in late), late)


def test_s16():
    print("5 S16-Hinweis Guard nicht ladbar")
    import health_check as hc
    r = hc._s16_score_check_reasons({"guard_verfuegbar": False})
    check("guard_verfuegbar False → warn", len(r) == 1 and r[0][0] == "warn"
          and "Vintage-Guard nicht ladbar" in r[0][1], r)
    check("guard_verfuegbar True → kein Fail", hc._s16_score_check_reasons({"guard_verfuegbar": True}) == [])
    check("Alt-Zeile ohne Feld → kein Fail", hc._s16_score_check_reasons({"abw_ab_05": 0}) == [])


if __name__ == "__main__":
    test_valid()
    test_run()
    test_real()
    test_s16()
    print("FAIL:" if _fails else "OK: Score-Abgleich ohne verworfene Läufe", *_fails)
    sys.exit(1 if _fails else 0)
