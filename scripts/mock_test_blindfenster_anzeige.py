#!/usr/bin/env python3
"""Mock-Test Blindfenster-Verdeckung in Anzeigen (Easy-Entscheid 13.12.2026).

Prüft ohne Netz:
  1. fenster_riegel.anzeige_verdeckt_ab / anzeige_verdeckt — Grenze 24.10.2026,
     abgeleitet aus folgekurse_erlaubt (keine zweite Regel), Stichtag gesetzt →
     konservativ weiter verdeckt, unlesbares Datum → verdeckt.
  2. health_check._s16_dev_text — Beispielzeilen ab 24.10. ohne Werte, davor mit.
  3. Gerenderte Seite (Golden): _BT_VERDECKT_AB eingebrannt; das JS
     _btVerdecke entfernt in Node Ergebnis-Felder nur für Einstiege ab der
     Grenze, Bootstrap/ältere Zeilen bleiben byte-gleich (übersprungen, wenn
     kein node installiert ist).
"""
from __future__ import annotations

import json
import pathlib
import re
import shutil
import subprocess
import sys
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import fenster_riegel as fr  # noqa: E402
import health_check as hc  # noqa: E402

FAILS: list[str] = []


def check(cond: bool, msg: str) -> None:
    print(("  ✓ " if cond else "  ✗ ") + msg)
    if not cond:
        FAILS.append(msg)


def test_01_riegel():
    print("1) fenster_riegel.anzeige_verdeckt_ab / anzeige_verdeckt")
    check(fr.anzeige_verdeckt_ab(stichtag_1=None) == date(2026, 10, 24), "Grenze 24.10.2026")
    check(fr.anzeige_verdeckt_ab(stichtag_1=date(2027, 2, 1)) == date(2026, 10, 24),
          "Stichtag gesetzt → konservativ weiter verdeckt")
    check(fr.anzeige_verdeckt("23.10.2026", stichtag_1=None) is False, "23.10.2026 sichtbar")
    check(fr.anzeige_verdeckt("24.10.2026", stichtag_1=None) is True, "24.10.2026 verdeckt")
    check(fr.anzeige_verdeckt("2026-11-05", stichtag_1=None) is True, "ISO-Datum verdeckt")
    check(fr.anzeige_verdeckt(date(2026, 7, 1), stichtag_1=None) is False, "date-Objekt alt sichtbar")
    check(fr.anzeige_verdeckt("kaputt", stichtag_1=None) is True, "unlesbar → verdeckt")
    check(fr.anzeige_verdeckt(None, stichtag_1=None) is True, "None → verdeckt")
    # Gegenprobe: die Grenze folgt folgekurse_erlaubt (keine eigene Regel)
    check(fr.folgekurse_erlaubt(date(2026, 10, 23), quelle="top10", stichtag_1=None) is True
          and fr.folgekurse_erlaubt(date(2026, 10, 24), quelle="top10", stichtag_1=None) is False,
          "Gegenprobe: folgekurse_erlaubt sperrt ab 24.10. ohne Freeze-Familie")


def test_02_s16():
    print("2) health_check._s16_dev_text")
    alt = hc._s16_dev_text({"ticker": "AAA", "date": "05.06.2026", "feld": "return_5d",
                            "alt": 1.5, "neu": 2.5})
    neu = hc._s16_dev_text({"ticker": "BBB", "date": "05.11.2026", "feld": "return_5d",
                            "alt": 1.5, "neu": 2.5})
    check(alt.endswith("1.5→2.5"), f"alte Zeile mit Werten: {alt}")
    check("1.5" not in neu and "2.5" not in neu and "verdeckt" in neu,
          f"Blindfenster-Zeile ohne Werte: {neu}")


_JS_FUNCS = ("_btIsoKey", "_btVerdeckt", "_btVerdecke")


def _extract_js(html: str) -> str:
    out = [re.search(r"const _BT_ERGEBNIS_RE = [^\n]+\n", html).group(0)]
    for name in _JS_FUNCS:
        m = re.search(r"function " + name + r"\(.*?\n\}\n", html, re.S)
        out.append(m.group(0))
    return "".join(out)


def test_03_page():
    print("3) Gerenderte Seite (Golden) + JS in Node")
    golden = (ROOT / "tests" / "golden" / "report_outer_page.html").read_text(encoding="utf-8")
    check("const _BT_VERDECKT_AB    = '2026-10-24';" in golden, "_BT_VERDECKT_AB eingebrannt")
    check("_btData = _btVerdecke(" in golden, "Panel-Daten werden beim Laden verdeckt")
    check("data = _btVerdecke(Array.isArray(json)" in golden, "Knaller-Fallback-Fetch verdeckt")
    node = shutil.which("node")
    if not node:
        print("  (node fehlt — JS-Lauf übersprungen)")
        return
    rows = [
        {"ticker": "OLD", "date": "23.10.2026", "source": "daily", "score": 70,
         "entry_price": 2.0, "return_10d": 5.0, "max_gain_pct": 9.0},
        {"ticker": "NEW", "date": "24.10.2026", "source": "daily", "score": 71,
         "entry_price": 3.0, "entry_price_t1": 3.1, "return_3d": 1.0, "return_10d": -4.0,
         "return_10d_t1": -3.0, "max_gain_pct": 8.0, "max_drawdown_pct": -2.0,
         "max_gain_pct_net": 4.0, "forward_5d": 1.0, "rolling_window_n": 11},
        {"ticker": "BOO", "date": "05.11.2026", "source": "bootstrap", "return_10d": 1.0},
        {"ticker": "BAD", "date": "kaputt", "source": "daily", "return_5d": 2.0},
    ]
    js = ("const _BT_VERDECKT_AB = '2026-10-24';\n" + _extract_js(golden)
          + "const rows = " + json.dumps(rows) + ";\n"
          + "process.stdout.write(JSON.stringify(_btVerdecke(rows)));\n")
    res = subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=30)
    check(res.returncode == 0, f"node läuft ({res.stderr.strip()[:200]})")
    if res.returncode != 0:
        return
    out = json.loads(res.stdout)
    check(out[0] == rows[0], "Einstieg vor 24.10. unverändert")
    n = out[1]
    gone = [k for k in ("return_3d", "return_10d", "return_10d_t1", "max_gain_pct",
                        "max_drawdown_pct", "max_gain_pct_net", "forward_5d", "entry_price_t1")
            if k in n]
    check(not gone, f"Ergebnis-Felder ab 24.10. entfernt (übrig: {gone})")
    check(n.get("score") == 71 and n.get("entry_price") == 3.0 and n.get("rolling_window_n") == 11,
          "Merkmale bleiben (Score, Einstiegskurs, rolling_window_n)")
    check(n.get("_verdeckt") is True and n.get("_r10_da") is True, "Kennzeichen _verdeckt/_r10_da")
    check(out[2] == rows[2], "Bootstrap-Zeile unverändert")
    check("return_5d" not in out[3] and out[3].get("_verdeckt") is True, "unlesbares Datum verdeckt")
    js0 = ("const _BT_VERDECKT_AB = '';\n" + _extract_js(golden)
           + "const rows = " + json.dumps(rows) + ";\n"
           + "process.stdout.write(JSON.stringify(_btVerdecke(rows)));\n")
    res0 = subprocess.run([node, "-e", js0], capture_output=True, text=True, timeout=30)
    check(res0.returncode == 0 and json.loads(res0.stdout) == rows,
          "leere Grenze → nichts verdeckt")


def main() -> int:
    test_01_riegel()
    test_02_s16()
    test_03_page()
    if FAILS:
        print(f"\nFAIL: {len(FAILS)} Prüfung(en)")
        return 1
    print("\nOK: Blindfenster-Verdeckung in Anzeigen")
    return 0


if __name__ == "__main__":
    sys.exit(main())
