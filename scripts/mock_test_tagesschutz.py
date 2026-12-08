"""Mock-Test Tagesschutz Postclose (Easy-Entscheid 08.12.2026).

Anlass 07.12.2026: Nachhol-Lauf 05:31 UTC schrieb 10 Backtest-Einträge, der
verspätete Zeitplan-Lauf 07:16 UTC (andere Top-10) hängte FUBO als 11. an —
ebenso in suw_daily.jsonl. Ohne Netz.

 1  _append_backtest_entries: zweiter gültiger Lauf mit abweichender Top-10
    hängt für denselben Tag nichts an (Datei-Einträge unverändert).
 2  Gegenprobe: ein neuer Tag schreibt normal; Bootstrap-Einträge desselben
    Datums blockieren nicht.
 3  Gegenprobe alter Code (Schutz nur (ticker, date)) hätte angehängt.
 4  suw_daily.append_daily: Tag mit gültigen Zeilen → 0 Zeilen für neue Ticker;
    ungültige Bestandszeilen (Vintage-Guard verwirft) blockieren den Tag NICHT.
"""
from __future__ import annotations

import json
import math
import os
import pathlib
import shutil
import sys
import tempfile
import types
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

for _m in ("yfinance", "bs4", "deep_translator", "lxml", "pandas"):
    if _m not in sys.modules:
        sys.modules[_m] = types.ModuleType(_m)
sys.modules["yfinance"].download = lambda *a, **k: None
sys.modules["yfinance"].Ticker = lambda *a, **k: None
sys.modules["bs4"].BeautifulSoup = lambda *a, **k: None
sys.modules["deep_translator"].GoogleTranslator = lambda *a, **k: type(
    "T", (), {"translate": staticmethod(lambda s: s)})()

import backtest_history as bh  # noqa: E402
import treffer_score as ts  # noqa: E402

ET = ZoneInfo("America/New_York")
_fails: list[str] = []


def check(name, cond, detail=""):
    print(f"  {'OK ' if cond else 'FAIL'} {name}" + ("" if cond else f" — {str(detail)[:300]}"))
    if not cond:
        _fails.append(name)


def _safe_float():
    src = (ROOT / "generate_report.py").read_text(encoding="utf-8")
    start = src.index("def _safe_float(")
    end = src.index("\n\n\n", start)
    ns = {"math": math}
    exec(compile(src[start:end], "<safe_float>", "exec"), ns)
    return ns["_safe_float"]


SF = _safe_float()


def _stock(t, bar):
    return {"ticker": t, "score": 70.0, "price": 10.0, "short_float": 25.0,
            "short_ratio": 5.0, "rel_volume": 2.4, "float_shares": 1e8,
            "avg_vol_20d": 1e6, "hist_5d": [], "score_trend_bonus_pts": 0.0,
            "agent_boost_factor": 1.0, "finra_bonus_pts": 0.0,
            "short_float_source": "yfinance",
            "finra_data": {"trend": "no_data", "history": [], "si_trend_source": "finra"},
            "sparkline_view": None, "bar_date": bar}


def _append(tmp, rd, bar, now_et, tickers):
    cwd = os.getcwd()
    os.chdir(tmp)
    old = bh.BACKTEST_MAX_DAYS
    bh.BACKTEST_MAX_DAYS = 100000
    try:
        return bh._append_backtest_entries(
            [_stock(t, bar) for t in tickers], rd, pool_size=len(tickers),
            compute_sub_scores_fn=lambda s: {"struct": 0, "catalyst": 0, "timing": 0},
            safe_float_fn=SF, now_et=now_et)
    finally:
        bh.BACKTEST_MAX_DAYS = old
        os.chdir(cwd)


def _fresh(history=None):
    tmp = tempfile.mkdtemp(prefix="mock_tagesschutz_")
    with open(os.path.join(tmp, "agent_signals.json"), "w") as fh:
        json.dump({"signals": {}}, fh)
    with open(os.path.join(tmp, "backtest_history.json"), "w") as fh:
        json.dump(history or [], fh)
    return tmp


def _read(tmp):
    with open(os.path.join(tmp, "backtest_history.json"), encoding="utf-8") as fh:
        return json.load(fh)


def test_backtest():
    print("1–3 Backtest-Tagesschutz")
    flags = ("BACKTEST_ENABLED", "SSR_RESTRICTION_ENABLED", "MATERIAL_8K_ENABLED",
             "WIKI_ATTENTION_ENABLED")
    orig = {k: getattr(bh, k) for k in flags}
    bh.BACKTEST_ENABLED = True
    for k in flags[1:]:
        setattr(bh, k, False)
    first = ["WFF", "POAS", "PCT"]
    second = ["WFF", "POAS", "FUBO"]          # abweichende Top-10 wie am 07.12.
    try:
        tmp = _fresh()
        try:
            n1 = _append(tmp, "07.12.2026", "2026-12-07",
                         datetime(2026, 12, 8, 0, 31, tzinfo=ET), first)
            n2 = _append(tmp, "07.12.2026", "2026-12-07",
                         datetime(2026, 12, 8, 2, 16, tzinfo=ET), second)
            rows = _read(tmp)
            check("erster Lauf schreibt 3", n1 == 3, n1)
            check("zweiter gültiger Lauf (FUBO neu): 0 angehängt", n2 == 0, n2)
            check("Tag hat weiter genau die 3 Einträge des ersten Laufs",
                  sorted(r["ticker"] for r in rows if r["date"] == "07.12.2026") == sorted(first),
                  [r["ticker"] for r in rows])
            check("keine FUBO-Zeile", all(r["ticker"] != "FUBO" for r in rows))
            n3 = _append(tmp, "08.12.2026", "2026-12-08",
                         datetime(2026, 12, 8, 17, 0, tzinfo=ET), second)
            check("Gegenprobe: neuer Tag schreibt normal", n3 == 3, n3)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        boot = [{"date": "07.12.2026", "ticker": "OLD", "source": "bootstrap", "score": 50.0}]
        tmp = _fresh(boot)
        try:
            n = _append(tmp, "07.12.2026", "2026-12-07",
                        datetime(2026, 12, 8, 0, 31, tzinfo=ET), first)
            check("Bootstrap-Eintrag desselben Datums blockiert nicht", n == 3, n)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    finally:
        for k, v in orig.items():
            setattr(bh, k, v)
    src = (ROOT / "backtest_history.py").read_text(encoding="utf-8")
    check("Schutz greift vor der Append-Schleife (existing_keys erweitert)",
          src.index("_day_present") < src.index("for pos, s in enumerate(top10, start=1):"))
    # 3 Gegenprobe alter Code: nur (ticker, date) → FUBO wäre neu gewesen
    old_keys = {(t, "07.12.2026") for t in first}
    check("Gegenprobe alter Schutz: FUBO wäre angehängt worden",
          ("FUBO", "07.12.2026") not in old_keys)


def _gate_all(rd, bar, now_et):
    return ("append", "ok")


def _gate_none(rd, bar, now_et):
    return ("skip", "before_close")


def test_suw():
    print("4 suw_daily-Tagesschutz")
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "suw_daily.jsonl")
        it1 = [{"datum": "2026-12-07", "ticker": t, "wert": 1.0} for t in ("WFF", "PCT")]
        it2 = [{"datum": "2026-12-07", "ticker": t, "wert": 1.0} for t in ("WFF", "FUBO")]
        check("erster Lauf schreibt 2", ts.append_daily(it1, p, gate_fn=_gate_all) == 2)
        raw = open(p, encoding="utf-8").read()
        check("zweiter Lauf mit FUBO: 0 Zeilen, Datei byte-gleich",
              ts.append_daily(it2, p, gate_fn=_gate_all) == 0
              and open(p, encoding="utf-8").read() == raw)
        check("neuer Tag schreibt",
              ts.append_daily([{"datum": "2026-12-08", "ticker": "FUBO"}], p, gate_fn=_gate_all) == 1)
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "suw_daily.jsonl")
        ts.append_daily([{"datum": "2026-12-03", "ticker": "AAA"}], p, gate_fn=_gate_all)
        # Bestandszeile gilt jetzt als ungültig (Guard verwirft) → Tag nicht blockiert
        n = ts.append_daily([{"datum": "2026-12-03", "ticker": t} for t in ("AAA", "BBB")],
                            p, gate_fn=_gate_none)
        check("ungültige Bestandszeilen blockieren den Tag nicht", n == 2, n)


if __name__ == "__main__":
    test_backtest()
    test_suw()
    print("FAIL:" if _fails else "OK: alle Tagesschutz-Checks grün", *_fails)
    sys.exit(1 if _fails else 0)
