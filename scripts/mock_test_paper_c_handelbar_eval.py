"""Mock-Tests für scripts/paper_c_handelbar_eval.py und den Anschluss der
Hypothesen-Runde Stufe 2 (PR B, 16.12.2026).

NUR künstliche Daten. Aus SESSION_HANDOVER.md wird nur Block-Text gelesen
(MD5-Pin, Errata) — keine Daten. Kein Netz, kein echter Export.

Abgedeckt:
  1  MD5-Pin = echter Block = Pin in mock_test_outcome_path.py; Errata genau einmal
  2  Auslöser: n = 499 → kein Lauf; n = 500 → genau ein Lauf; zweiter Lauf → gesperrt
  3  ohne Replikations-Zeile → kein Lauf (auch bei n ≥ 500)
  4  Doppellauf ausgeschlossen, Nicht-Handelstag nur gezählt, Sensitivität ohne manual
  5  Riegel sagt Nein → Abbruch, nichts geschrieben
  6  MD5-Abweichung / Erratum fehlt → Abbruch
  7  Lauf-Ort-Guard
  8  Determinismus: gleicher Input → byte-gleiche Ausgabe
  9  Stufe 2: startet nicht vor Paper C handelbar; Status ohne Ergebniswerte
 10  End-to-End über health_check_digest.main():
       a) Replikation fällig bei n = 300 → nur die Replikations-Zeile, und
          sie ist byte-gleich zum direkten Aufruf des unveränderten Skripts
       b) alle Auslöser erreicht → Replikation (gesperrt), handelbar, Stufe 2
          je genau einmal; zweiter Digest-Lauf schreibt nichts
 11  paper_c_eval.py / paper_c_replikation_eval.py byte-gleich (SHA-256)
 12  Zweite Sensitivität (ERRATUM 17.12.2026, ohne JEDEN Eintrag mit 'manual'):
       über health_check_digest.main() in allen drei Zeilen; Hauptrechnung und
       erste Sensitivität byte-gleich zum Stand davor (Hash); Determinismus
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
import pathlib
import random
import re
import shutil
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import fenster_riegel  # noqa: E402
import paper_c_handelbar_eval as pch  # noqa: E402
import paper_c_replikation_eval as pcr  # noqa: E402
import hypothesen_nov26_eval as hy  # noqa: E402

ENV_OK = {"GITHUB_ACTIONS": "true", "GITHUB_REF": "refs/heads/main"}
NOW = datetime(2026, 12, 23, 3, 0, tzinfo=timezone.utc)
PAPER_C_EVAL_SHA256 = "dfacd88b5cb8e305d860f71cf7e2e5c000493233fa40b7879ce71e7767c64a7d"
# paper_c_eval.py-Pin (Stand 16.12.2026, nach #805 unverändert).
_fails: list[str] = []


def check(name: str, ok: bool, detail="") -> None:
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" — {detail}"))
    if not ok:
        _fails.append(name)


def _trading_days(start: date, n: int) -> list[date]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5 and d not in (date(2026, 11, 26), date(2026, 12, 25), date(2027, 1, 1)):
            out.append(d)
        d += timedelta(days=1)
    return out


def _bars(o1: float, peak: float, cd: float) -> list[dict]:
    bars = [{"d": "D", "o": cd, "h": cd, "l": cd, "c": cd}]
    for k in range(1, 11):
        bars.append({"d": f"T{k}", "o": o1, "h": peak if k == 4 else o1 * 1.01,
                     "l": o1 * 0.9, "c": o1})
    return bars


def make(n: int, *, seed: int = 3, start: date = date(2026, 10, 26)) -> tuple[list, list, dict]:
    """n künstliche forward-Einstiege ≥ 26.10.2026, 10 je Handelstag.
    Export trägt alles für Replikation, handelbar und Hypothesen Stufe 2."""
    rng = random.Random(seed)
    days = _trading_days(start, n // 10 + 2)
    exp, op, inst = [], [], {}
    for i in range(n):
        d = days[i // 10]
        ds = d.strftime("%d.%m.%Y")
        hit = rng.random() < 0.3
        o1, cd = 10.0, 9.8
        peak = o1 * (1.38 if hit else 1 + rng.random() * 0.2)
        t = f"T{i:04d}"
        exp.append({
            "ticker": t, "date": ds, "provenance": "forward", "entry_price": cd,
            "market_regime": ("bull", "neutral", "bear")[i % 3],
            "entry_past_return_5d": rng.gauss(4.0 if hit else 0.0, 5.0),
            "max_gain_pct": 35.0 + rng.random() * 10 if hit else rng.random() * 25,
            "max_gain_pct_net": 30.0 if hit else 10.0,
            "source_pools": (["manual"] if i % 25 == 0
                             else ["manual", "yahoo"] if i % 13 == 0 else ["yahoo"]),
            "material_8k_events": {"collected": True, "truncated": False,
                                   "events": [{"x": 1}] if (hit and rng.random() < 0.7) else []},
        })
        op.append({"ticker": t, "date": ds, "grund": None, "bars": _bars(o1, peak, cd), "close_d": cd,
                   "max_gain_from_entry_pct": (peak / cd - 1) * 100,
                   "split_im_fenster": False, "dividende_im_fenster": False})
        inst[t] = [{"date": (d - timedelta(days=3)).isoformat(),
                    "inst_ownership": rng.uniform(0.05, 0.4) if hit else rng.uniform(0.5, 0.95)}]
    return exp, op, inst


def _jsonl(path: pathlib.Path, rows) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def setup(tmp: pathlib.Path, exp, op, inst, results=()) -> dict:
    shutil.copy(ROOT / "SESSION_HANDOVER.md", tmp / "SESSION_HANDOVER.md")
    _jsonl(tmp / "matured_backtest_export.jsonl", exp)
    _jsonl(tmp / "outcome_path.jsonl", op)
    (tmp / "inst_ownership_history.json").write_text(json.dumps(inst), encoding="utf-8")
    _jsonl(tmp / "eval_results.jsonl", results)
    return {"handover_path": tmp / "SESSION_HANDOVER.md", "results_path": tmp / "eval_results.jsonl",
            "export_path": tmp / "matured_backtest_export.jsonl",
            "outcome_path": tmp / "outcome_path.jsonl"}


REPL_ROW = {"family": "paper_c_replikation", "test_id": "paper_c_replikation_gipfel", "verdict": "Unklar"}


def _own(p, fam):
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if f'"{fam}"' in x]


# ── 1 ───────────────────────────────────────────────────────────────────
def test_01_pin():
    text = (ROOT / "SESSION_HANDOVER.md").read_text(encoding="utf-8")
    md5 = hashlib.md5(pch.extract_freeze_block(text).encode("utf-8")).hexdigest()
    pin_op = re.search(r'^FREEZE_MD5 = "([0-9a-f]{32})"',
                       (ROOT / "scripts" / "mock_test_outcome_path.py").read_text(encoding="utf-8"), re.M)
    check("01 MD5 = Pin im Skript", md5 == pch.FREEZE_BLOCK_MD5, md5)
    check("01 Pin = Pin in mock_test_outcome_path.py", pin_op and pin_op.group(1) == pch.FREEZE_BLOCK_MD5)
    check("01 read_freeze auf echtem Handover", pch.read_freeze(ROOT / "SESSION_HANDOVER.md") == pch.FREEZE_BLOCK_MD5)
    check("01 Hypothesen-Errata Stufe 2 genau einmal", hy.check_errata_s2(ROOT / "SESSION_HANDOVER.md") is None)


# ── 2 / 3 ───────────────────────────────────────────────────────────────
def test_02_03_trigger():
    exp, op, inst = make(520)
    with tempfile.TemporaryDirectory() as t:
        tmp = pathlib.Path(t)
        p = setup(tmp, exp[:499], op, inst, results=[REPL_ROW])
        pushes = []
        st = pch.run_if_due(**p, auswerten=True, now=NOW, env=ENV_OK, send_push=lambda a, b: pushes.append(a))
        check("02 n = 499 → nicht fällig", st == {"status": "nicht_faellig", "n": 499, "n_trigger": 500}, st)
        check("02 nichts geschrieben", not _own(p["results_path"], pch.FAMILY) and not pushes)
        _jsonl(p["export_path"], exp[:500])
        st = pch.run_if_due(**p, auswerten=True, now=NOW, env=ENV_OK, send_push=lambda a, b: pushes.append(b))
        own = _own(p["results_path"], pch.FAMILY)
        check("02 n = 500 → genau ein Lauf", st["status"] == "ausgewertet" and len(own) == 1
              and own[0]["n_used"] == 500 and len(pushes) == 1, st)
        check("02 Zeile: Verdikt, Sperr-Felder, Zusätze nur berichtet",
              own and own[0]["verdict"] in pch.VERDICT_LABELS and own[0]["freeze_block_md5"] == pch.FREEZE_BLOCK_MD5
              and "sensitivitaet_ohne_watchlist" in own[0] and "naht_fix_b" in own[0], own[:1] and list(own[0]))
        check("02 Push ohne Kennzahl", pushes and "auc" not in pushes[0].lower() and "%" not in pushes[0], pushes)
        before = p["results_path"].read_bytes()
        st2 = pch.run_if_due(**p, auswerten=True, now=NOW, env=ENV_OK, send_push=lambda a, b: pushes.append(b))
        check("02 zweiter Lauf → gesperrt, nichts neu", st2["status"] == "gesperrt"
              and p["results_path"].read_bytes() == before and len(pushes) == 1, st2)
    with tempfile.TemporaryDirectory() as t:
        p = setup(pathlib.Path(t), exp, op, inst)
        st = pch.run_if_due(**p, auswerten=True, now=NOW, env=ENV_OK)
        check("03 ohne Replikations-Zeile → kein Lauf", st == {"status": "wartet_replikation"}
              and p["results_path"].read_text() == "", st)


# ── 4 ───────────────────────────────────────────────────────────────────
def test_04_ausschluesse():
    exp, op, inst = make(40)
    exp2 = copy.deepcopy(exp)
    exp2.append(dict(exp[0], ticker="FUBO", date="07.12.2026"))
    op.append(dict(op[0], ticker="FUBO", date="07.12.2026"))
    exp2.append(dict(exp[1], ticker="WKND", date="28.11.2026"))            # Samstag
    op.append(dict(op[1], ticker="WKND", date="28.11.2026"))
    exp2.append(dict(exp[2], ticker="NOEP", date="30.11.2026", entry_past_return_5d=None))
    exp2.append(dict(exp[3], ticker="NOOP", date="30.11.2026"))           # kein outcome
    exp2.append(dict(exp[4], ticker="OLD", date="23.10.2026"))
    with tempfile.TemporaryDirectory() as t:
        p = setup(pathlib.Path(t), exp2, op, inst)
        s = pch.load_sample(p["export_path"], p["outcome_path"])
    check("04 Doppellauf ausgeschlossen + gezählt", s["n_doppellauf"] == 1
          and all(r["ticker"] != "FUBO" for r in s["used"]), s["n_doppellauf"])
    check("04 Nicht-Handelstag nur gezählt (bleibt drin)", s["n_nicht_handelstag"] == 1
          and any(r["ticker"] == "WKND" for r in s["used"]), s["n_nicht_handelstag"])
    check("04 Prädiktor fehlt / Zeile fehlt / < 24.10. gezählt",
          s["n_epr_missing"] == 1 and s["excl_target"].get("zeile_fehlt") == 1
          and all(r["ticker"] != "OLD" for r in s["used"]), (s["n_epr_missing"], s["excl_target"]))
    check("04 n_used", len(s["used"]) == 41, len(s["used"]))
    check("04 manual-Erkennung", sum(pch._nur_watchlist(r) for r in s["used"]) == 2)
    check("04 Mischeinträge-Erkennung (ERRATUM 17.12.2026)",
          sum(pch._mit_watchlist(r) for r in s["used"]) == 5
          and sum(hy._mit_watchlist(r) for r in s["used"]) == 5)


# ── 5 / 6 / 7 ───────────────────────────────────────────────────────────
def test_05_06_07():
    exp, op, inst = make(500)
    with tempfile.TemporaryDirectory() as t:
        tmp = pathlib.Path(t)
        p = setup(tmp, exp, op, inst, results=[REPL_ROW])
        orig = fenster_riegel.folgekurse_erlaubt
        fenster_riegel.folgekurse_erlaubt = lambda *a, **k: False
        try:
            try:
                pch.run_if_due(**p, auswerten=True, now=NOW, env=ENV_OK)
                ok = False
            except pch.HandelbarAbort as exc:
                ok = "Riegel" in str(exc)
        finally:
            fenster_riegel.folgekurse_erlaubt = orig
        check("05 Riegel Nein → Abbruch, nichts geschrieben", ok and not _own(p["results_path"], pch.FAMILY))
        try:
            pch.run_if_due(**p, auswerten=True, now=NOW, env={})
            ok = False
        except pch.HandelbarAbort:
            ok = True
        check("07 Lauf-Ort-Guard", ok and not _own(p["results_path"], pch.FAMILY))
        text = p["handover_path"].read_text(encoding="utf-8")
        p["handover_path"].write_text(text.replace(pch.ERRATUM_HEADINGS[1], "### weg"), encoding="utf-8")
        try:
            pch.read_freeze(p["handover_path"])
            ok = False
        except pch.HandelbarAbort as exc:
            ok = "ERRATUM" in str(exc)
        check("06 Erratum fehlt → Abbruch", ok)
        p["handover_path"].write_text(text.replace(pch.ERRATUM_HEADINGS[2], "### weg"), encoding="utf-8")
        try:
            pch.read_freeze(p["handover_path"])
            ok = False
        except pch.HandelbarAbort as exc:
            ok = "17.12.2026" in str(exc)
        check("06 ERRATUM 17.12.2026 fehlt → Abbruch", ok)
        p["handover_path"].write_text(text.replace(hy.ERRATUM_HEADINGS_S2[2], "### weg"), encoding="utf-8")
        try:
            hy.check_errata_s2(p["handover_path"])
            ok = False
        except hy.HypAbort as exc:
            ok = "17.12.2026" in str(exc)
        check("06 Stufe 2: ERRATUM 17.12.2026 fehlt → Abbruch", ok)
        head = pch.FREEZE_HEADING
        p["handover_path"].write_text(text.replace(head, head + "\n\nZusatz."), encoding="utf-8")
        try:
            pch.read_freeze(p["handover_path"])
            ok = False
        except pch.HandelbarAbort as exc:
            ok = "MD5" in str(exc)
        check("06 MD5-Abweichung → Abbruch", ok)


# ── 8 ───────────────────────────────────────────────────────────────────
def test_08_determinismus():
    exp, op, inst = make(500, seed=11)
    outs = []
    for _ in range(2):
        with tempfile.TemporaryDirectory() as t:
            p = setup(pathlib.Path(t), exp, op, inst)
            s = pch.load_sample(p["export_path"], p["outcome_path"])
            outs.append(json.dumps(pch.evaluate(s, md5=pch.FREEZE_BLOCK_MD5, now=NOW, tests_before=0),
                                   sort_keys=True))
    check("08 byte-gleiche Ausgabe", outs[0] == outs[1])


# ── 9 ───────────────────────────────────────────────────────────────────
S1_ROWS = [{"family": "hyp_nov26_s1", "test_id": "hg_s1", "verdict": "Beleg"},
           {"family": "hyp_nov26_s1", "test_id": "hi_s1", "verdict": "Unklar"},
           {"family": "hyp_nov26_s1", "test_id": "hk_s1", "verdict": "Unklar"}]


def _s2_paths(tmp):
    return {"handover_path": tmp / "SESSION_HANDOVER.md", "results_path": tmp / "eval_results.jsonl",
            "export_path": tmp / "matured_backtest_export.jsonl", "outcome_path": tmp / "outcome_path.jsonl",
            "inst_path": tmp / "inst_ownership_history.json"}


def test_09_stufe2():
    exp, op, inst = make(520)
    with tempfile.TemporaryDirectory() as t:
        tmp = pathlib.Path(t)
        setup(tmp, exp, op, inst, results=[REPL_ROW] + S1_ROWS)
        st = hy.status_s2(**_s2_paths(tmp))
        check("09 Stufe 2 wartet auf Paper C handelbar", st == {"status": "wartet", "fehlt": ["paper_c_handelbar"]}, st)
        line = hy.digest_hook_s2(tmp, auswerten=True, now=NOW, env=ENV_OK, send_push=lambda a, b: None)
        check("09 Digest-Haken schreibt nichts", not _own(tmp / "eval_results.jsonl", "hyp_nov26_s2")
              and "wartet" in line, line)
        _jsonl(tmp / "eval_results.jsonl", [REPL_ROW, {"family": "paper_c_handelbar", "test_id": "x"}])
        check("09 ohne Stufe 1 → wartet", hy.status_s2(**_s2_paths(tmp))["fehlt"] == ["hyp_nov26_s1"])
        _jsonl(tmp / "eval_results.jsonl", [REPL_ROW, {"family": "paper_c_handelbar", "test_id": "x"},
                                            dict(S1_ROWS[0], verdict="Unklar"), S1_ROWS[1], S1_ROWS[2]])
        check("09 k = 0 → kein Lauf", hy.status_s2(**_s2_paths(tmp)) == {"status": "k0"})
        _jsonl(tmp / "eval_results.jsonl", [REPL_ROW, {"family": "paper_c_handelbar", "test_id": "x"}] + S1_ROWS)
        _jsonl(tmp / "matured_backtest_export.jsonl", exp[:499])
        st = hy.status_s2(**_s2_paths(tmp))
        check("09 n = 499 → nicht fällig, nur Zählung", st == {"status": "nicht_faellig", "n": {"hg": 499},
                                                               "n_trigger": 500}, st)
        line = hy.status_line_s2(st)
        check("09 Statuszeile nur Zählung", line == "🧪 Hypothesen Stufe 2: HG n = 499/500", line)


# ── 10 ──────────────────────────────────────────────────────────────────
def _digest(tmp: pathlib.Path):
    spec = importlib.util.spec_from_file_location("_dgst_pch_test", str(ROOT / "scripts" / "health_check_digest.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.ROOT = tmp
    mod.EVAL_AUTORUN_ENABLED = True
    mod.DIGEST_STATE_FILE = tmp / "state.json"
    mod._ntfy_send = lambda *a, **k: True
    return mod


def _run_digest(tmp, now):
    pushes = []
    saved = (pcr._default_push, pch._default_push, hy._default_push, dict(os.environ))
    pcr._default_push = pch._default_push = hy._default_push = lambda a, b: pushes.append(a)
    os.environ.update(ENV_OK)
    os.environ["NTFY_TOPIC"] = ""
    try:
        rc = _digest(tmp).main(now_ts=now, force=True)
    finally:
        pcr._default_push, pch._default_push, hy._default_push = saved[:3]
        os.environ.clear()
        os.environ.update(saved[3])
    return rc, pushes


def test_10_end_to_end():
    exp, op, inst = make(300, seed=5)
    with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as t2:
        tmp, ref = pathlib.Path(t), pathlib.Path(t2)
        setup(tmp, exp, op, inst, results=S1_ROWS)
        pr = setup(ref, exp, op, inst, results=S1_ROWS)
        rc, pushes = _run_digest(tmp, NOW)
        rows = [json.loads(x) for x in (tmp / "eval_results.jsonl").read_text().splitlines()]
        fams = [r.get("family") for r in rows]
        check("10a Digest exit 0", rc == 0, rc)
        check("10a nur die Replikations-Zeile neu", fams == ["hyp_nov26_s1"] * 3 + ["paper_c_replikation"], fams)
        pcr.run_if_due(handover_path=pr["handover_path"], results_path=pr["results_path"],
                       export_path=pr["export_path"], auswerten=True, now=NOW, env=ENV_OK,
                       send_push=lambda a, b: None)
        a = (tmp / "eval_results.jsonl").read_bytes()
        b = (ref / "eval_results.jsonl").read_bytes()
        check("10a Replikations-Zeile byte-gleich zum direkten Aufruf", a == b)
        check("10a genau ein Push (Replikation)", len(pushes) == 1, pushes)
    exp, op, inst = make(560, seed=6)
    with tempfile.TemporaryDirectory() as t:
        tmp = pathlib.Path(t)
        setup(tmp, exp, op, inst, results=S1_ROWS)
        rc, pushes = _run_digest(tmp, NOW)
        fams = [json.loads(x).get("family") for x in (tmp / "eval_results.jsonl").read_text().splitlines()]
        check("10b alle Auslöser: Replikation → handelbar → Stufe 2 je einmal",
              fams == ["hyp_nov26_s1"] * 3 + ["paper_c_replikation", "paper_c_handelbar", "hyp_nov26_s2"], fams)
        check("10b drei Pushes", len(pushes) == 3, pushes)
        before = (tmp / "eval_results.jsonl").read_bytes()
        rc2, pushes2 = _run_digest(tmp, NOW + timedelta(days=1))
        check("10b zweiter Digest-Lauf schreibt nichts", rc2 == 0
              and (tmp / "eval_results.jsonl").read_bytes() == before and not pushes2, pushes2)


# ── 11 ──────────────────────────────────────────────────────────────────
def test_11_bytegleich():
    sha = hashlib.sha256((ROOT / "scripts" / "paper_c_eval.py").read_bytes()).hexdigest()
    check("11 paper_c_eval.py byte-gleich", sha == PAPER_C_EVAL_SHA256, sha)


# ── 12 ──────────────────────────────────────────────────────────────────
# SHA-256 der drei Zeilen (Replikation, handelbar, Stufe 2) aus dem Digest-Lauf
# von test_12, OHNE "sensitivitaet_ohne_jede_watchlist" und ohne
# script_commit_hash — gerechnet mit dem Skript-Stand VOR der zweiten
# Sensitivität (origin/main 17.12.2026, 7580284b) auf denselben Daten.
MAIN_ROWS_SHA256_ALT = "bae0f78a29bfd5ae38d787647ef4695098fa90692ac34b52b952a7cc3fb3cf2d"
NEW_KEY = "sensitivitaet_ohne_jede_watchlist"


def _strip(row: dict) -> dict:
    row = copy.deepcopy(row)
    row.pop(NEW_KEY, None)
    row.pop("script_commit_hash", None)
    if isinstance(row.get("stufe2_zusatz"), dict):
        row["stufe2_zusatz"].pop(NEW_KEY, None)
    return row


def main_rows_sha(rows: list) -> str:
    return hashlib.sha256(json.dumps([_strip(r) for r in rows], sort_keys=True).encode()).hexdigest()


def digest_rows_12() -> list:
    exp, op, inst = make(560, seed=6)
    with tempfile.TemporaryDirectory() as t:
        tmp = pathlib.Path(t)
        setup(tmp, exp, op, inst, results=S1_ROWS)
        _run_digest(tmp, NOW)
        return [json.loads(x) for x in (tmp / "eval_results.jsonl").read_text().splitlines()
                if '"paper_c_' in x or '"hyp_nov26_s2"' in x]


def test_12_zweite_sensitivitaet():
    rows = digest_rows_12()
    fams = [r.get("family") for r in rows]
    check("12 Digest schreibt Replikation, handelbar, Stufe 2", fams == [
        "paper_c_replikation", "paper_c_handelbar", "hyp_nov26_s2"], fams)
    sens = [r.get("stufe2_zusatz", r) for r in rows]
    check("12 jede Zeile trägt beide Sensitivitäten (Autorun-Pfad)",
          all("sensitivitaet_ohne_watchlist" in x and NEW_KEY in x for x in sens), [list(x) for x in sens])
    n_pure = [x["sensitivitaet_ohne_watchlist"]["n_entfernt"] for x in sens]
    n_any = [x[NEW_KEY]["n_entfernt"] for x in sens]
    check("12 zweite entfernt mehr als die erste (Mischeinträge)",
          all(b > a > 0 for a, b in zip(n_pure, n_any)), (n_pure, n_any))
    check("12 Regel-Text + nur berichtet",
          all("auch Mischeinträge" in x[NEW_KEY]["regel"] and x[NEW_KEY]["nur_berichtet"] is True
              and x[NEW_KEY]["aendert_verdikt"] is False for x in sens))
    h = main_rows_sha(rows)
    check("12 Hauptrechnung + erste Sensitivität byte-gleich zum Stand davor", h == MAIN_ROWS_SHA256_ALT, h)
    check("12 Determinismus: zweiter Lauf byte-gleich",
          json.dumps(rows, sort_keys=True) == json.dumps(digest_rows_12(), sort_keys=True))


def main() -> int:
    for fn in (test_01_pin, test_02_03_trigger, test_04_ausschluesse, test_05_06_07,
               test_08_determinismus, test_09_stufe2, test_10_end_to_end, test_11_bytegleich,
               test_12_zweite_sensitivitaet):
        fn()
    if _fails:
        print(f"{len(_fails)} FAIL: {_fails}")
        return 1
    print("Alle Paper-C-handelbar-Tests bestanden.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
