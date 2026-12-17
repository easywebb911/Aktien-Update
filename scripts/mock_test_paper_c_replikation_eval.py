"""Mock-Tests für scripts/paper_c_replikation_eval.py (PR A, 11.12.2026).

Nur künstliche Daten bzw. die eingecheckte Fixture des ersten Paper-C-Laufs
(altes Fenster 21.07.–23.10.2026, längst ausgewertet). Kein Netz, keine
Blindfenster-Daten aus dem echten Export.

Abgedeckt:
  1  Pin = echter Block in SESSION_HANDOVER.md (MD5), Werte genau einmal lesbar
  2  n = 299 → „nicht fällig“, nichts geschrieben, kein Ergebniswert im Status
  3  n = 300 → genau ein Lauf, eine Zeile, Push mit Verdikt; danach „gesperrt“
  4  Doppellauf-Einträge (FUBO 07.12., CCCC/DFH 09.12.) zählen nicht
  5  Dedup, Prädiktor fehlt, max_gain fehlt, Einstieg < 24.10. — je gezählt
  6  auswerten=False bei erreichtem Auslöser → „fällig“, nichts geschrieben
  7  Lauf-Ort-Guard: ohne GitHub-Actions/main → Abbruch, nichts geschrieben
  8  MD5-Abweichung → Abbruch
  9  Riegel sagt Nein → Abbruch vor jedem Zielfeld-Zugriff
 10  Verdikt-Tabelle
 11  digest_hook raise-frei; Statuszeilen ohne Ergebniswerte
 12  paper_c_eval.py byte-gleich (SHA-256) + erster Lauf aus Fixture byte-gleich
 13  Sensitivität ohne Watchlist (Technische Notiz 16.12.2026): nur
     source_pools == ['manual'] entfällt, Mischeinträge bleiben; nur berichtet;
     Hauptrechnung byte-gleich zum Stand vor der Änderung (Hash, alt == neu);
     Gegenprobe: Sensitivität = Hauptrechnung auf der Stichprobe ohne diese Zeilen;
     erste Sensitivität byte-gleich zum Stand vor der zweiten (Hash)
 14  Zweite Sensitivität (Technische Notiz 17.12.2026): ohne JEDEN Eintrag mit
     'manual' in source_pools (auch Mischeinträge); Gegenprobe; Determinismus;
     Autorun-Pfad digest_hook → eval_results trägt beide Sensitivitäten
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import pathlib
import random
import shutil
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import config  # noqa: E402
import fenster_riegel  # noqa: E402
import freeze_eval  # noqa: E402
import paper_c_eval as pc  # noqa: E402
import paper_c_replikation_eval as pcr  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "paper_c_erstlauf"
PAPER_C_EVAL_SHA256 = "dfacd88b5cb8e305d860f71cf7e2e5c000493233fa40b7879ce71e7767c64a7d"
ENV_OK = {"GITHUB_ACTIONS": "true", "GITHUB_REF": "refs/heads/main"}
NOW = datetime(2026, 12, 23, 3, 0, tzinfo=timezone.utc)

_fails: list[str] = []


def check(name: str, ok: bool, detail="") -> None:
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" — {detail}"))
    if not ok:
        _fails.append(name)


def _trading_days(start: date, n: int) -> list[date]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def _rows(n: int, *, seed: int = 7, start: date = date(2026, 10, 26)) -> list[dict]:
    """n künstliche forward-Zeilen, 10 je Tag, Momentum hängt leicht am Treffer."""
    rng = random.Random(seed)
    days = _trading_days(start, n // 10 + 2)
    rows = []
    for i in range(n):
        d = days[i // 10]
        hit = rng.random() < 0.3
        rows.append({
            "ticker": f"T{i:04d}", "date": d.strftime("%d.%m.%Y"), "provenance": "forward",
            "entry_price": 5.0 + (i % 7), "market_regime": ("bull", "neutral", "bear")[i % 3],
            "entry_past_return_5d": rng.gauss(4.0 if hit else 0.0, 5.0),
            "max_gain_pct": 35.0 + rng.random() * 20 if hit else rng.random() * 25,
            "max_gain_pct_net": 30.0 if hit else 10.0,
        })
    return rows


def _write_export(path: pathlib.Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def _setup(tmp: pathlib.Path, rows: list[dict]) -> dict:
    block = pcr.extract_freeze_block((ROOT / "SESSION_HANDOVER.md").read_text(encoding="utf-8"))
    (tmp / "handover.md").write_text("# Kopf\n\n" + block + "\n### Nächster Abschnitt\n",
                                     encoding="utf-8")
    _write_export(tmp / "export.jsonl", rows)
    (tmp / "results.jsonl").write_text(
        json.dumps({"family": "paper_c", "test_id": "paper_c_gipfel", "verdict": "Beleg"}) + "\n",
        encoding="utf-8")
    return {"handover_path": tmp / "handover.md", "results_path": tmp / "results.jsonl",
            "export_path": tmp / "export.jsonl"}


def test_01_pin():
    text = (ROOT / "SESSION_HANDOVER.md").read_text(encoding="utf-8")
    block = pcr.extract_freeze_block(text)
    md5 = hashlib.md5(block.encode("utf-8")).hexdigest()
    check("01 MD5-Pin = echter Block", md5 == pcr.FREEZE_BLOCK_MD5, md5)
    with tempfile.TemporaryDirectory() as t:
        p = _setup(pathlib.Path(t), [])
        params = pcr.read_freeze(p["handover_path"])
    check("01 Werte aus dem Block",
          params["n_trigger"] == 300 and params["peak_threshold"] == 30.0
          and params["floor"] == 40 and params["alpha"] == 0.05
          and params["bootstrap_n"] == 2000 and params["bootstrap_seed"] == 42
          and params["regime_min"] == 30 and params["date_from"] == date(2026, 10, 24)
          and params["provenance"] == "forward" and params["net_threshold"] == 30.0, params)


def test_02_03_trigger():
    with tempfile.TemporaryDirectory() as t:
        tmp = pathlib.Path(t)
        p = _setup(tmp, _rows(299))
        before = p["results_path"].read_bytes()
        pushes = []
        st = pcr.run_if_due(**p, auswerten=True, now=NOW, env=ENV_OK,
                            send_push=lambda a, b: pushes.append((a, b)))
        check("02 n=299 → nicht fällig", st == {"status": "nicht_faellig", "n": 299, "n_trigger": 300}, st)
        check("02 nichts geschrieben, kein Push",
              p["results_path"].read_bytes() == before and not pushes)
        _write_export(p["export_path"], _rows(300))
        st = pcr.run_if_due(**p, auswerten=True, now=NOW, env=ENV_OK,
                            send_push=lambda a, b: pushes.append((a, b)))
        lines = p["results_path"].read_text(encoding="utf-8").splitlines()
        own = [json.loads(x) for x in lines if '"paper_c_replikation"' in x]
        check("03 n=300 → ausgewertet", st["status"] == "ausgewertet" and st["n"] == 300, st)
        check("03 genau eine Zeile", len(own) == 1 and own[0]["test_id"] == pcr.TEST_ID, len(own))
        check("03 Zeile vollständig",
              own and own[0]["n_used"] == 300 and own[0]["verdict"] in pc.VERDICT_LABELS
              and own[0]["confirmatory_tests_total"] == 2
              and own[0]["freeze_block_md5"] == pcr.FREEZE_BLOCK_MD5
              and own[0]["bootstrap_seed"] == 42 and own[0]["bootstrap_n"] == 2000
              and own[0]["naht_fix_b"]["nur_berichtet"] is True, own[:1])
        check("03 ein Push, nur Verdikt",
              len(pushes) == 1 and "auc" not in pushes[0][1].lower()
              and own and own[0]["verdict"] in pushes[0][1], pushes)
        after = p["results_path"].read_bytes()
        st2 = pcr.run_if_due(**p, auswerten=True, now=NOW, env=ENV_OK,
                             send_push=lambda a, b: pushes.append((a, b)))
        check("03 zweiter Aufruf → gesperrt, nichts geschrieben",
              st2["status"] == "gesperrt" and p["results_path"].read_bytes() == after
              and len(pushes) == 1, st2)
        h = p["handover_path"]
        h.write_text(h.read_text(encoding="utf-8").replace("n ≥ 300", "n ≥ 301"), encoding="utf-8")
        st3 = pcr.run_if_due(**p, auswerten=True, now=NOW, env=ENV_OK)
        check("03 nach Block-Nachtrag zeigt der Status weiter das Verdikt",
              st3["status"] == "gesperrt" and st3["verdict"] == own[0]["verdict"]
              and p["results_path"].read_bytes() == after, st3)


def test_04_05_ausschluesse():
    rows = _rows(300)
    extra = []
    for tk, dt in sorted(pcr.DOPPELLAUF):
        extra.append(dict(rows[0], ticker=tk, date=dt))
    extra.append(dict(rows[1]))                                   # Dublette (ticker, date)
    extra.append(dict(rows[2], ticker="NOEPR", entry_past_return_5d=None))
    extra.append(dict(rows[3], ticker="NOMG", max_gain_pct=float("nan")))
    extra.append(dict(rows[4], ticker="ALT", date="23.10.2026"))
    extra.append(dict(rows[5], ticker="BACK", provenance="backfill"))
    base = rows[:299]
    with tempfile.TemporaryDirectory() as t:
        p = _setup(pathlib.Path(t), base + extra)
        params = pcr.read_freeze(p["handover_path"])
        s = pcr.load_sample(p["export_path"], params)
        check("04 Doppellauf gezählt und raus", s["n_doppellauf"] == 3, s["n_doppellauf"])
        check("05 Prädiktor/Ziel fehlt gezählt",
              s["n_epr_missing"] == 1 and s["n_target_missing"] == 1, s)
        check("05 Dedup, Fenster und provenance",
              s["n_window"] == 299 + 3 + 2 and len(s["used"]) == 299, (s["n_window"], len(s["used"])))
        st = pcr.run_if_due(**p, auswerten=True, now=NOW, env=ENV_OK)
        check("04 Ausschlüsse heben n nicht über den Auslöser", st["status"] == "nicht_faellig", st)


def test_06_07_08():
    with tempfile.TemporaryDirectory() as t:
        p = _setup(pathlib.Path(t), _rows(310))
        before = p["results_path"].read_bytes()
        st = pcr.run_if_due(**p, auswerten=False, now=NOW, env=ENV_OK)
        check("06 auswerten=False → fällig, nichts geschrieben",
              st == {"status": "faellig", "n": 310, "n_trigger": 300}
              and p["results_path"].read_bytes() == before, st)
        try:
            pcr.run_if_due(**p, auswerten=True, now=NOW, env={})
            check("07 Lauf-Ort-Guard", False, "kein Abbruch")
        except pcr.ReplikationAbort:
            check("07 Lauf-Ort-Guard → Abbruch, nichts geschrieben",
                  p["results_path"].read_bytes() == before)
        h = p["handover_path"]
        h.write_text(h.read_text(encoding="utf-8").replace("n ≥ 300", "n ≥ 299"), encoding="utf-8")
        try:
            pcr.run_if_due(**p, auswerten=True, now=NOW, env=ENV_OK)
            check("08 MD5-Abweichung", False, "kein Abbruch")
        except pcr.ReplikationAbort as exc:
            check("08 MD5-Abweichung → Abbruch", "MD5" in str(exc), str(exc))


def test_09_riegel():
    seen = []
    orig = fenster_riegel.folgekurse_erlaubt

    class Spy(dict):
        def get(self, k, default=None):
            if k == "max_gain_pct":
                seen.append(k)
            return super().get(k, default)

    try:
        fenster_riegel.folgekurse_erlaubt = lambda *a, **k: False
        with tempfile.TemporaryDirectory() as t:
            p = _setup(pathlib.Path(t), _rows(310))
            params = pcr.read_freeze(p["handover_path"])
            orig_read = pcr.hc._read_matured_export_rows
            pcr.hc._read_matured_export_rows = lambda path: (0, [Spy(r) for r in _rows(310)])
            try:
                pcr.load_sample(p["export_path"], params)
                check("09 Riegel Nein → Abbruch", False, "kein Abbruch")
            except pcr.ReplikationAbort as exc:
                check("09 Riegel Nein → Abbruch", "Riegel" in str(exc), str(exc))
            finally:
                pcr.hc._read_matured_export_rows = orig_read
        check("09 kein Zielfeld-Zugriff vor dem Riegel", not seen, seen)
    finally:
        fenster_riegel.folgekurse_erlaubt = orig


def test_10_verdikt():
    v = pcr.verdict_for
    check("10 Floor", v(False, True, True, "plausibel")[0] == "nicht auswertbar")
    check("10 Beleg", v(True, True, True, "plausibel")[0] == "Beleg")
    check("10 bedingt", v(True, True, True, "nicht_pruefbar")[0] == "bedingt")
    check("10 Unklar Regime", v(True, True, True, "widerlegt")[0] == "Unklar")
    check("10 Unklar p", v(True, False, True, "plausibel")[0] == "Unklar")
    check("10 Unklar CI", v(True, True, False, "plausibel")[0] == "Unklar")


def test_11_digest():
    with tempfile.TemporaryDirectory() as t:
        line = pcr.digest_hook(pathlib.Path(t), auswerten=True)
    check("11 digest_hook raise-frei", line.startswith("⚠"), line)
    check("11 Zählzeile", pcr.status_line({"status": "nicht_faellig", "n": 210, "n_trigger": 300})
          == "🧪 Paper C Replikation: n = 210/300")
    check("11 Verdiktzeile", "ausgewertet: Unklar" in pcr.status_line(
        {"status": "gesperrt", "verdict": "Unklar", "n": 300, "n_trigger": 300}))


def test_12_erstlauf():
    sha = hashlib.sha256((ROOT / "scripts" / "paper_c_eval.py").read_bytes()).hexdigest()
    check("12 paper_c_eval.py byte-gleich", sha == PAPER_C_EVAL_SHA256, sha)
    with tempfile.TemporaryDirectory() as t:
        tmp = pathlib.Path(t)
        (tmp / "export.jsonl").write_bytes(gzip.decompress((FIX / "export_fenster.jsonl.gz").read_bytes()))
        (tmp / "handover.md").write_text((FIX / "block.md").read_text(encoding="utf-8")
                                         + "\n### Nächster Abschnitt\n", encoding="utf-8")
        shutil.copy(FIX / "results_vorher.jsonl", tmp / "re.jsonl")
        stored = [json.loads(x) for x in (FIX / "results_nachher.jsonl").read_text(encoding="utf-8").splitlines()
                  if '"family": "paper_c"' in x]
        params = pc.read_freeze(tmp / "handover.md")
        tb = pc.check_lock(tmp / "re.jsonl")
        used, exc = pc._load_sample(tmp / "export.jsonl", params)
        orig = freeze_eval._git_commit_hash
        freeze_eval._git_commit_hash = lambda: stored[0]["script_commit_hash"]
        try:
            rows = pc.evaluate(used, exc, params,
                               now=datetime.fromisoformat(stored[0]["evaluated_at"]),
                               tests_before=tb)
        finally:
            freeze_eval._git_commit_hash = orig
        freeze_eval._append_results(str(tmp / "re.jsonl"), rows)
        same = (tmp / "re.jsonl").read_bytes() == (FIX / "results_nachher.jsonl").read_bytes()
    check("12 erster Paper-C-Lauf reproduziert byte-gleich", same)


# Hash der Ergebniszeile OHNE "sensitivitaet_ohne_watchlist", gerechnet mit dem
# Skript-Stand VOR der Änderung (origin/main 16.12.2026, Commit 2a1d4c5) auf
# _tagged_rows(): beweist, dass die Hauptrechnung unverändert bleibt.
MAIN_ROW_SHA256_ALT = "f7a081e1ad48b1b5ac8d71eeb4c1213f225ab2bc2a8942505063b80e14e0aeb5"
# Hash von "sensitivitaet_ohne_watchlist" (erste Sensitivität), gerechnet mit dem
# Skript-Stand VOR der zweiten Sensitivität (origin/main 17.12.2026, 7580284b)
# auf _tagged_rows(): die erste Sensitivität bleibt byte-gleich.
SENS1_SHA256_ALT = "8157c06ac2d9eaa5c2a28521b98ec83f19518373b8dbf8c7211c4cc1565654c6"


def _tagged_rows() -> list[dict]:
    rows = _rows(320)
    for i, r in enumerate(rows):
        if i % 25 == 0:
            r["source_pools"] = ["manual"]
        elif i % 31 == 0:
            r["source_pools"] = ["manual", "yahoo_most_shorted_stocks"]
        elif i % 7:
            r["source_pools"] = ["yahoo_small_cap_gainers"]
        # sonst: Feld fehlt (Altzeile ohne source_pools)
    return rows


def test_13_sensitivitaet():
    rows = _tagged_rows()
    orig = freeze_eval._git_commit_hash
    freeze_eval._git_commit_hash = lambda: "fest"
    try:
        with tempfile.TemporaryDirectory() as t:
            tmp = pathlib.Path(t)
            p = _setup(tmp, rows)
            params = pcr.read_freeze(p["handover_path"])
            sample = pcr.load_sample(p["export_path"], params)
            row = pcr.evaluate(sample, params, now=NOW, tests_before=1)
            used = sample["used"]
            n_pure = sum(1 for r in used if r.get("source_pools") == ["manual"])
            n_mixed = sum(1 for r in used if "manual" in (r.get("source_pools") or [])
                          and r.get("source_pools") != ["manual"])
            n_nofield = sum(1 for r in used if "source_pools" not in r)
            sens = row.get("sensitivitaet_ohne_watchlist") or {}
            check("13 Testdaten haben alle drei Arten", n_pure > 0 and n_mixed > 0 and n_nofield > 0,
                  (n_pure, n_mixed, n_nofield))
            check("13 nur ['manual'] entfällt, Mischeinträge bleiben",
                  sens.get("n_entfernt") == n_pure and sens.get("n_used") == len(used) - n_pure
                  and sens.get("n_ohne_source_pools_feld") == n_nofield, sens)
            check("13 nur berichtet, ändert kein Verdikt",
                  sens.get("nur_berichtet") is True and sens.get("aendert_verdikt") is False, sens)
            check("13 Hauptrechnung behält die Watchlist-Zeilen", row["n_used"] == len(used), row["n_used"])
            main = dict(row)
            main.pop("sensitivitaet_ohne_watchlist")
            main.pop("sensitivitaet_ohne_jede_watchlist", None)
            h = hashlib.sha256(json.dumps(main, sort_keys=True).encode()).hexdigest()
            check("13 Hauptrechnung byte-gleich zum Stand vor der Änderung", h == MAIN_ROW_SHA256_ALT, h)
            reduced = dict(sample, used=[r for r in used if r.get("source_pools") != ["manual"]])
            ref = pcr.evaluate(reduced, params, now=NOW, tests_before=1)
            check("13 Gegenprobe: Sensitivität = Hauptrechnung ohne diese Zeilen",
                  sens.get("auc") == ref["statistic"]["auc"] and sens.get("ci_lo") == ref["statistic"]["ci_lo"]
                  and sens.get("ci_hi") == ref["statistic"]["ci_hi"]
                  and (sens.get("n_a"), sens.get("n_b")) == (ref["n_a"], ref["n_b"]), (sens, ref["statistic"]))
            check("13 Gegenprobe: mit Watchlist-Zeilen anders gezählt",
                  (sens.get("n_a"), sens.get("n_b")) != (row["n_a"], row["n_b"]), (sens, row["n_a"], row["n_b"]))
            check("13 Push nennt keine Kennzahl", "auc" not in pcr.push_body(row).lower())
            h1 = hashlib.sha256(json.dumps(sens, sort_keys=True).encode()).hexdigest()
            check("13 erste Sensitivität byte-gleich zum Stand vor der zweiten", h1 == SENS1_SHA256_ALT, h1)
    finally:
        freeze_eval._git_commit_hash = orig


def test_14_zweite_sensitivitaet():
    """Technische Notiz 17.12.2026: ohne JEDEN Eintrag mit 'manual' in source_pools."""
    rows = _tagged_rows()
    orig = freeze_eval._git_commit_hash
    freeze_eval._git_commit_hash = lambda: "fest"
    try:
        with tempfile.TemporaryDirectory() as t:
            tmp = pathlib.Path(t)
            p = _setup(tmp, rows)
            params = pcr.read_freeze(p["handover_path"])
            sample = pcr.load_sample(p["export_path"], params)
            row = pcr.evaluate(sample, params, now=NOW, tests_before=1)
            again = pcr.evaluate(pcr.load_sample(p["export_path"], params), params, now=NOW, tests_before=1)
            used = sample["used"]
            n_any = sum(1 for r in used if config.SOURCE_POOL_MANUAL in (r.get("source_pools") or []))
            n_pure = sum(1 for r in used if r.get("source_pools") == ["manual"])
            n_nofield = sum(1 for r in used if "source_pools" not in r)
            s2 = row.get("sensitivitaet_ohne_jede_watchlist") or {}
            check("14 Schreibweise = config.SOURCE_POOL_MANUAL", config.SOURCE_POOL_MANUAL == "manual")
            check("14 reine UND gemischte Watchlist-Einträge entfallen",
                  n_any > n_pure and s2.get("n_entfernt") == n_any
                  and s2.get("n_used") == len(used) - n_any
                  and s2.get("n_ohne_source_pools_feld") == n_nofield, (n_any, n_pure, s2))
            check("14 eigener Regel-Text", "auch Mischeinträge" in (s2.get("regel") or "")
                  and "17.12.2026" in s2.get("regel", ""), s2.get("regel"))
            check("14 nur berichtet, ändert kein Verdikt",
                  s2.get("nur_berichtet") is True and s2.get("aendert_verdikt") is False)
            reduced = dict(sample, used=[r for r in used
                                         if config.SOURCE_POOL_MANUAL not in (r.get("source_pools") or [])])
            ref = pcr.evaluate(reduced, params, now=NOW, tests_before=1)
            check("14 Gegenprobe: = Hauptrechnung ohne alle Watchlist-Zeilen",
                  s2.get("auc") == ref["statistic"]["auc"] and s2.get("ci_lo") == ref["statistic"]["ci_lo"]
                  and s2.get("ci_hi") == ref["statistic"]["ci_hi"]
                  and (s2.get("n_a"), s2.get("n_b")) == (ref["n_a"], ref["n_b"]), (s2, ref["statistic"]))
            check("14 erste Sensitivität unberührt (nur ['manual'] entfällt)",
                  row["sensitivitaet_ohne_watchlist"]["n_entfernt"] == n_pure)
            check("14 Determinismus: gleiche Eingabe → byte-gleiche Zeile",
                  json.dumps(row, sort_keys=True) == json.dumps(again, sort_keys=True))
            # Ziel-Mechanik: echter Autorun-Pfad digest_hook → run_if_due → eval_results.
            root = tmp / "root"
            root.mkdir()
            for name, src in (("SESSION_HANDOVER.md", p["handover_path"]),
                              ("eval_results.jsonl", p["results_path"]),
                              ("matured_backtest_export.jsonl", p["export_path"])):
                shutil.copy(src, root / name)
            saved_push, saved_env = pcr._default_push, dict(os.environ)
            pcr._default_push = lambda a, b: None
            os.environ.update({"GITHUB_ACTIONS": "true", "GITHUB_REF": "refs/heads/main"})
            try:
                line = pcr.digest_hook(root, auswerten=True, now=NOW)
            finally:
                pcr._default_push = saved_push
                os.environ.clear()
                os.environ.update(saved_env)
            own = [json.loads(x) for x in (root / "eval_results.jsonl").read_text(encoding="utf-8").splitlines()
                   if '"paper_c_replikation"' in x]
            check("14 Autorun-Pfad: Zeile trägt beide Sensitivitäten",
                  "ausgewertet" in line and len(own) == 1
                  and own[0]["sensitivitaet_ohne_watchlist"]["n_entfernt"] == n_pure
                  and own[0]["sensitivitaet_ohne_jede_watchlist"]["n_entfernt"] == n_any, (line, own[:1]))
    finally:
        freeze_eval._git_commit_hash = orig


def main() -> int:
    for fn in (test_01_pin, test_02_03_trigger, test_04_05_ausschluesse, test_06_07_08,
               test_09_riegel, test_10_verdikt, test_11_digest, test_12_erstlauf,
               test_13_sensitivitaet, test_14_zweite_sensitivitaet):
        fn()
    if _fails:
        print(f"{len(_fails)} Test(s) rot: {_fails}")
        return 1
    print("Alle Paper-C-Replikation-Tests bestanden.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
