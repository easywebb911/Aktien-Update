#!/usr/bin/env python3
"""Tests Klasse „bekannt (geprüft)“ im Wahrheits-Abgleich (Easy-Auftrag 13.11.2026).

Ohne Netz, ohne pandas/yfinance (künstliche Kursreihen aus mock_test_truth_check).

 1  Liste: echte Datei truth_check_known.json — jeder Eintrag hat alle Pflichtfelder
    (Grund, Verweis, Entscheid-Datum, Werte); Fail-safe: fehlende/kaputte Datei oder
    unvollständiger Eintrag greift nicht.
 2  apply_known: bekannter Fall → bekannt; verschobener gespeicherter ODER neu
    berechneter Wert → abweichung; neuer Fall → abweichung; neu_adjustiert bleibt.
 3  Die echten 8 Abweichungen aus dem Log vom 13.11.2026 (03:20 UTC), NUR mit der
    Liste (ohne Neuberechnung): Gruppe (1) → bekannt, die übrigen 5 bleiben
    abweichung; nur Gruppe (1) → kein S16-Fail; Digest-Zeile „bekannt (geprüft)“.
    Mit Neuberechnung (Rundungsschranke, Produktions-Definition epr) siehe
    mock_test_truth_check_rounding.py / mock_test_truth_check_epr_def.py.
 3b PLCE/KPTI-Einträge entfernt (29.12.2026): der Abgleich meldet sie als „Einstiegstag fehlt“.
 3c Blinde Einträge (29.12.2026): Fingerabdruck statt Werte; greift nur bei unverändertem
    gespeichertem Wert; Fail-safe; die zwei echten Einträge passen zur Export-Zeile.
 4  End-to-end über truth_check.run: Eintrag passt → Zähler bekannt, nicht abweichung;
    Eintrag passt nicht mehr → abweichung. Determinismus (zweimal gleich).
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import config  # noqa: E402
import health_check as hc  # noqa: E402
import truth_check as tc  # noqa: E402
import mock_test_truth_check as mt  # noqa: E402

_fails: list[str] = []
TOL = float(config.TRUTH_CHECK_TOLERANCE_PP)


def check(name, cond, detail=""):
    print(f"  {'OK ' if cond else 'FAIL'} {name}" + ("" if cond else f" — {detail}"))
    if not cond:
        _fails.append(name)


# Die echten 8 Abweichungen, Log-Zeile 2026-11-13T03:20:51Z (wörtlich).
REAL_8 = [
    {"datei": "export", "ticker": "GRPN", "date": "26.10.2026", "feld": "return_10d_t1", "alt": -24.3, "neu": -24.27, "klasse": "abweichung"},
    {"datei": "export", "ticker": "FRGT", "date": "27.10.2026", "feld": "return_5d_t1", "alt": -1.47, "neu": -1.5, "klasse": "abweichung"},
    {"datei": "exit_shadow", "ticker": "GRPN", "date": "27.10.2026", "feld": "forward_10d", "alt": -24.3, "neu": -24.27, "klasse": "abweichung"},
    {"datei": "export", "ticker": "AMCX", "date": "15.07.2026", "feld": "entry_past_return_5d", "alt": 5.11, "neu": 5.16, "klasse": "abweichung"},
    {"datei": "export", "ticker": "ARCT", "date": "01.09.2026", "feld": "entry_past_return_5d", "alt": 5.08, "neu": 5.12, "klasse": "abweichung"},
    {"datei": "export", "ticker": "BJDX", "date": "14.07.2026", "feld": "return_10d_t1", "alt": -34.92, "neu": -34.89, "klasse": "abweichung"},
    {"datei": "export", "ticker": "BJDX", "date": "15.07.2026", "feld": "return_10d", "alt": -34.92, "neu": -34.89, "klasse": "abweichung"},
    {"datei": "export", "ticker": "BJDX", "date": "05.08.2026", "feld": "return_10d_t1", "alt": -18.32, "neu": -18.35, "klasse": "abweichung"},
]
GROUP1 = {("export", "GRPN", "26.10.2026"), ("export", "FRGT", "27.10.2026"), ("exit_shadow", "GRPN", "27.10.2026")}
# AMCX war 13.11. kurz als Backfill-Altlast eingetragen (#691) und ist seit der
# Produktions-Definition für entry_past_return_5d (Folge-PR) wieder entfernt —
# der Fall stimmt jetzt (mock_test_truth_check_epr_def.py).
KNOWN_SET = GROUP1


def _known():
    return tc.load_known(ROOT / tc.KNOWN_FILE)


def test_list():
    print("1 Liste")
    raw = json.loads((ROOT / tc.KNOWN_FILE).read_text(encoding="utf-8"))
    items = raw.get("eintraege") or []
    check("Datei hat Einträge", len(items) == 5, len(items))
    for e in items:
        req = tc.KNOWN_BLIND_REQUIRED if e.get("blind") is True else tc.KNOWN_REQUIRED
        miss = [k for k in req if e.get(k) in (None, "")]
        check(f"Eintrag {e.get('ticker')} {e.get('date')} {e.get('feld')}: Pflichtfelder", not miss, miss)
        check(f"  Verweis + Grund nicht leer, Datum ISO",
              len(str(e.get("grund"))) > 20 and str(e.get("verweis")).strip() != ""
              and len(str(e.get("entscheid_datum"))) == 10 and str(e.get("entscheid_datum"))[4] == "-")
    check("alle Einträge werden geladen", len(_known()) == len(items))
    normal = next(e for e in items if e.get("blind") is not True)
    with tempfile.TemporaryDirectory() as t:
        p = pathlib.Path(t) / "k.json"
        check("fehlende Datei → leer (alles alarmiert)", tc.load_known(p) == [])
        p.write_text("{kaputt")
        check("kaputte Datei → leer", tc.load_known(p) == [])
        p.write_text(json.dumps({"eintraege": [dict(normal, grund="")]}))
        check("Eintrag ohne Grund greift nicht", tc.load_known(p) == [])
        p.write_text(json.dumps({"eintraege": [dict(normal, vergleich=None)]}))
        check("Eintrag ohne Vergleichswert greift nicht", tc.load_known(p) == [])


def test_apply():
    print("2 apply_known")
    k = _known()
    d0 = dict(REAL_8[0])
    check("bekannter Fall → bekannt + Verweis", tc.apply_known([d0], k, TOL)[0]["klasse"] == "bekannt"
          and "rendite-forward" in tc.apply_known([d0], k, TOL)[0]["verweis"])
    check("gespeicherter Wert verschoben (+0,03) → abweichung",
          tc.apply_known([dict(d0, alt=-24.27)], k, TOL)[0]["klasse"] == "abweichung")
    check("neu berechneter Wert verschoben (−0,05) → abweichung",
          tc.apply_known([dict(d0, neu=-24.32)], k, TOL)[0]["klasse"] == "abweichung")
    check("innerhalb Toleranz (+0,02) → bekannt",
          tc.apply_known([dict(d0, neu=-24.25)], k, TOL)[0]["klasse"] == "bekannt")
    check("neuer Fall → abweichung", tc.apply_known([dict(d0, ticker="XYZ")], k, TOL)[0]["klasse"] == "abweichung")
    check("anderes Feld → abweichung", tc.apply_known([dict(d0, feld="return_10d")], k, TOL)[0]["klasse"] == "abweichung")
    check("neu_adjustiert bleibt", tc.apply_known([dict(d0, klasse="neu_adjustiert")], k, TOL)[0]["klasse"] == "neu_adjustiert")
    check("leere Liste → alles abweichung", all(d["klasse"] == "abweichung" for d in tc.apply_known(REAL_8, [], TOL)))
    check("Eingabe unverändert (pure)", d0["klasse"] == "abweichung")


def _line(ts, devs, prev=False):
    rows = {}
    for d in devs:
        key = (d["datei"], d["ticker"], d["date"])
        rows.setdefault(key, []).append(d["klasse"])
    n_ab = sum(1 for v in rows.values() if "abweichung" in v)
    n_be = sum(1 for v in rows.values() if "abweichung" not in v and "bekannt" in v)
    return {"schema_v": 1, "run_ts": ts, "n_zeilen": 36, "stimmt": 36 - len(rows), "abweichung": n_ab,
            "bekannt": n_be, "neu_adjustiert": 0, "nicht_pruefbar": 0,
            "unbekannt": {"yahoo_fehler": 0, "ausdruecklich_leer": 0, "rate_limit": 0},
            "max_abs_delta": 0.05, "abweichungen": devs, "ticker_geprueft": [], "ticker_unbekannt": {}}


def _s16(lines):
    with tempfile.TemporaryDirectory() as t:
        p = pathlib.Path(t) / "log.jsonl"
        p.write_text("".join(json.dumps(x) + "\n" for x in lines))
        res = hc.evaluate_s16_truth_check(str(p), now_utc=datetime(2026, 11, 13, 12, 0, tzinfo=timezone.utc))
        dl = hc.truth_check_digest_line(str(p))
    return res, dl


def test_real_8():
    print("3 Die echten 8 Fälle vom 13.11.2026")
    k = _known()
    cls = tc.apply_known(REAL_8, k, TOL)
    bek = {(d["datei"], d["ticker"], d["date"]) for d in cls if d["klasse"] == "bekannt"}
    check("genau Gruppe (1) → bekannt", bek == KNOWN_SET, bek)
    check("übrige 5 bleiben ohne Neuberechnung abweichung", sum(d["klasse"] == "abweichung" for d in cls) == 5)
    prev_old = _line("2026-11-12T03:42:53Z", [dict(d) for d in REAL_8[:5]])   # alter Lauf ohne Klasse bekannt
    last = _line("2026-11-13T03:20:51Z", cls)
    res, dl = _s16([prev_old, last])
    det = res[0]["detail"] if res else ""
    check("S16 weiter crit (alte Log-Werte ohne Neuberechnung)", res and res[0]["severity"] == "crit", res)
    check("S16-Text nennt Gruppe (1) nicht", "GRPN" not in det and "FRGT" not in det, det)
    check("S16: 5 Zeilen weichen ab", "5 Zeilen weichen ab" in det, det)
    only1 = tc.apply_known(REAL_8[:3], k, TOL)
    res2, dl2 = _s16([_line("2026-11-12T03:42:53Z", [dict(d) for d in REAL_8[:3]]),
                      _line("2026-11-13T03:20:51Z", only1)])
    check("nur Gruppe (1) → kein S16-Fail (auch nicht „2 Läufe“)", res2 == [], res2)
    check("Digest-Zeile: 3 bekannt (geprüft)", "3 bekannt (geprüft)" in dl2 and "0 Abweichung" in dl2, dl2)
    print("    Beispiel-Digest-Zeile:", dl)


def test_entfernt():
    print("3b PLCE/KPTI entfernt (Easy-Entscheid 29.12.2026)")
    items = json.loads((ROOT / tc.KNOWN_FILE).read_text(encoding="utf-8"))["eintraege"]
    # Diese Zeilen meldet der Abgleich seit #815 als „Einstiegstag fehlt“; max_* wird dort
    # nicht mehr verglichen, die 36 Einträge griffen nie mehr (Lauf 29.12.2026 04:36 UTC:
    # 20 Zeilen Einstiegstag fehlt, 3 bekannt).
    check("keine PLCE-/KPTI-Einträge mehr", not [e for e in items if e["ticker"] in ("PLCE", "KPTI")])
    check("die 3 Einträge vom 12.11.2026 bleiben",
          {(e["datei"], e["ticker"], e["date"]) for e in items if e.get("blind") is not True} == GROUP1)


def _blind(fp, **kw):
    e = {"datei": "export", "ticker": "AAA", "date": "01.12.2026", "feld": "max_gain_pct", "blind": True,
         "alt_fp": fp, "grund": "Testfall synthetisch, blind und geprüft", "verweis": "Test",
         "entscheid_datum": "2026-12-29"}
    e.update(kw)
    return e


def test_blind():
    print("3c Blinde Einträge (Easy-Entscheid 29.12.2026)")
    fp = tc.known_fp("export", "AAA", "01.12.2026", "max_gain_pct", 12.34)
    check("Fingerabdruck: 64 Hex-Zeichen, deterministisch",
          isinstance(fp, str) and len(fp) == 64 and fp == tc.known_fp("export", "AAA", "01.12.2026", "max_gain_pct", 12.34))
    check("Fingerabdruck hängt an Wert, Ticker, Tag, Feld, Datei",
          len({fp, tc.known_fp("export", "AAA", "01.12.2026", "max_gain_pct", 12.35),
               tc.known_fp("export", "AAB", "01.12.2026", "max_gain_pct", 12.34),
               tc.known_fp("export", "AAA", "02.12.2026", "max_gain_pct", 12.34),
               tc.known_fp("export", "AAA", "01.12.2026", "max_drawdown_pct", 12.34),
               tc.known_fp("exit_shadow", "AAA", "01.12.2026", "max_gain_pct", 12.34)}) == 6)
    check("kein Wert → kein Fingerabdruck", tc.known_fp("export", "AAA", "01.12.2026", "max_gain_pct", None) is None)
    with tempfile.TemporaryDirectory() as t:
        p = pathlib.Path(t) / "k.json"

        def load(e):
            p.write_text(json.dumps({"eintraege": [e]}))
            return tc.load_known(p)
        check("gültiger blinder Eintrag wird geladen", len(load(_blind(fp))) == 1)
        check("blind mit Klartext-Wert greift nicht", load(_blind(fp, alt=12.34)) == [] and load(_blind(fp, vergleich=1.0)) == [])
        check("blind für anderes Feld greift nicht", load(_blind(fp, feld="return_5d")) == [])
        check("blind mit kaputtem Fingerabdruck greift nicht",
              load(_blind("abc")) == [] and load(_blind("Z" * 64)) == [] and load(_blind(None)) == [])
        check("blind ohne Grund / Verweis / Datum greift nicht",
              load(_blind(fp, grund="")) == [] and load(_blind(fp, verweis="")) == []
              and load(_blind(fp, entscheid_datum=None)) == [])
        k = load(_blind(fp))
    d0 = {"datei": "export", "ticker": "AAA", "date": "01.12.2026", "feld": "max_gain_pct",
          "alt": 12.34, "neu": 15.0, "klasse": "abweichung"}
    r = tc.apply_known([d0], k, TOL)[0]
    check("gespeicherter Wert unverändert → bekannt + Verweis + Kennzeichen",
          r["klasse"] == "bekannt" and r["verweis"] == "Test" and r.get("bekannt_blind") is True, r)
    check("Vergleichswert wird nicht geprüft (bewusste Grenze)",
          tc.apply_known([dict(d0, neu=99.0)], k, TOL)[0]["klasse"] == "bekannt")
    check("gespeicherter Wert geändert (12,35) → abweichung",
          tc.apply_known([dict(d0, alt=12.35)], k, TOL)[0]["klasse"] == "abweichung")
    check("gespeicherter Wert fehlt → abweichung",
          tc.apply_known([dict(d0, alt=None)], k, TOL)[0]["klasse"] == "abweichung")
    check("anderer Ticker / Tag / Feld → abweichung",
          all(tc.apply_known([dict(d0, **kw)], k, TOL)[0]["klasse"] == "abweichung"
              for kw in ({"ticker": "AAB"}, {"date": "02.12.2026"}, {"feld": "max_drawdown_pct"})))
    check("neu_adjustiert bleibt", tc.apply_known([dict(d0, klasse="neu_adjustiert")], k, TOL)[0]["klasse"] == "neu_adjustiert")
    check("Eingabe unverändert (pure)", d0["klasse"] == "abweichung" and "bekannt_blind" not in d0)
    # Die zwei echten Einträge: Fingerabdruck passt zur Export-Zeile. Der Wert wird nur
    # gehasht, nie ausgegeben (Blindfenster 1).
    real = [e for e in _known() if e.get("blind") is True]
    check("genau ADTN 03.12.2026 und FLWS 04.12.2026, nur max_gain_pct",
          {(e["datei"], e["ticker"], e["date"], e["feld"]) for e in real}
          == {("export", "ADTN", "03.12.2026", "max_gain_pct"), ("export", "FLWS", "04.12.2026", "max_gain_pct")})
    exp = {}
    for line in (ROOT / "matured_backtest_export.jsonl").read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        key = (row.get("ticker"), row.get("date"))
        if key in {("ADTN", "03.12.2026"), ("FLWS", "04.12.2026")}:
            exp.setdefault(key, []).append(row)
    check("je genau eine Export-Zeile", all(len(v) == 1 for v in exp.values()) and len(exp) == 2,
          {k: len(v) for k, v in exp.items()})
    for e in real:
        row = exp.get((e["ticker"], e["date"]), [{}])[0]
        check(f"Fingerabdruck {e['ticker']} passt zum gespeicherten Wert (Wert nicht ausgegeben)",
              tc.known_fp("export", e["ticker"], e["date"], e["feld"], row.get(e["feld"])) == e["alt_fp"])
        dev = {"datei": "export", "ticker": e["ticker"], "date": e["date"], "feld": e["feld"],
               "alt": row.get(e["feld"]), "neu": 0.0, "klasse": "abweichung"}
        check(f"  {e['ticker']}: echte Zeile → bekannt", tc.apply_known([dev], _known(), TOL)[0]["klasse"] == "bekannt")
    devs = [{"datei": "export", "ticker": e["ticker"], "date": e["date"], "feld": e["feld"],
             "alt": exp[(e["ticker"], e["date"])][0].get(e["feld"]), "neu": 0.0, "klasse": "abweichung"} for e in real]
    cls = tc.apply_known(devs, _known(), TOL)
    res, dl = _s16([_line("2026-12-28T04:00:00Z", cls), _line("2026-12-29T04:36:18Z", cls)])
    check("nur diese zwei, zwei Läufe in Folge → kein S16-Fail", res == [], res)
    check("Digest-Zeile: 2 bekannt (geprüft), 0 Abweichung", "2 bekannt (geprüft)" in dl and "0 Abweichung" in dl, dl)


def test_end_to_end():
    print("4 End-to-end truth_check.run")
    good = mt.expected_row("AAA", mt.ENTRY)
    bad = dict(good, return_5d=round(good["return_5d"] + 0.05, 2))

    def run_with(entries):
        orig = (config.TRUTH_CHECK_ROTATION_N, config.TRUTH_CHECK_MAX_WORKERS)
        config.TRUTH_CHECK_ROTATION_N, config.TRUTH_CHECK_MAX_WORKERS = 0, 2
        try:
            with tempfile.TemporaryDirectory() as td:
                tmp = pathlib.Path(td)
                mt._setup(tmp, [bad], [], mt.FRESH_STATE)
                if entries is not None:
                    (tmp / tc.KNOWN_FILE).write_text(json.dumps({"eintraege": entries}))
                return tc.run(mt.NOW, root=tmp, fetch_fn=mt.Fetcher())
        finally:
            config.TRUTH_CHECK_ROTATION_N, config.TRUTH_CHECK_MAX_WORKERS = orig
    base = run_with(None)
    check("ohne Liste: 1 abweichung", base["abweichung"] == 1 and base["bekannt"] == 0, base)
    e = {"datei": "export", "ticker": "AAA", "date": bad["date"], "feld": "return_5d", "alt": bad["return_5d"],
         "vergleich": good["return_5d"], "grund": "Testfall synthetisch, bekannt und geprüft",
         "verweis": "Test", "entscheid_datum": "2026-11-13"}
    l1 = run_with([e])
    check("passender Eintrag: bekannt statt abweichung", l1["abweichung"] == 0 and l1["bekannt"] == 1, l1)
    check("Log-Eintrag klasse bekannt + Verweis", l1["abweichungen"][0]["klasse"] == "bekannt"
          and l1["abweichungen"][0]["verweis"] == "Test", l1["abweichungen"])
    l2 = run_with([dict(e, vergleich=good["return_5d"] + 0.1)])
    check("Eintrag passt nicht mehr: abweichung", l2["abweichung"] == 1 and l2["bekannt"] == 0, l2)
    l3 = run_with([e])
    strip = lambda x: {k: v for k, v in x.items() if k != "run_ts"}  # noqa: E731
    check("deterministisch (gleiche Eingabe → gleiche Klassierung)", strip(l1) == strip(l3))


def test_kuerzung_behaelt_echte():
    print("5 Kürzung: echte Abweichung bleibt gelistet (S16-Fund 15.12.2026)")
    good = mt.expected_row("AAA", mt.ENTRY)
    bad = dict(good, return_3d=round(good["return_3d"] + 0.05, 2),
               return_5d=round(good["return_5d"] + 0.05, 2))
    e = {"datei": "export", "ticker": "AAA", "date": bad["date"], "feld": "return_3d",
         "alt": bad["return_3d"], "vergleich": good["return_3d"], "grund": "Testfall synthetisch, bekannt",
         "verweis": "Test", "entscheid_datum": "2026-12-15"}
    orig = (config.TRUTH_CHECK_ROTATION_N, config.TRUTH_CHECK_MAX_WORKERS, tc.MAX_DEVIATIONS_LOGGED)
    config.TRUTH_CHECK_ROTATION_N, config.TRUTH_CHECK_MAX_WORKERS, tc.MAX_DEVIATIONS_LOGGED = 0, 2, 1
    try:
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            mt._setup(tmp, [bad], [], mt.FRESH_STATE)
            (tmp / tc.KNOWN_FILE).write_text(json.dumps({"eintraege": [e]}))
            ln = tc.run(mt.NOW, root=tmp, fetch_fn=mt.Fetcher())
    finally:
        config.TRUTH_CHECK_ROTATION_N, config.TRUTH_CHECK_MAX_WORKERS, tc.MAX_DEVIATIONS_LOGGED = orig
    check("gekürzte Liste enthält die Abweichung, nicht die bekannte",
          [(d["klasse"], d["feld"]) for d in ln["abweichungen"]] == [("abweichung", "return_5d")]
          and ln["abweichungen_gekuerzt"] == 1, ln["abweichungen"])


def main() -> int:
    for fn in (test_list, test_apply, test_real_8, test_entfernt, test_blind, test_end_to_end,
               test_kuerzung_behaelt_echte):
        fn()
    print()
    if _fails:
        print(f"{len(_fails)} FAIL: {_fails}")
        return 1
    print("Alle truth_check_known-Tests bestanden.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
