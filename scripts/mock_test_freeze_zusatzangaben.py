"""Mock-Test für scripts/freeze_zusatzangaben.py — nur synthetische Zeilen,
liest den echten Export nie."""
from __future__ import annotations

import json
import os
import sys
import tempfile

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (_ROOT, os.path.join(_ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import freeze_zusatzangaben as fz  # noqa: E402

FAILS = 0


def check(cond, msg):
    global FAILS
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        FAILS += 1


def make_rows(n=250):
    rows = []
    days = [f"{d:02d}.10.2026" for d in range(13, 31)] + [f"{d:02d}.11.2026" for d in range(2, 20)]
    for i in range(n):
        day = days[i % len(days)]
        good = i % 2 == 0
        rows.append({
            "ticker": f"T{i:03d}", "date": day, "provenance": "forward", "ki_signal_ts": "x",
            "entry_price": 1.0 + i,
            "score": 80.0 if good else 40.0, "ki_signal_score": 70.0 if good else 10.0,
            "conviction_score": 60.0 if good else 30.0,
            "return_5d": 10.0 if good else -2.0, "return_10d": 3.0 if good else -1.0,
            "return_5d_net": 6.0 if good else -6.0, "return_10d_net": 1.0 if good else -5.0,
            "return_5d_vs_spy": 8.0 if good else -3.0, "return_10d_vs_spy": 2.0 if good else -2.0,
            "market_regime": "neutral", "vix_level": 20.0 if i % 5 else 30.0,
        })
    return rows


def main() -> int:
    rows = make_rows()
    res = fz.compute(rows)
    s = res["familien"]["setup"]
    k = res["familien"]["ki"]
    check(res["n"] == 250 and res["n_conviction"] == 250, "Population 250")
    check(s["netto"]["a"]["auc"] == 1.0 and s["spy"]["b"]["auc"] == 1.0, "netto/spy nutzen _net/_vs_spy")
    check(k["netto"]["a"]["auc"] == 1.0, "KI netto")
    check("delta_auc" in s["netto"]["c"] and "c" not in k["netto"], "Test c nur Setup")
    check(s["regime"]["bull"]["a"].get("nicht_pruefbar") == "n < 10", "leeres Regime nicht prüfbar")
    check(s["regime"]["neutral"]["a"]["n"] == 250, "neutral = alle")
    vor = s["naht"]["vor_naht"]["a"]["n"]
    ab = s["naht"]["ab_naht"]["a"]["n"]
    check(vor + ab == 250 and ab > 0, f"Naht-Aufteilung {vor}/{ab}")
    check(s["vix"]["25_bis_35"]["a"]["n"] == 50 and s["vix"]["unter_25"]["a"]["n"] == 200, "VIX-Bänder")
    # leere Gruppe → nicht prüfbar
    rows2 = make_rows()
    for r in rows2:
        r["return_5d_net"] = -9.0
    r2 = fz.compute(rows2)
    check(r2["familien"]["setup"]["netto"]["a"].get("nicht_pruefbar") == "leere Gruppe", "leere Gruppe")
    # Abbruch bei n != 250
    try:
        fz.compute(make_rows(249))
        check(False, "Abbruch bei 249")
    except fz.PopulationFehler:
        check(True, "Abbruch bei 249")
    with tempfile.TemporaryDirectory() as td:
        exp = os.path.join(td, "e.jsonl")
        out = os.path.join(td, "o.json")
        with open(exp, "w") as fh:
            for r in make_rows(249):
                fh.write(json.dumps(r) + "\n")
        rc = fz.main(["--export", exp, "--out", out])
        check(rc == 1 and not os.path.exists(out), "main: Abbruch schreibt nichts")
        with open(exp, "w") as fh:
            for r in make_rows():
                fh.write(json.dumps(r) + "\n")
        rc = fz.main(["--export", exp, "--out", out])
        check(rc == 0 and os.path.exists(out), "main: schreibt Ausgabe")
    src = open(os.path.join(_ROOT, "scripts", "freeze_zusatzangaben.py"), encoding="utf-8").read()
    code = src.split('"""', 2)[2]
    check("eval_results" not in code, "schreibt nicht in eval_results.jsonl")
    check("requests" not in code and "urllib" not in code and "yfinance" not in code, "kein Netz")
    print(f"{'OK' if not FAILS else 'FEHLER'}: {FAILS} Fehler")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
