"""Mock-Test externer Auslöser (Cloudflare-Worker → nachhol_waechter.yml), ohne Netz.

Prüft: Digest-Zeile (ok / rot ab 26 h / noch nie / unlesbar), Filter auf den
Laufnamen, Workflow-Eingabe + Laufname, Digest-Rechte, Worker-Code (kein
fetch-Handler, Schlüssel nie geloggt, fester Workflow, Fehler bei != 204),
Wächter: Quelle aus Env, ntfy bei Warteschlange > 30 min nur im externen Lauf.
"""
from __future__ import annotations

import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import extern_ausloeser as ea  # noqa: E402
import scripts.nachhol_waechter as nw  # noqa: E402

FAILS: list[str] = []


def check(cond, label, detail=""):
    print(("  OK  " if cond else "  FAIL ") + label + ("" if cond else f"  → {detail}"))
    if not cond:
        FAILS.append(label)


NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def run(h_ago, title=ea.MARKER, event="workflow_dispatch", concl="success"):
    t = (NOW - timedelta(hours=h_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"display_title": title, "event": event, "created_at": t, "conclusion": concl,
            "status": "completed"}


print("1 classify / Zeilen")
i = ea.classify([run(6.5), run(30), run(2, title="Nachhol-Wächter (quelle hand)")], NOW)
check(i["zustand"] == "ok" and round(i["alter_h"], 1) == 6.5, "jüngster externer Lauf zählt", i)
check(ea.warn_line(i) is None, "ok → keine Alarmzeile")
dl = ea.digest_line(i)
check("letzter extern ausgelöster Wächter-Lauf vor 6 h" in dl or "vor 7 h" in dl, "Digest-Zeile Wortlaut", dl)
check("success" in dl and "05.12. 05:30 UTC" in dl, "Zeit + Ergebnis", dl)
i = ea.classify([run(26.0)], NOW)
check(i["zustand"] == "rot" and ea.warn_line(i).startswith("🔴"), "genau 26 h → rot", i)
i = ea.classify([run(25.9)], NOW)
check(i["zustand"] == "ok", "25,9 h → noch ok", i)
i = ea.classify([run(1, title="Nachhol-Wächter (quelle hand)"), run(1, title="Nachhol-Wächter (Zeitplan)")], NOW)
check(i["zustand"] == "noch_nie" and ea.warn_line(i) is None, "Hand-/Zeitplan-Läufe zählen nicht; noch nie (vor Stichtag) → kein Alarm")
i2 = ea.classify([], datetime(2026, 12, 11, 0, 5, tzinfo=timezone.utc))
check(ea.warn_line(i2) and ea.warn_line(i2).startswith("🟡") and "noch kein" in ea.warn_line(i2),
      "noch nie ab 11.12.2026 → gelbe Alarmzeile (nie dauerhaft still)", i2)
i3 = ea.classify([], datetime(2026, 12, 10, 23, 59, tzinfo=timezone.utc))
check(ea.warn_line(i3) is None, "10.12.2026 23:59 → noch kein Alarm")
check("noch kein extern ausgelöster" in ea.digest_line(i), "noch-nie-Zeile")
i = ea.classify([run(1, event="schedule")], NOW)
check(i["zustand"] == "noch_nie", "falsches Ereignis zählt nicht")
i = ea.classify([run(3, concl=None)], NOW)
check(i["zustand"] == "ok" and "completed" in ea.digest_line(i), "laufender/ohne Ergebnis: Status statt Ergebnis")
i = ea.classify(None, NOW, error="HTTP 403: Resource not accessible by integration")
check(i["zustand"] == "unlesbar" and ea.warn_line(i).startswith("🟡") and "403" in ea.warn_line(i),
      "Liste nicht lesbar → gelbe Alarmzeile mit Grund (nie still)", i)
check(ea.classify([{"x": 1}, "kaputt", run(2)], NOW)["zustand"] == "ok", "kaputte Einträge übersprungen")
# lines(): fetch gemockt, raise-frei
orig = ea.fetch_runs
ea.fetch_runs = lambda repo: ([run(40)], None)
d, w = ea.lines(NOW, "x/y")
check(w and "vor 40 h" in w and "Grenze 26 h" in w, "lines(): rot über fetch-Mock", w)
ea.fetch_runs = lambda repo: (_ for _ in ()).throw(RuntimeError("boom"))
d, w = ea.lines(NOW, "x/y")
check(w and "interner_fehler" in w, "lines(): Ausnahme → gelbe Zeile, kein Abbruch", w)
ea.fetch_runs = orig

print("2 Workflows")
wf = (ROOT / ".github/workflows/nachhol_waechter.yml").read_text(encoding="utf-8")
check(re.search(r"quelle:\n\s+description:.*\n\s+type: string\n\s+required: false\n\s+default: 'hand'", wf),
      "Eingabe quelle (string, optional, Standard hand)")
m = re.search(r"format\('([^']*)', inputs\.quelle\)", wf)
check(m and m.group(1).replace("{0}", "cloudflare") == ea.MARKER, "Laufname ergibt genau den Marker", m and m.group(1))
check("QUELLE: ${{ github.event_name == 'workflow_dispatch' && inputs.quelle || 'zeitplan' }}" in wf,
      "Quelle als Env an das Skript (nicht in run:)")
check("${{ inputs.quelle }}" not in wf.split("run: python")[1] if "run: python" in wf else False,
      "Eingabe nicht in die Shell-Zeile interpoliert")
dg = (ROOT / ".github/workflows/health_check_digest.yml").read_text(encoding="utf-8")
check("actions: read" in dg and "EXTERN_AUSLOESER_CHECK: '1'" in dg and "GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}" in dg,
      "Digest: actions: read + Schalter + Token")
src = (ROOT / "scripts/health_check_digest.py").read_text(encoding="utf-8")
check('os.environ.get("EXTERN_AUSLOESER_CHECK") == "1"' in src, "Digest-Skript fragt nur mit Schalter ab (Tests ohne Netz)")

print("3 Worker-Code")
js = (ROOT / "cloudflare/waechter-trigger/worker.js").read_text(encoding="utf-8")
code = "\n".join(line for line in js.splitlines() if not line.strip().startswith("//"))
check("async scheduled(" in code and "fetch(request" not in code and "async fetch" not in code,
      "nur scheduled-Handler, kein fetch-Handler")
check("/repos/easywebb911/Aktien-Update/actions/workflows/nachhol_waechter.yml/dispatches" in code,
      "Repo + Workflow fest")
check('quelle: "cloudflare"' in code and 'ref: "main"' in code, "Eingabe quelle=cloudflare, Branch main")
logs = re.findall(r"console\.\w+\((.*?)\);", code, flags=re.S)
check(logs and all("TOKEN" not in x and "Authorization" not in x and "env." not in x for x in logs),
      "Log enthält nie den Schlüssel", logs)
check("res.status !== 204" in code and "throw new Error" in code, "jede Antwort != 204 → Fehler (sichtbar)")
errs = re.findall(r"new Error\((.*?)\)", code, flags=re.S)
check(all("TOKEN}" not in e and "res.text" not in e for e in errs), "Fehlertext ohne Schlüssel/Antwort-Body", errs)
check("User-Agent" in code, "User-Agent gesetzt (GitHub verlangt ihn)")
check(not re.search(r"(ghp_|github_pat_)[A-Za-z0-9_]{10,}", js), "kein Schlüssel im Repo")

print("4 Wächter: Quelle + Warteschlange")
for raw, want in (("cloudflare", "cloudflare"), ("", "ki-lauf"), ("CloudFlare", "cloudflare"),
                  ("x; rm -rf /", "xrm-rf"), ("a" * 40, "a" * 20)):
    os.environ["QUELLE"] = raw
    check(nw.quelle_from_env() == want, f"QUELLE {raw[:12]!r} → {want!r}", nw.quelle_from_env())
os.environ.pop("QUELLE", None)
check(nw.queue_alert(31, "cloudflare") and nw.queue_alert(30, "cloudflare"), "≥ 30 min im externen Lauf → ntfy")
check(not nw.queue_alert(29.9, "cloudflare"), "< 30 min → kein ntfy")
check(not nw.queue_alert(90, "zeitplan") and not nw.queue_alert(90, "ki-lauf"), "nur im externen Lauf (keine Push-Flut)")
check(not nw.queue_alert(None, "cloudflare"), "Alter unbekannt → kein ntfy")
# main(): Tageslauf wartet seit 45 min, externer Lauf → genau ein ntfy, kein Start
calls = {"ntfy": [], "dispatch": 0}
nw.backtest_dates_on_main = lambda: set()
nw.run_counts = lambda repo, d: (1, 0)
nw.oldest_queued_age_min = lambda repo, now: 45.0
nw.send_ntfy = lambda t, b, repo, priority="default": calls["ntfy"].append((t, priority))
nw.dispatch = lambda repo: (calls.__setitem__("dispatch", calls["dispatch"] + 1), (True, ""))[1]
U = lambda s: datetime.fromisoformat(s + "+00:00")  # noqa: E731
os.environ["QUELLE"] = "cloudflare"
rc = nw.main(U("2026-12-02T06:00:00"))
check(rc == 0 and calls["dispatch"] == 0 and len(calls["ntfy"]) == 1 and "Warteschlange" in calls["ntfy"][0][0]
      and calls["ntfy"][0][1] == "high", "45 min in der Schlange → ntfy hoch, kein zweiter Start", calls)
os.environ["QUELLE"] = "zeitplan"
nw.main(U("2026-12-02T06:00:00"))
check(len(calls["ntfy"]) == 1, "Zeitplan-Lauf → kein zweites ntfy", calls)
os.environ.pop("QUELLE", None)

print()
if FAILS:
    print(f"{len(FAILS)} FEHLER: {FAILS}")
    sys.exit(1)
print("OK — alle Checks grün")
