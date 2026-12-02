#!/usr/bin/env python3
"""Mock-Test Nachhol-Wächter + suw_daily-Doppelschutz (02.12.2026). Ohne Netz."""
from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import config  # noqa: E402
import scripts.nachhol_waechter as nw  # noqa: E402
import treffer_score as ts  # noqa: E402

FAILS: list[str] = []
HOL = frozenset(config.US_MARKET_HOLIDAYS)


def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def U(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


def dec(now, dates=frozenset(), running=0, dispatched=0):
    return nw.decide(U(now), holidays=HOL, backtest_dates=set(dates),
                     running=running, dispatched=dispatched)


r = dec("2026-12-02T06:00:00")
check(r["D"] == "2026-12-01" and r["aktion"] == "starten", f"01.12. fehlt, 01:00 ET → starten ({r})")
check(dec("2026-12-02T06:00:00", {"01.12.2026"})["grund"] == "postclose_vorhanden", "D vorhanden → nichts")
check(dec("2026-12-02T06:00:00", running=1)["grund"] == "tageslauf_laeuft", "Tageslauf läuft → nichts")
check(dec("2026-12-02T06:00:00", dispatched=2)["grund"] == "schon_zweimal_gestartet", "2 Wächter-Starts → Schluss")
check(dec("2026-12-02T06:00:00", dispatched=1)["aktion"] == "starten", "1 Wächter-Start → zweiter erlaubt")
check(dec("2026-12-02T14:05:00")["grund"] == "ausserhalb_fenster", "09:05 ET (Puffer 30 min) → außerhalb")
check(dec("2026-12-02T13:55:00")["aktion"] == "starten", "08:55 ET → noch im Fenster")
r = dec("2026-12-02T02:00:00")
check(r["D"] == "2026-11-30" and r["grund"] == "ausserhalb_fenster",
      f"Abend des Handelstags (21:00 ET) → D=Vortag, Fenster vorbei, kein Griff vor Mitternacht ({r})")
r = dec("2026-11-28T12:00:00")
check(r["D"] == "2026-11-27" and r["aktion"] == "starten", f"Samstag 07:00 ET, Freitag fehlt → starten ({r})")
for t, lbl in (("2026-11-28T20:00:00", "Samstag 15:00 ET"), ("2026-11-29T02:00:00", "Samstag 21:00 ET"),
               ("2026-11-26T17:00:00", "Thanksgiving 12:00 ET")):
    r = dec(t)
    check(r["grund"] == "ausserhalb_fenster", f"{lbl}: kein Start (Berichtstag wäre der Kalendertag) ({r})")
r = dec("2026-11-29T13:00:00")
check(r["D"] == "2026-11-27" and r["aktion"] == "starten", f"Sonntag 08:00 ET → starten ({r})")
import trading_date as _td  # noqa: E402
import resolve_run_phase as _rp  # noqa: E402
from datetime import timedelta as _tdl  # noqa: E402
bad = []
t0 = U("2026-11-20T00:00:00")
for k in range(0, 24 * 60 * 20, 7):
    now = t0 + _tdl(minutes=k)
    r = nw.decide(now, holidays=HOL, backtest_dates=set(), running=0, dispatched=0)
    if r["aktion"] == "starten":
        if (_td.report_trading_date(now, HOL).isoformat() != r["D"]
                or _rp.resolve_run_phase("workflow_dispatch", None, "postclose", now)[0] != "postclose"):
            bad.append(now.isoformat())
check(not bad, f"jeder Start in 20 Tagen (7-min-Raster): Berichtstag == D und Phase bleibt postclose ({bad[:3]})")
r = dec("2026-11-27T07:00:00")
check(r["D"] == "2026-11-25" and r["aktion"] == "starten",
      f"Thanksgiving übersprungen: 27.11. 02:00 ET → D=25.11. ({r})")
r = dec("2026-11-30T14:00:00")
check(r["D"] == "2026-11-27" and r["grund"] == "ausserhalb_fenster", "Montag 09:00 ET: Freitag-Fenster vorbei")
for unk in ({"dates": None}, {"running": None}, {"dispatched": None}):
    a = dict(dates=set(), running=0, dispatched=0)
    a.update({"dates": None} if "dates" in unk else unk)
    rr = nw.decide(U("2026-12-02T06:00:00"), holidays=HOL, backtest_dates=a["dates"],
                   running=a["running"], dispatched=a["dispatched"])
    check(rr["aktion"] == "nichts", f"unbekannt → nie starten ({rr['grund']})")

# main(): Ein-/Ausgabe gemockt
calls = {"dispatch": 0, "ntfy": []}
nw.backtest_dates_on_main = lambda: {"30.11.2026"}
nw.run_counts = lambda repo, d: (0, 0)
nw.send_ntfy = lambda t, b, repo, priority="default": calls["ntfy"].append((t, priority))


def ok_dispatch(repo):
    calls["dispatch"] += 1
    return True, ""


nw.dispatch = ok_dispatch
rc = nw.main(U("2026-12-02T06:00:00"))
check(rc == 0 and calls["dispatch"] == 1 and calls["ntfy"][-1][0] == "Postclose 01.12. nachgeholt",
      f"main startet einmal + Meldung ({calls})")
nw.dispatch = lambda repo: (False, "HTTP 403: Resource not accessible")
rc = nw.main(U("2026-12-02T06:00:00"))
check(rc == 1 and calls["ntfy"][-1][1] == "high" and "gescheitert" in calls["ntfy"][-1][0],
      "Start scheitert → Exit 1, ntfy hoch, kein Retry")
n_before = calls["dispatch"]
nw.dispatch = ok_dispatch
nw.backtest_dates_on_main = lambda: {"01.12.2026"}
check(nw.main(U("2026-12-02T06:00:00")) == 0 and calls["dispatch"] == n_before, "D vorhanden → kein Start")
check(nw.main(U("2026-12-02T20:00:00")) == 0 and calls["dispatch"] == n_before, "außerhalb → kein Start")

# suw_daily: Doppelschutz + Feiertag
with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "suw_daily.jsonl")
    items = [{"datum": "2026-12-01", "ticker": t, "wert": 1.0} for t in ("AAA", "BBB")]
    check(ts.append_daily(items, p) == 2, "erster Postclose schreibt 2")
    raw = open(p, encoding="utf-8").read()
    check(ts.append_daily(items, p) == 0 and open(p, encoding="utf-8").read() == raw,
          "zweiter Postclose für denselben Tag: 0 Zeilen, Datei byte-gleich")
    check(ts.append_daily([{"datum": "2026-11-26", "ticker": "CCC"}], p) == 0, "Thanksgiving → nicht geschrieben")
    check(ts.append_daily([{"datum": "2026-11-28", "ticker": "CCC"}], p) == 0, "Samstag → nicht geschrieben")
    check(ts.append_daily([{"datum": "2026-12-02", "ticker": "AAA"}], p) == 1, "neuer Tag schreibt")
    rows = [json.loads(x) for x in open(p, encoding="utf-8")]
    check(len({(r["datum"], r["ticker"]) for r in rows}) == len(rows) == 3, "keine Doppelzeilen")

# Workflows
ki = (ROOT / ".github/workflows/ki_agent.yml").read_text(encoding="utf-8")
check("actions: write" in ki and "python scripts/nachhol_waechter.py" in ki, "KI-Lauf: Rechte + Wächter-Schritt")
i_w, i_t = ki.find("Nachhol-Wächter (Postclose)"), ki.find("name: Totmann-Ping")
check(0 < i_w < i_t and "if: always()" in ki[i_w:i_t] and "continue-on-error: true" in ki[i_w:i_t],
      "Wächter-Schritt vor Totmann-Ping, always + continue-on-error")
wf = (ROOT / ".github/workflows/nachhol_waechter.yml").read_text(encoding="utf-8")
check("group: nachhol-waechter" in wf and "contents: read" in wf and "git push" not in wf,
      "eigener Workflow: eigene Gruppe, nur lesend, kein Push")
import re  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402
crons = re.findall(r"cron: '(\d+) (\d+) \* \* \*'", wf)
okc = True
for m, h in crons:
    for day in ("2026-01-15", "2026-07-15"):
        et = datetime.fromisoformat(f"{day}T{int(h):02d}:{int(m):02d}:00+00:00").astimezone(ZoneInfo("America/New_York"))
        okc &= 0 <= et.hour < 9
check(len(crons) == 3 and okc, f"3 Zeitpläne, alle 00:00–09:00 ET in Sommer- und Winterzeit ({crons})")

print()
if FAILS:
    print(f"{len(FAILS)} FEHLER")
    sys.exit(1)
print("OK — alle Checks grün")
