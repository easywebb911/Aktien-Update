"""Mock-Test Sucher-Schatten 1 (sucher_schatten.py), ohne Netz, deterministisch.

Prüft: Regel-Zweige, Plausibilität der FINRA-Antwort (leer / abgeschnitten /
Filter ignoriert / HTTP / Rate-Limit → nichts schreiben), Stichtag nur mit
Veröffentlichung <= D, Gates (Wochenende, Feiertag, Vintage-Guard, kein Bar des
Tages), Doppelschutz nur gegen gültige Zeilen, Privatsphäre-Riegel,
im_yahoo_pool/im_top10, Split-Richtung aus finra_split_liste, Digest-Zeile und
🔴-Warnung, Hook im Tageslauf (fail-soft, nur Mengen, gleiche Uhrzeit),
Workflow-git-add, Konsumenten (nur Digest), keine Folgekurse.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import sucher_schatten as ss  # noqa: E402

FAILS: list[str] = []


def check(cond, label, detail=""):
    print(("  OK  " if cond else "  FAIL ") + label + ("" if cond else f"  → {detail}"))
    if not cond:
        FAILS.append(label)


ET = ZoneInfo("America/New_York")
D = "2026-12-04"
REP = "04.12.2026"
NOW_OK = datetime(2026, 12, 4, 17, 30, tzinfo=ET)


def gate(report_date, bar_date, now_et):
    """Attrappe des Vintage-Guards: vor 16:20 ET am Berichtstag → skip."""
    d = datetime.strptime(report_date, "%d.%m.%Y").date()
    if now_et.date() == d and (now_et.hour, now_et.minute) < (16, 20):
        return "skip", "before_close"
    return "append", None


def trading(d_iso):
    d = date.fromisoformat(d_iso)
    return d.weekday() < 5 and d_iso not in {"2026-11-26", "2026-12-25"}


def pub(sd):
    return sd + timedelta(days=11)   # Attrappe (echt: 7 Handelstage)


def rec(sym, dtc, adv, chg, sd="2026-11-13", cls="NNM", split=None):
    return {"symbolCode": sym, "settlementDate": sd, "marketClassCode": cls,
            "daysToCoverQuantity": dtc, "averageDailyVolumeQuantity": adv,
            "changePercent": chg, "currentShortPositionQuantity": 1000,
            "previousShortPositionQuantity": 800, "changePreviousNumber": 200,
            "stockSplitFlag": split, "revisionFlag": None}


class Resp:
    def __init__(self, code, data):
        self.status_code = code
        self._d = data
        self.text = json.dumps(data) if data is not None else ""

    def json(self):
        return self._d


def make_post(a_rows, b_rows, anchor_dates=("2026-10-30", "2026-11-13", "2026-11-30"),
              codes=None, log=None):
    codes = codes or {}

    def post(url, json=None, timeout=None, headers=None):
        f = json["compareFilters"]
        if log is not None:
            log.append(json)
        if f[0]["fieldName"] == "symbolCode":
            return Resp(codes.get("anker", 200), [{"symbolCode": "AAPL", "settlementDate": d}
                                                   for d in anchor_dates])
        names = {x["fieldName"] for x in f}
        if "changePercent" in names:
            return Resp(codes.get("B", 200), b_rows)
        return Resp(codes.get("A", 200), a_rows)
    return post


A_ROWS = [rec("AAA", 25, 200000, 1), rec("OTCX", 30, 500000, 1, cls="OTC"),
          rec("ETFQ", 40, 900000, 1, cls="ARCA"), rec("BRK.B", 22, 300000, 1),
          rec("BOTH", 21, 150000, 30)]
B_ROWS = [rec("BBB", 6, 120000, 40), rec("BOTH", 21, 150000, 30),
          rec("SPLT", 8, 200000, 60, split="S")]


def run(root, **kw):
    args = dict(report_date=REP, root=root, now_et=NOW_OK, code_sha="abc",
                bar_dates=[D], post_fn=make_post(A_ROWS, B_ROWS), gate_fn=gate,
                is_trading_fn=trading, pub_fn=pub, url="https://x")
    args.update(kw)
    pool = kw.pop("pool", None) if "pool" in kw else None
    return ss.run({"AAA", "ZZZ"} if pool is None else pool, {"AAA"}, **{k: v for k, v in args.items() if k != "pool"})


def rows_of(root, month="2026-12"):
    p = Path(root) / ss.SUCHER_DIR / f"{month}.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


print("1 Regel")
check(ss.zweige(rec("X", 20, 100000, 0)) == ["A"], "A: DTC 20 / ADV 100k (Grenzen inklusiv)")
check(ss.zweige(rec("X", 19.99, 100000, 0)) == [], "DTC knapp unter 20, ohne Aufbau → nichts")
check(ss.zweige(rec("X", 5, 100000, 25)) == ["B"], "B: +25 %, DTC 5 (inklusiv)")
check(ss.zweige(rec("X", 5, 99999, 25)) == [], "ADV < 100k → nichts")
check(ss.zweige(rec("X", 30, 200000, 50)) == ["A", "B"], "beide Zweige")
check(ss.zweige(rec("X", 8, 200000, 60, split="S")) == [], "B ohne Split-Kennzeichen (Veränderung verzerrt)")
check(ss.zweige(rec("X", 30, 200000, 0, split="S")) == ["A"], "A gilt auch mit Split-Kennzeichen")
check(ss.zweige(rec("X", 30, 200000, 0, cls="OTC")) == [] and ss.zweige(rec("X", 30, 200000, 0, cls="ARCA")) == [],
      "nur NNM/SC/NYSE/AMEX")
check(ss.zweige(rec("BRK.B", 30, 200000, 0)) == [] and ss.zweige(rec("ABCDEF", 30, 200000, 0)) == [],
      "Symbol nur 1–5 Großbuchstaben")
check(ss.zweige(rec("X", None, 200000, 0)) == [] and ss.zweige(rec("X", float("nan"), 200000, 0)) == [],
      "DTC fehlt/NaN → nichts (unbekannt ≠ 0)")

print("2 Lauf schreibt")
with tempfile.TemporaryDirectory() as td:
    log: list = []
    res = run(td, post_fn=make_post(A_ROWS, B_ROWS, log=log))
    rows = rows_of(td)
    check(res["status"] == "geschrieben" and [r["ticker"] for r in rows] == ["AAA", "BBB", "BOTH"],
          "nur Regel-Treffer, nach Ticker sortiert", (res, [r["ticker"] for r in rows]))
    check(res["abrufe"] == 3 and len(log) == 3, "genau 3 Abrufe (Anker + 2 Zweige)", res)
    check(all(r["stichtag"] == "2026-11-13" for r in rows),
          "Stichtag = jüngster mit Veröffentlichung <= D (30.11. noch nicht veröffentlicht)")
    a = {r["ticker"]: r for r in rows}
    check(a["AAA"]["im_yahoo_pool"] is True and a["AAA"]["im_top10"] is True
          and a["BBB"]["im_yahoo_pool"] is False and a["BBB"]["im_top10"] is False, "im_yahoo_pool / im_top10")
    check(a["BOTH"]["regel_zweig"] == ["A", "B"], "Ticker in beiden Zweigen: eine Zeile, beide Zweige")
    keys = {"schema_v", "date", "ticker", "run_ts", "berechnet_utc", "quelle", "stichtag",
            "veroeffentlicht", "regel_version", "regel_zweig", "merkmale", "im_yahoo_pool",
            "im_top10", "im_watchlist", "code_sha"}
    check(set(rows[0]) == keys, "Zeilen-Schema", set(rows[0]) ^ keys)
    check(rows[0]["date"] == D and rows[0]["code_sha"] == "abc" and rows[0]["berechnet_utc"] == "2026-12-04T22:30:00Z",
          "date, code_sha, berechnet_utc = Guard-Uhrzeit")
    check(all(x["compareFilters"][0] in ({"compareType": "EQUAL", "fieldName": "settlementDate",
                                           "fieldValue": "2026-11-13"},) for x in log[1:]),
          "Zweig-Abrufe gefiltert auf den Stichtag (kein Massenabruf)")
    raw = (Path(td) / ss.SUCHER_DIR / "2026-12.jsonl").read_bytes()
    res2 = run(td)
    check(res2["status"] == "schon_vorhanden" and (Path(td) / ss.SUCHER_DIR / "2026-12.jsonl").read_bytes() == raw,
          "zweiter gültiger Lauf am selben Tag → nichts (Doppelschutz), Datei byte-gleich", res2)

print("3 Doppelschutz nur gegen gültige Zeilen")
with tempfile.TemporaryDirectory() as td:
    p = Path(td) / ss.SUCHER_DIR / "2026-12.jsonl"
    p.parent.mkdir(parents=True)
    bad = {"date": D, "ticker": "AAA", "berechnet_utc": "2026-12-04T17:01:00Z"}   # 12:01 ET → ungültig
    p.write_text(json.dumps(bad) + "\n", encoding="utf-8")
    res = run(td)
    rows = rows_of(td)
    check(res["status"] == "geschrieben" and res["zeilen"] == 3 and rows[0] == bad,
          "ungültige Bestandszeile blockiert nicht; Bestand unverändert vorne", res)
with tempfile.TemporaryDirectory() as td:
    p = Path(td) / ss.SUCHER_DIR / "2026-12.jsonl"
    p.parent.mkdir(parents=True)
    good = {"date": D, "ticker": "ALT", "stichtag": "2026-10-30", "berechnet_utc": "2026-12-04T22:00:00Z"}
    p.write_text(json.dumps(good) + "\n", encoding="utf-8")
    log = []
    res = run(td, post_fn=make_post(A_ROWS, B_ROWS, log=log))
    check(res["status"] == "schon_vorhanden" and not log and rows_of(td) == [good],
          "gültige Zeile für D (anderer Ticker) → kein Abruf, nichts angehängt (ein Stichtag je Tag)", res)

print("3b Watchlist-Bypass getrennt")
with tempfile.TemporaryDirectory() as td:
    ss.run({"ZZZ"}, set(), watchlist_tickers={"BBB"}, report_date=REP, root=td, now_et=NOW_OK,
           code_sha=None, bar_dates=[D], post_fn=make_post(A_ROWS, B_ROWS), gate_fn=gate,
           is_trading_fn=trading, pub_fn=pub, url="https://x")
    a = {r["ticker"]: r for r in rows_of(td)}
    check(a["BBB"]["im_watchlist"] is True and a["BBB"]["im_yahoo_pool"] is False
          and a["AAA"]["im_watchlist"] is False, "im_watchlist getrennt von im_yahoo_pool", a.get("BBB"))

print("4 Gates → nichts geschrieben")
for lbl, kw, grund in (
        ("Wochenende", {"report_date": "05.12.2026", "bar_dates": ["2026-12-05"]}, "wochenende"),
        ("Feiertag 26.11.", {"report_date": "26.11.2026", "bar_dates": ["2026-11-26"],
                             "now_et": datetime(2026, 11, 26, 17, 30, tzinfo=ET)}, "feiertag"),
        ("Guard lehnt ab (12:01 ET)", {"now_et": datetime(2026, 12, 4, 12, 1, tzinfo=ET)}, "before_close"),
        ("Guard lehnt ab (16:09 ET)", {"now_et": datetime(2026, 12, 4, 16, 9, tzinfo=ET)}, "before_close"),
        ("kein Bar des Tages", {"bar_dates": ["2026-12-03"]}, "kein_bar_des_tages")):
    with tempfile.TemporaryDirectory() as td:
        log = []
        res = run(td, post_fn=make_post(A_ROWS, B_ROWS, log=log), **kw)
        check(res["status"] == "uebersprungen" and res["grund"] == grund and not rows_of(td)
              and not rows_of(td, "2026-11") and not log,
              f"{lbl} → {grund}, kein Abruf, nichts geschrieben", res)

print("5 Fragil: Antwort kaputt → nichts schreiben, kein Retry")
for lbl, post, grund in (
        ("A leer", make_post([], B_ROWS), None),
        ("A abgeschnitten", make_post([rec("AAA", 25, 200000, 1)] * ss.LIMIT, B_ROWS), "zweig_A_abgeschnitten"),
        ("Filter ignoriert (falscher Stichtag)", make_post([rec("AAA", 25, 200000, 1, sd="2026-10-30")], B_ROWS),
         "zweig_A_filter_ignoriert"),
        ("Filter ignoriert (DTC zu klein)", make_post([rec("AAA", 2, 200000, 1)], B_ROWS), "zweig_A_filter_ignoriert"),
        ("B ignoriert Veränderung", make_post(A_ROWS, [rec("BBB", 6, 120000, 3)]), "zweig_B_filter_ignoriert"),
        ("HTTP 500", make_post(A_ROWS, B_ROWS, codes={"B": 500}), "zweig_B_http_500"),
        ("Anker HTTP 403", make_post(A_ROWS, B_ROWS, codes={"anker": 403}), "anker_http_403"),
        ("Rate-Limit", make_post(A_ROWS, B_ROWS, codes={"A": 429}), "rate_limit (kein Retry)"),
        ("kein Stichtag veröffentlicht", make_post(A_ROWS, B_ROWS, anchor_dates=("2026-11-30",)),
         "kein_veroeffentlichter_stichtag"),
        ("beide leer", make_post([], []), "keine_kandidaten")):
    with tempfile.TemporaryDirectory() as td:
        res = run(td, post_fn=post)
        if grund is None:   # A leer, B liefert → schreibt nur B (leere Antwort ist gültig)
            check(res["status"] == "geschrieben" and res["zweig_a"] == 1 and res["zweig_b"] == 2,
                  "A leer (204/[]) ist gültig → nur B-Treffer", res)
            continue
        check(res["status"] == "nicht_geschrieben" and res["grund"] == grund and not rows_of(td),
              f"{lbl} → {grund}, nichts geschrieben", res)
with tempfile.TemporaryDirectory() as td:
    res = run(td, post_fn=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    check(res["status"] == "nicht_geschrieben" and "fehler:RuntimeError" in res["grund"], "Netzfehler → nichts", res)
    res = run(td, gate_fn=lambda *a: (_ for _ in ()).throw(KeyError("g")))
    check(res["status"] == "fehler" and not rows_of(td), "unerwartete Ausnahme → status fehler, raise-frei", res)
    t = [0.0]
    res = run(td, clock=lambda: t.__setitem__(0, t[0] + 30) or t[0])
    check(res["status"] == "nicht_geschrieben" and res["grund"].startswith("budget"), "Zeitbudget → Ende ohne Retry", res)

print("6 Privatsphäre + Split-Richtung")
row = ss.privacy_clean({"ticker": "X", "position_size": 1, "entry_price": 2, "shares": 3,
                        "merkmale": {"token_x": 1, "dtc": 2}})
check(row == {"ticker": "X", "merkmale": {"dtc": 2}}, "Riegel entfernt Positions-/Nutzer-Felder (rekursiv)", row)
with tempfile.TemporaryDirectory() as td:
    (Path(td) / "finra_split_liste.jsonl").write_text(json.dumps({"stichtag": "2026-11-13", "symbole": [
        {"symbol": "RSX", "faktor_vorher_jetzt": 10.0, "richtung_hinweis": "zusammenlegung_wahrscheinlich"}]}) + "\n",
        encoding="utf-8")
    res = run(td, post_fn=make_post([rec("RSX", 25, 200000, 1, split="S"), rec("UNK", 25, 200000, 1, split="S")], []))
    a = {r["ticker"]: r["merkmale"] for r in rows_of(td)}
    check(a["RSX"]["split_richtung"] == "zusammenlegung_wahrscheinlich" and a["RSX"]["split_faktor"] == 10.0
          and a["UNK"]["split_richtung"] == "nicht_in_split_liste", "Split-Richtung aus finra_split_liste", a)

print("7 Digest")
with tempfile.TemporaryDirectory() as td:
    check("noch keine Zeile" in ss.digest_line(td), "vor dem Start: Hinweis")
    bh = Path(td) / "bh.json"
    bh.write_text(json.dumps([{"date": "04.12.2026"}, {"date": "07.12.2026"}, {"date": "08.12.2026"},
                              {"date": "09.12.2026"}]), encoding="utf-8")
    check(ss.warn_line(td, bh) is None, "vor dem Start keine Warnung")
    run(td)
    dl = ss.digest_line(td)
    check("läuft · letzter Tag 04.12. (Stichtag 13.11.)" in dl and "(A 2 · B 2)" in dl and "davon nicht im Yahoo-Kreis 2" in dl, "Digest-Wortlaut", dl)
    w = ss.warn_line(td, bh)
    check(w and w.startswith("🔴") and "07.12., 08.12., 09.12." in w, "3 Postclose-Tage ohne Zeile → 🔴", w)
    bh.write_text(json.dumps([{"date": "04.12.2026"}, {"date": "07.12.2026"}, {"date": "08.12.2026"}]), encoding="utf-8")
    check(ss.warn_line(td, bh) is None, "erst 2 Tage ohne Zeile → noch keine Warnung")

print("8 Verdrahtung und Konsumenten")
gr = (ROOT / "generate_report.py").read_text(encoding="utf-8")
i = gr.index("import sucher_schatten as _sucher_schatten")
blk = gr[i - 600:i + 900]
check("now_et=_vg_now_et" in blk and gr.index("_pool_schatten.run(") < i,
      "Hook nach Pool-Schatten, gleiche Guard-Uhrzeit (#773)")
check('{c.get("ticker") for c in enriched if not c.get("manual_personal")}' in blk
      and '{s.get("ticker") for s in top10}' in blk and "watchlist_tickers=" in blk,
      "Hook übergibt nur Ticker-Mengen, Yahoo-Kreis ohne Watchlist-Bypass")
check("except Exception as _ss_exc" in blk, "Hook fail-soft")
wf = (ROOT / ".github/workflows/daily-squeeze-report.yml").read_text(encoding="utf-8")
check("git add sucher_schatten/" in wf, "Tageslauf committet sucher_schatten/")
users = []
for p in ROOT.rglob("*.py"):
    # fenster_riegel.py / lint_fenster_riegel.py (11.12.2026): nennen den Namen nur
    # als gesperrte Quelle des Riegels §7·0b, lesen keine Datei.
    if ".git" in p.parts or p.name.startswith("mock_test_") or p.name in (
            "sucher_schatten.py", "run_ci_mock_tests.py", "fenster_riegel.py",
            "lint_fenster_riegel.py"):
        continue
    if "sucher_schatten" in p.read_text(encoding="utf-8", errors="ignore"):
        users.append(str(p.relative_to(ROOT)))
check(sorted(users) == ["generate_report.py", "scripts/health_check_digest.py"],
      "Konsumenten: nur Tageslauf-Hook (schreibt) und Digest (liest)", users)
src = (ROOT / "sucher_schatten.py").read_text(encoding="utf-8")
check(not re.search(r"yfinance|yf\.|return_\d|forward_|outcome_path|max_gain", src),
      "keine Folgekurse/Renditen/Treffer im Modul (§7·0b)")

print()
if FAILS:
    print(f"{len(FAILS)} FEHLER: {FAILS}")
    sys.exit(1)
print("OK — alle Checks grün")
