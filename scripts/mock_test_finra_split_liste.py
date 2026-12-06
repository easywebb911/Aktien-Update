#!/usr/bin/env python3
"""Mock-Test FINRA-Split-Liste (E4, 30.11.2026). Ohne Netz, deterministisch.

Fixture nach dem bekannten Bestand (Repo, keine Kurse): RETO mit Kennzeichen zu
den Stichtagen 15.10. und 13.11.2026, DKI zum 30.10.2026."""
from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile
from datetime import date, datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import scripts.finra_split_liste as fs  # noqa: E402

FAILS: list[str] = []


def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


STICHTAGE = ["2026-10-15", "2026-10-30", "2026-11-13", "2026-11-28"]
SPLITS = {
    "2026-10-15": [("RETO", 82685, 1535119), ("AAAA", 1000, 1000)],
    "2026-10-30": [("DKI", 12000, 1715503)],
    "2026-11-13": [("RETO", 101734, 137685), ("BBBB", 50000, 10000)],
}


class Resp:
    def __init__(self, code, data):
        self.status_code = code
        self._d = data
        self.text = json.dumps(data) if data is not None else ""

    def json(self):
        return self._d


def make_post(mode="ok", calls=None):
    def post(url, json=None, timeout=None, headers=None):  # noqa: A002
        if calls is not None:
            calls.append(json)
        cf = {f["fieldName"]: f["fieldValue"] for f in json.get("compareFilters", [])}
        if cf.get("symbolCode") == "AAPL":
            return Resp(200, [{"settlementDate": d, "symbolCode": "AAPL"} for d in STICHTAGE])
        d = cf.get("settlementDate")
        if mode == "rate":
            return Resp(429, None)
        if mode == "ignoriert":
            return Resp(200, [{"settlementDate": d, "symbolCode": "XYZ", "stockSplitFlag": None,
                               "currentShortPositionQuantity": 5}])
        rows = [{"settlementDate": d, "symbolCode": s, "stockSplitFlag": "S",
                 "currentShortPositionQuantity": q, "previousShortPositionQuantity": p,
                 "marketClassCode": "NASDAQ"} for s, q, p in SPLITS.get(d, [])]
        return Resp(200, rows)
    return post


def pub(d: date) -> date:            # vereinfacht: +10 Kalendertage
    from datetime import timedelta
    return d + timedelta(days=10)


TODAY = date(2026, 11, 30)
NOW = datetime(2026, 11, 30, 22, 0, tzinfo=timezone.utc)


def lines(p):
    with open(p, encoding="utf-8") as fh:
        return [json.loads(x) for x in fh if x.strip()]


with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "finra_split_liste.jsonl")
    calls = []
    res = fs.run(path=p, today=TODAY, post_fn=make_post("ok", calls), now_utc=NOW, pub_fn=pub)
    L = lines(p)
    by = {x["stichtag"]: x for x in L}
    check(sorted(by) == ["2026-10-15", "2026-10-30", "2026-11-13"],
          f"Stichtage 15.10./30.10./13.11. geschrieben, 28.11. noch nicht veröffentlicht ({sorted(by)})")
    check(res["uebersprungen"].get("2026-11-28") == "noch_nicht_veroeffentlicht", "28.11. übersprungen mit Grund")
    sym = {k: {s["symbol"]: s for s in v["symbole"]} for k, v in by.items()}
    check("RETO" in sym["2026-10-15"] and "RETO" in sym["2026-11-13"] and "DKI" in sym["2026-10-30"],
          "Ziel: RETO (15.10., 13.11.) und DKI (30.10.) in der Liste")
    check(sym["2026-10-15"]["RETO"]["richtung_hinweis"] == "zusammenlegung_wahrscheinlich"
          and sym["2026-11-13"]["RETO"]["richtung_hinweis"] == "unklar"
          and sym["2026-11-13"]["BBBB"]["richtung_hinweis"] == "teilung_wahrscheinlich"
          and sym["2026-10-15"]["AAAA"]["richtung_hinweis"] == "unklar",
          "Richtungs-Hinweis über Faktor vorher/jetzt (≥3 / ≤1/3 / sonst unklar)")
    check(all(x["schema_v"] == 1 and x["quelle"] == "finra_consolidatedShortInterest" for x in L),
          "Schema und Quelle je Zeile")
    check(len(calls) == 4, f"ein Abruf für Stichtage + je veröffentlichtem Stichtag einer ({len(calls)})")
    raw = open(p, encoding="utf-8").read()
    n_before = len(raw)
    res2 = fs.run(path=p, today=TODAY, post_fn=make_post("ok"), now_utc=NOW, pub_fn=pub)
    check(open(p, encoding="utf-8").read() == raw and not res2["geschrieben"],
          "zweiter Lauf: nichts doppelt (append-only, byte-gleich)")
    check(n_before > 0 and "geschrieben 2026-10-15: 2 Symbole" in fs.log_line(res), f"Logzeile: {fs.log_line(res)}")

with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "x.jsonl")
    res = fs.run(path=p, today=TODAY, post_fn=make_post("ignoriert"), now_utc=NOW, pub_fn=pub)
    check(not os.path.exists(p) and {v for k, v in res["uebersprungen"].items() if k != "2026-11-28"}
          == {"filter_ignoriert_split"},
          "FINRA ignoriert den Filter → nichts geschrieben, Grund im Log")
    res = fs.run(path=p, today=TODAY, post_fn=make_post("rate"), now_utc=NOW, pub_fn=pub)
    check(not os.path.exists(p) and res["stopp"] == "rate_limit" and "kein Retry" in fs.log_line(res),
          "Rate-Limit → sofort Ende, kein Retry, nichts geschrieben")

    def boom(*a, **k):
        raise RuntimeError("netz weg")
    res = fs.run(path=p, today=TODAY, post_fn=boom, now_utc=NOW, pub_fn=pub)
    check(res["fehler"] and not os.path.exists(p), f"Netzfehler: kein Abbruch, nichts geschrieben ({res['fehler']})")

    def big(url, json=None, timeout=None, headers=None):  # noqa: A002
        cf = {f["fieldName"]: f["fieldValue"] for f in json.get("compareFilters", [])}
        if cf.get("symbolCode") == "AAPL":
            return Resp(200, [{"settlementDate": "2026-10-15"}])
        return Resp(200, [{"settlementDate": "2026-10-15", "symbolCode": f"S{i}", "stockSplitFlag": "S"}
                          for i in range(fs.LIMIT)])
    res = fs.run(path=p, today=TODAY, post_fn=big, now_utc=NOW, pub_fn=pub)
    check(res["uebersprungen"].get("2026-10-15") == "abgeschnitten" and not os.path.exists(p),
          "Antwort an der Abruf-Grenze → abgeschnitten, nichts geschrieben")

with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "x.jsonl")

    def empty(url, json=None, timeout=None, headers=None):  # noqa: A002
        cf = {f["fieldName"]: f["fieldValue"] for f in json.get("compareFilters", [])}
        if cf.get("symbolCode") == "AAPL":
            return Resp(200, [{"settlementDate": "2026-10-15"}])
        return Resp(204, None)
    res = fs.run(path=p, today=TODAY, post_fn=empty, now_utc=NOW, pub_fn=pub)
    check(res["uebersprungen"].get("2026-10-15") == "leer_unplausibel" and not os.path.exists(p),
          "leere Antwort → nicht geschrieben, später erneut (kein dauerhaftes „0 Splits“)")
check(fs.richtung(None, 5) == (None, "unklar") and fs.richtung(30, 10)[1] == "zusammenlegung_wahrscheinlich",
      "richtung() pure")

# Konsumenten: nur Workflow und Test (kein Score-/Filter-/Anzeige-Pfad)
users = []
for pth in ROOT.rglob("*"):
    if pth.is_file() and pth.suffix in (".py", ".yml", ".jinja") and ".git" not in pth.parts:
        try:
            if "finra_split_liste" in pth.read_text(encoding="utf-8", errors="ignore"):
                users.append(str(pth.relative_to(ROOT)))
        except OSError:
            pass
allowed = {"scripts/finra_split_liste.py", "scripts/mock_test_finra_split_liste.py",
           "scripts/run_ci_mock_tests.py", ".github/workflows/daily-squeeze-report.yml",
           # Sucher-Schatten (06.12.2026): liest die Split-Richtung als Merkmal einer
           # Schatten-Sammlung (kein Score-/Filter-/Anzeige-Pfad)
           "sucher_schatten.py", "scripts/mock_test_sucher_schatten.py"}
check(set(users) <= allowed, f"Konsumenten nur Workflow/Skript/Tests: {sorted(set(users) - allowed)}")

print()
if FAILS:
    print(f"{len(FAILS)} FEHLER")
    sys.exit(1)
print("OK — alle Checks grün")
