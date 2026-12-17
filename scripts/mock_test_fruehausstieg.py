#!/usr/bin/env python3
"""Mock-Test Frühausstieg bei Doppellauf (ohne Netz, ohne echte Daten)."""
from __future__ import annotations

import io
import os
import sys
import tempfile
from contextlib import redirect_stdout
from datetime import date, datetime, timezone

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
for p in (_HERE, _ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

import yaml  # noqa: E402

import config  # noqa: E402
import fruehausstieg as fa  # noqa: E402
import trading_date as td  # noqa: E402

D = date(2026, 12, 16)
HAT = {"15.12.2026", "16.12.2026"}
FEHLT = {"15.12.2026"}
GATE = "steps.fruehausstieg.outputs.skip != 'true'"


def test_01_ausstieg_nur_wenn_alles_zutrifft():
    r = fa.decide(event_name="schedule", run_phase="postclose", report_day=D, backtest_dates=HAT)
    assert r["skip"] is True and r["grund"] == "postclose_schon_vorhanden", r


def test_02_postclose_fehlt_laeuft_normal():
    r = fa.decide(event_name="schedule", run_phase="postclose", report_day=D, backtest_dates=FEHLT)
    assert r["skip"] is False and r["grund"] == "postclose_fehlt", r


def test_03_hand_start_waechter_redeploy_nie():
    for ev in ("workflow_dispatch", "workflow_run", "push", ""):
        r = fa.decide(event_name=ev, run_phase="postclose", report_day=D, backtest_dates=HAT)
        assert r["skip"] is False, (ev, r)


def test_04_premarket_nie():
    for ph in ("premarket", "", "garbage"):
        r = fa.decide(event_name="schedule", run_phase=ph, report_day=D, backtest_dates=HAT)
        assert r["skip"] is False, (ph, r)


def test_05_unbekannt_nie():
    assert fa.decide(event_name="schedule", run_phase="postclose", report_day=D,
                     backtest_dates=None)["skip"] is False
    assert fa.decide(event_name="schedule", run_phase="postclose", report_day=None,
                     backtest_dates=HAT)["skip"] is False


def test_06_bootstrap_zaehlt_nicht():
    assert fa._is_bootstrap({"source": "bootstrap"}) and fa._is_bootstrap({"bootstrap": True})
    assert not fa._is_bootstrap({"source": "live"}) and not fa._is_bootstrap({})


def _run_main(env: dict, now: datetime, dates):
    old_env = dict(os.environ)
    old_fn = fa.backtest_dates_on_main
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "out.txt")
        try:
            os.environ.update(env)
            os.environ["GITHUB_OUTPUT"] = out
            fa.backtest_dates_on_main = dates
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = fa.main(now)
            text = open(out, encoding="utf-8").read() if os.path.exists(out) else ""
        finally:
            fa.backtest_dates_on_main = old_fn
            os.environ.clear()
            os.environ.update(old_env)
    return rc, text, buf.getvalue()


def test_07_main_nachtlauf_berichtstag_wie_tageslauf():
    # 17.12.2026 02:00 UTC = 16.12. 21:00 ET → Berichtstag 16.12. (ab 09:30 ET Kalendertag)
    now = datetime(2026, 12, 17, 2, 0, tzinfo=timezone.utc)
    assert td.report_trading_date(now, config.US_MARKET_HOLIDAYS) == D
    rc, text, _ = _run_main({"EVENT_NAME": "schedule", "RUN_PHASE": "postclose"}, now, lambda: HAT)
    assert rc == 0 and "skip=true" in text, text
    # 17.12.2026 08:00 UTC = 03:00 ET → letzter Handelstag davor = 16.12.
    now2 = datetime(2026, 12, 17, 8, 0, tzinfo=timezone.utc)
    rc, text, _ = _run_main({"EVENT_NAME": "schedule", "RUN_PHASE": "postclose"}, now2, lambda: HAT)
    assert rc == 0 and "skip=true" in text, text
    rc, text, _ = _run_main({"EVENT_NAME": "schedule", "RUN_PHASE": "postclose"}, now2, lambda: FEHLT)
    assert rc == 0 and "skip=false" in text, text


def test_08_main_kein_abruf_ohne_zeitplan_postclose():
    def boom():
        raise AssertionError("Abruf darf hier nicht laufen")
    now = datetime(2026, 12, 17, 2, 0, tzinfo=timezone.utc)
    for env in ({"EVENT_NAME": "workflow_dispatch", "RUN_PHASE": "postclose"},
                {"EVENT_NAME": "schedule", "RUN_PHASE": "premarket"}):
        rc, text, _ = _run_main(env, now, boom)
        assert rc == 0 and "skip=false" in text, (env, text)


def test_09_main_ausnahme_endet_mit_0_und_laeuft_normal():
    def kaputt():
        raise RuntimeError("x")
    now = datetime(2026, 12, 17, 2, 0, tzinfo=timezone.utc)
    rc, text, log = _run_main({"EVENT_NAME": "schedule", "RUN_PHASE": "postclose"}, now, kaputt)
    assert rc == 0 and "skip=false" in text and "interner_fehler" in text, (text, log)


def test_10_skript_schreibt_keine_repo_datei():
    src = open(os.path.join(_HERE, "fruehausstieg.py"), encoding="utf-8").read()
    assert src.count("open(") == 2 and "GITHUB_OUTPUT" in src and "GITHUB_STEP_SUMMARY" in src
    for verboten in ("json.dump", "os.replace", "os.remove", "git\", \"push", "git\", \"commit"):
        assert verboten not in src, verboten


def _steps():
    wf = yaml.safe_load(open(os.path.join(_ROOT, ".github", "workflows",
                                          "daily-squeeze-report.yml"), encoding="utf-8"))
    return wf["jobs"]["generate-and-deploy"]["steps"]


def test_11_workflow_reihenfolge_und_gates():
    steps = _steps()
    names = [s.get("name") for s in steps]
    i_phase = names.index("Resolve run phase")
    i_fa = names.index("Frühausstieg bei Doppellauf prüfen")
    assert i_fa == i_phase + 1, "Frühausstieg muss direkt nach der Phasen-Auflösung stehen"
    fa_step = steps[i_fa]
    assert fa_step["id"] == "fruehausstieg" and fa_step.get("continue-on-error") is True
    assert fa_step["env"]["EVENT_NAME"] == "${{ github.event_name }}"
    gated = ["Pull squeeze_data from Gist", "Restore FINRA cache (Treffer-Score)",
             "Generate squeeze report", "FINRA-Split-Liste sammeln",
             "Commit and publish report",
             "Trigger KI-Agent tick", "Health-Check-Digest anstoßen (nach Postclose)"]
    for n in gated:
        cond = str(steps[names.index(n)].get("if", ""))
        assert GATE in cond, (n, cond)
        assert names.index(n) > i_fa, n
    # Jeder Schritt zwischen Frühausstieg und Commit, der rechnet oder schreibt, ist gesperrt.
    i_commit = names.index("Commit and publish report")
    # Ausnahme: die Leck-Sperre läuft IMMER (Auflage 14.12.2026, kein if) — beim
    # Ausstieg ist der Arbeitsbaum unverändert, sie prüft dann nichts Neues.
    for s in steps[i_fa + 1:i_commit + 1]:
        if str(s.get("name", "")).startswith("Leck-Sperre"):
            assert not s.get("if") and not s.get("continue-on-error")
            continue
        assert GATE in str(s.get("if", "")), s.get("name")
    # Totmann-Ping bleibt: der Lauf hat stattgefunden und ist grün.
    ping = steps[names.index("Totmann-Ping healthchecks.io")]
    assert GATE not in str(ping.get("if", "")) and ping.get("if") == "success()"


def test_12_digest_anstoss_bedingung_bleibt_always():
    steps = _steps()
    s = [x for x in steps if x.get("name") == "Health-Check-Digest anstoßen (nach Postclose)"][0]
    cond = s["if"]
    assert "always()" in cond and "env.RUN_PHASE == 'postclose'" in cond and "37 21 * * 1-5" in cond


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("test_")]

if __name__ == "__main__":
    for t in TESTS:
        t()
        print(f"ok  {t.__name__}")
    print(f"Alle Frühausstieg-Tests bestanden ({len(TESTS)}).")
