#!/usr/bin/env python3
"""Mock-Test KI-Schatten v2 (Variante 0, Weg A, Easy-Entscheid 14.12.2026).

Belegt (kein Netz, feste Eingaben):
  (A) v1 byte-gleich: das Signal aus ``_process_ticker`` im frischen Pfad MIT
      Key ist identisch zum heutigen frischen Pfad OHNE Key (Stichwort-Weg);
      im frischen Pfad ruft v1 kein Haiku (genau 1 Aufruf je Ticker = v2).
      Der stündliche KI-Lauf (ohne Schalter) ist unverändert: Haiku wird wie
      bisher gerufen, kein Schlüssel ``ki_v2`` im Ergebnis. Wenn origin/main
      ladbar ist: alt == neu für beide Pfade.
  (B) v2: Haiku-Zahl auch aus abgeschnittener Antwort, Form-425-Korrektur,
      Quelle/Grund je Zeile; ohne Key / bei HTTP-Fehler null mit Grund.
  (C) frischer Pfad (generate_report): v1-Felder unverändert, v2-Felder mit
      Grund in jedem Fehlerfall; Logzeile nur Zählungen.
  (D) Backtest-Erweiterung: alle bestehenden Felder byte-gleich mit und ohne
      v2-Schlüssel; die vier Felder lesen nur fresh_ki.
  (E) Verbotsliste mit Gegenprobe: Score/Boost/Conviction/Auswahl/Anzeige/
      Push lesen die v2-Namen nie.
  (F) Workflow: Key nur im Schritt „Generate squeeze report“, Leck-Sperre vor
      dem Commit; Leck-Sperre rot bei Muster (auch .gz), grün bei sauberem
      Stand, nie Treffer-Inhalt in der Ausgabe.
"""
from __future__ import annotations

import ast
import contextlib
import gzip
import importlib.util
import io
import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from mock_test_ki_score_coverage_fix import ka, gr, bh  # noqa: E402  (Stubs)

FAILS: list[str] = []


def check(name, cond, detail=""):
    print(("OK  " if cond else "FAIL") + f"  {name}"
          + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


class _Resp:
    def __init__(self, code, payload=None, text=""):
        self.status_code = code
        self._p = payload
        self.text = text

    def json(self):
        return self._p


def _msg(text):
    return {"content": [{"type": "text", "text": text}]}


KEY = "test-dummy-schatten"          # kein echtes Muster
TITLE_425 = "425  - Prospectuses and communications, business combinations"
NEWS = ["Company announces partnership", "Analyst coverage started"]


def _patches(mod, form4_title):
    return {
        "fetch_yahoo_news": lambda t: list(NEWS),
        "fetch_rss_news": lambda url, t, max_results=5: [],
        "fetch_reddit_mentions": lambda t: {"count": 0, "sentiment": 0.0,
                                            "blocked": False},
        "fetch_sec_8k": lambda t: (False, "", None),
        "fetch_openinsider": lambda t: {"count": 0, "csuite": False},
        "fetch_sec_form4": lambda t: (bool(form4_title), form4_title),
        "fetch_earnings_date": lambda t: (None, None),
        "fetch_stocktwits_sentiment": lambda t: {"n_total": 0},
        "fetch_uoa_signal": lambda t: (0, [], {}),
    }


def _shared(fresh: bool):
    sh = {
        "yf_batch": {"AAA": {"price": 10.0, "chg_pct": 6.0, "rvol_4d": 2.5,
                             "rvol_20d": 2.0, "intraday_range": 3.0}},
        "fda_calendar": {}, "finra_ssr_data": {"AAA": 0.2},
        "today_et": date(2026, 12, 14), "old_sigs": {},
        "phase": "n/a", "alert_threshold": 10**9,
    }
    if fresh:
        sh.update({"haiku_v1_aus": True, "with_v2": True})
    return sh


def _run(mod, *, fresh, key, resp, form4_title=""):
    """→ (Ergebnis-Dict, Zahl der Haiku-Aufrufe)."""
    rq = sys.modules["requests"]
    calls = []

    def _post(*a, **k):
        calls.append(1)
        return resp
    saved = {n: getattr(mod, n) for n in _patches(mod, form4_title)}
    orig_post, orig_env = rq.post, os.environ.get("ANTHROPIC_API_KEY")
    try:
        for n, f in _patches(mod, form4_title).items():
            setattr(mod, n, f)
        rq.post = _post
        if key:
            os.environ["ANTHROPIC_API_KEY"] = key
        else:
            os.environ.pop("ANTHROPIC_API_KEY", None)
        with contextlib.redirect_stdout(io.StringIO()):
            r = mod._process_ticker("AAA", _shared(fresh))
        return r, len(calls)
    finally:
        for n, f in saved.items():
            setattr(mod, n, f)
        rq.post = orig_post
        if orig_env is None:
            os.environ.pop("ANTHROPIC_API_KEY", None)
        else:
            os.environ["ANTHROPIC_API_KEY"] = orig_env


R_OK = _Resp(200, _msg('{"score": 12, "reason": "kurz"}'))
R_TEIL = _Resp(200, _msg('{\n  "score": 9,\n  "reason": "The company reported'))
R_KAPUTT = _Resp(200, _msg('kein json'))
R_500 = _Resp(500, None, "boom")


def _sig(r):
    return dict(r["signal"])


# ── (A) v1 byte-gleich ──────────────────────────────────────────────────────
for title in ("", TITLE_425):
    lbl = "Form425" if title else "ohneForm4"
    heute, n0 = _run(ka, fresh=False, key=None, resp=R_OK, form4_title=title)
    for rname, resp in (("ok", R_OK), ("teil", R_TEIL), ("kaputt", R_KAPUTT),
                        ("http500", R_500)):
        neu, n1 = _run(ka, fresh=True, key=KEY, resp=resp, form4_title=title)
        check(f"A1 {lbl}/{rname}: v1-Signal mit Key == heute ohne Key",
              _sig(neu) == _sig(heute), f"{_sig(neu)} vs {_sig(heute)}")
        check(f"A2 {lbl}/{rname}: genau 1 Haiku-Aufruf (nur v2)", n1 == 1, n1)
        rest_neu = {k: v for k, v in neu.items() if k != "ki_v2"}
        check(f"A3 {lbl}/{rname}: übrige Rückgabe unverändert",
              rest_neu == heute, sorted(set(neu) ^ set(heute)))
    tick, nt = _run(ka, fresh=False, key=KEY, resp=R_OK, form4_title=title)
    check(f"A4 {lbl}: KI-Lauf ruft Haiku wie bisher (1×)", nt == 1, nt)
    check(f"A5 {lbl}: KI-Lauf ohne Schlüssel ki_v2", "ki_v2" not in tick)
    check(f"A6 {lbl}: KI-Lauf v1 nutzt Haiku (Quelle llm)",
          tick["signal"].get("ki_sentiment_source") == "llm")
    check(f"A7 {lbl}: Override nach dem Lauf zurückgesetzt",
          not hasattr(ka._KI_SENT_TLS, "override"))

alt = None
try:
    src = subprocess.run(["git", "show", "origin/main:ki_agent.py"], cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout
    if "_KI_SENT_TLS" not in src:
        tmp = pathlib.Path(tempfile.mkdtemp()) / "ki_agent_alt_v2.py"
        tmp.write_text(src, encoding="utf-8")
        spec = importlib.util.spec_from_file_location("ki_agent_alt_v2", tmp)
        alt = importlib.util.module_from_spec(spec)
        with contextlib.redirect_stdout(io.StringIO()):
            spec.loader.exec_module(alt)
except Exception as exc:  # noqa: BLE001
    print(f"(alt nicht ladbar: {exc!r})")
if alt is not None:
    for title in ("", TITLE_425):
        lbl = "Form425" if title else "ohneForm4"
        a_frisch, _ = _run(alt, fresh=False, key=None, resp=R_OK, form4_title=title)
        n_frisch, _ = _run(ka, fresh=True, key=KEY, resp=R_TEIL, form4_title=title)
        check(f"A8 {lbl}: frischer Pfad neu (mit Key) == alt (ohne Key)",
              _sig(n_frisch) == _sig(a_frisch))
        a_tick, _ = _run(alt, fresh=False, key=KEY, resp=R_OK, form4_title=title)
        n_tick, _ = _run(ka, fresh=False, key=KEY, resp=R_OK, form4_title=title)
        check(f"A9 {lbl}: KI-Lauf neu == alt (agent_signals-Signal)",
              n_tick == a_tick)
    import inspect
    check("A10 compute_signal byte-gleich zu origin/main",
          inspect.getsource(alt.compute_signal) == inspect.getsource(ka.compute_signal))
else:
    print("HINWEIS: Vergleich mit origin/main übersprungen (nicht verfügbar) — "
          "A1–A7 prüfen die Gleichheit im selben Stand.")

# ── (B) v2 ──────────────────────────────────────────────────────────────────
# Erwartung unabhängig von der Rechnung: v2 == das Signal, das der KI-Lauf mit
# einer LESBAREN Haiku-Antwort derselben Zahl liefert (bei Form 425: ohne Form 4).
def _tick_score(resp, title=""):
    return _run(ka, fresh=False, key=KEY, resp=resp, form4_title=title)[0]["signal"]["score"]


R_9 = _Resp(200, _msg('{"score": 9, "reason": ""}'))
r, _ = _run(ka, fresh=True, key=KEY, resp=R_OK)
check("B1 v2 aus ganzer Antwort: Quelle haiku_json, Grund None",
      r["ki_v2"]["v2_quelle"] == "haiku_json" and r["ki_v2"]["v2_grund"] is None)
check("B2 v2 == KI-Lauf mit lesbarer Haiku-Zahl 12", r["ki_v2"]["score_v2"] == _tick_score(R_OK),
      (r["ki_v2"], _tick_score(R_OK)))
check("B2b v2 ≠ v1 (Stichwort-Weg) im Beispiel", r["ki_v2"]["score_v2"] != r["signal"]["score"])
r, _ = _run(ka, fresh=True, key=KEY, resp=R_TEIL)
check("B3 abgeschnittene Antwort: Quelle haiku_teilantwort, Zahl 9 gelesen",
      r["ki_v2"]["v2_quelle"] == "haiku_teilantwort"
      and r["ki_v2"]["score_v2"] == _tick_score(R_9), (r["ki_v2"], _tick_score(R_9)))
check("B3b derselbe abgeschnittene Text fällt in v1 (KI-Lauf) auf Stichwort-Weg",
      _run(ka, fresh=False, key=KEY, resp=R_TEIL)[0]["signal"]["ki_sentiment_source"] == "keyword")
r, _ = _run(ka, fresh=True, key=KEY, resp=R_KAPUTT)
check("B4 unlesbare Antwort: Grund nicht_lesbar, Quelle Stichwort-Weg",
      r["ki_v2"]["v2_grund"] == "nicht_lesbar"
      and r["ki_v2"]["v2_quelle"] in ("keyword", "none")
      and r["ki_v2"]["score_v2"] == r["signal"]["score"], r["ki_v2"])
r, _ = _run(ka, fresh=True, key=KEY, resp=R_500)
check("B5 HTTP 500: Grund http_500", r["ki_v2"]["v2_grund"] == "http_500", r["ki_v2"])
r, n = _run(ka, fresh=True, key=None, resp=R_OK)
check("B6 ohne Key: Grund kein_api_key, kein Aufruf",
      r["ki_v2"]["v2_grund"] == "kein_api_key" and n == 0, (r["ki_v2"], n))
r, _ = _run(ka, fresh=True, key=KEY, resp=R_OK, form4_title=TITLE_425)
check("B7 Form 425: v1 zählt sie (wie heute), v2 nicht",
      r["signal"]["score"] > _run(ka, fresh=False, key=None, resp=R_OK)[0]["signal"]["score"]
      and r["ki_v2"]["score_v2"] == _tick_score(R_OK, ""), (r["signal"]["score"], r["ki_v2"]))
T4 = "4  - Statement of changes in beneficial ownership of securities"
r4, _ = _run(ka, fresh=True, key=KEY, resp=R_OK, form4_title=T4)
check("B8 echtes Form 4 zählt in v2 weiter",
      r4["ki_v2"]["score_v2"] == _tick_score(R_OK, T4), (r4["ki_v2"], _tick_score(R_OK, T4)))
_src = (ROOT / "ki_agent.py").read_text(encoding="utf-8")


def _req(fn):
    i = _src.find("json={", _src.find(fn))
    return _src[i:_src.find("timeout=8", i)]


check("B9 Prompt/Modell/max_tokens von v2 == v1",
      _req("def claude_sentiment_score(") == _req("def claude_sentiment_score_v2("))

# ── (C) frischer Pfad generate_report ───────────────────────────────────────
def _fake_pt(t, shared):
    if t == "FAIL":
        raise RuntimeError("x")
    out = {"ticker": t, "signal": {"score": 17.0, "ki_sentiment_source": "keyword"}}
    if t == "AAA":
        out["ki_v2"] = {"score_v2": 29.0, "v2_quelle": "haiku_teilantwort",
                        "v2_grund": None}
    check(f"C0 {t}: Schalter gesetzt", shared.get("haiku_v1_aus") is True
          and shared.get("with_v2") is True)
    return out


saved = (ka._process_ticker, ka.fetch_yfinance, ka.fetch_fda_calendar, ka.fetch_finra_ssr)
ka._process_ticker, ka.fetch_yfinance = _fake_pt, (lambda ts: {})
ka.fetch_fda_calendar, ka.fetch_finra_ssr = (lambda: {}), (lambda ts: {})
try:
    res = gr._compute_fresh_ki_signals_for_backtest(
        [{"ticker": "AAA"}, {"ticker": "BBB"}, {"ticker": "FAIL"}])
finally:
    ka._process_ticker, ka.fetch_yfinance, ka.fetch_fda_calendar, ka.fetch_finra_ssr = saved
check("C1 v1-Felder unverändert",
      res["AAA"]["score"] == 17.0 and res["AAA"]["sentiment_source"] == "keyword"
      and res["FAIL"]["score"] is None and res["FAIL"]["ts"] is not None)
check("C2 v2 übernommen", res["AAA"]["score_v2"] == 29.0
      and res["AAA"]["v2_quelle"] == "haiku_teilantwort")
check("C3 ohne ki_v2 → Grund nicht_berechnet",
      res["BBB"]["score_v2"] is None and res["BBB"]["v2_grund"] == "nicht_berechnet")
check("C4 Fehler → Grund fehler", res["FAIL"]["v2_grund"] == "fehler")
import config  # noqa: E402
orig_flag = gr.FRESH_KI_SIGNAL_ENABLED
gr.FRESH_KI_SIGNAL_ENABLED = False
try:
    res_off = gr._compute_fresh_ki_signals_for_backtest([{"ticker": "AAA"}])
finally:
    gr.FRESH_KI_SIGNAL_ENABLED = orig_flag
check("C5 Fresh aus → Grund fresh_aus, v1 wie bisher None",
      res_off["AAA"] == {"score": None, "ts": None, "sentiment_source": None,
                         "score_v2": None, "v2_quelle": None, "v2_grund": "fresh_aus"})

# ── (D) Backtest-Erweiterung ────────────────────────────────────────────────
from mock_test_ki_score_coverage_fix import _baseline_stock, _build  # noqa: E402
NEU = {"ki_signal_score_v1_agent", "ki_signal_score_v2", "ki_v2_quelle", "ki_v2_grund"}
fk_alt = {"score": 21.0, "ts": "2026-12-14T21:50:00Z", "sentiment_source": "keyword"}
fk_neu = dict(fk_alt, score_v2=33.0, v2_quelle="haiku_json", v2_grund=None)
e_alt, e_neu = _build(_baseline_stock(), fk_alt), _build(_baseline_stock(), fk_neu)
check("D1 bestehende Felder byte-gleich mit/ohne v2-Schlüssel",
      {k: v for k, v in e_neu.items() if k not in NEU}
      == {k: v for k, v in e_alt.items() if k not in NEU})
check("D2 vier Felder gesetzt, v1_agent == ki_signal_score",
      e_neu["ki_signal_score_v1_agent"] == e_neu["ki_signal_score"] == 21.0
      and e_neu["ki_signal_score_v2"] == 33.0 and e_neu["ki_v2_quelle"] == "haiku_json"
      and e_neu["ki_v2_grund"] is None)
st = dict(_baseline_stock(), ki_signal_score=55.0, ki_signal_score_v2=99.0,
          ki_v2_quelle="x", ki_signal_score_v1_agent=77.0)
e_none = _build(st, None)
check("D3 ohne fresh_ki: kein Rückfall auf Stock/agent_signals",
      e_none["ki_signal_score_v1_agent"] is None and e_none["ki_signal_score_v2"] is None
      and e_none["ki_v2_quelle"] is None and e_none["ki_v2_grund"] == "kein_fresh_ki"
      and e_none["ki_signal_score"] == 55.0)
check("D4 S10: vier Felder nur OBSERVED",
      NEU <= set(config.S10_OBSERVED_FIELDS)
      and not (NEU & set(getattr(config, "S10_MUSS_FIELDS", ())))
      and not (NEU & set(getattr(config, "S10_LAG_FIELDS", {}))))

# ── (E) Verbotsliste mit Gegenprobe ─────────────────────────────────────────
NAMEN = ("score_v2", "ki_v2", "v1_agent", "v2_quelle", "v2_grund",
         "claude_sentiment_score_v2", "_KI_SENT_TLS", "_with_sentiment_override",
         "_form4_ohne_425", "haiku_v1_aus", "with_v2")
ERLAUBT = {
    "ki_agent.py": {"claude_sentiment_score", "claude_sentiment_score_v2",
                    "_with_sentiment_override", "_form4_ohne_425", "_process_ticker",
                    "<modul>"},
    "generate_report.py": {"_compute_fresh_ki_signals_for_backtest",
                           "_ki_v2_leer", "_ki_v2_log_summary"},
    "backtest_history.py": {"_build_backtest_extension"},
    "config.py": {"<modul>"},
}


def _treffer(path: str, src: str) -> list[tuple[str, int]]:
    """(Funktion, Zeile) jeder Fundstelle eines v2-Namens (Code, nicht Kommentar)."""
    tree = ast.parse(src)
    owner: dict[int, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for ln in range(node.lineno, (node.end_lineno or node.lineno) + 1):
                # innerste Funktion gewinnt (ast.walk: äußere zuerst)
                owner[ln] = node.name
    out = []
    for node in ast.walk(tree):
        txt = None
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            txt = node.value
        elif isinstance(node, ast.Name):
            txt = node.id
        elif isinstance(node, ast.Attribute):
            txt = node.attr
        elif isinstance(node, ast.FunctionDef):
            txt = node.name
        if txt and any(n in txt for n in NAMEN):
            out.append((owner.get(node.lineno, "<modul>"), node.lineno))
    return out


for fn in ("ki_agent.py", "generate_report.py", "backtest_history.py", "config.py",
           "health_check.py", "push_history.py", "treffer_score.py",
           "matured_export.py"):
    p = ROOT / fn
    if not p.exists():
        continue
    hits = _treffer(fn, p.read_text(encoding="utf-8"))
    bad = [h for h in hits if h[0] not in ERLAUBT.get(fn, set())]
    check(f"E1 {fn}: v2-Namen nur in erlaubten Funktionen", not bad, bad[:5])
for tpl in sorted((ROOT / "templates").glob("*.jinja")):
    t = tpl.read_text(encoding="utf-8")
    check(f"E2 Anzeige {tpl.name}: kein v2-Name", not any(n in t for n in NAMEN))
VERBOTEN = ("score", "score_bonus", "apply_agent_boost", "apply_monster_score",
            "compute_conviction_score", "apply_conviction_scores", "compute_signal",
            "detect_anomalies", "process_exit_signals", "_card", "_build_card_ctx",
            "_card_cockpit_html", "_write_app_data_json", "_append_backtest_entries")
for fn in ("ki_agent.py", "generate_report.py", "backtest_history.py"):
    hits = _treffer(fn, (ROOT / fn).read_text(encoding="utf-8"))
    bad = [h for h in hits if h[0] in VERBOTEN]
    check(f"E3 {fn}: keine Fundstelle in Score/Boost/Conviction/Auswahl/Anzeige/Push",
          not bad, bad)
gegen = ('def apply_agent_boost(stocks):\n'
         '    for s in stocks:\n'
         '        s["score"] *= 1 + (s.get("ki_signal_score_v2") or 0) / 100\n')
g_hits = _treffer("gegen.py", gegen)
check("E4 Gegenprobe: eingeschleuster Leser in apply_agent_boost wird erkannt",
      [h for h in g_hits if h[0] in VERBOTEN] == [("apply_agent_boost", 3)], g_hits)
gegen2 = 'def _card(i, s):\n    return f"<b>{s.get(\'v2_quelle\')}</b>"\n'
check("E5 Gegenprobe: Anzeige-Leser in _card wird erkannt",
      any(h[0] == "_card" for h in _treffer("g2.py", gegen2)))

# ── (F) Workflow + Leck-Sperre ──────────────────────────────────────────────
import yaml  # noqa: E402
wf = yaml.safe_load((ROOT / ".github/workflows/daily-squeeze-report.yml")
                    .read_text(encoding="utf-8"))
job = next(iter(wf["jobs"].values()))
steps = job["steps"]
names = [s.get("name", "") for s in steps]
key_steps = [s.get("name") for s in steps
             if "ANTHROPIC_API_KEY" in (s.get("env") or {})
             or "ANTHROPIC_API_KEY" in str(s.get("run", ""))]
check("F1 Key nur im Schritt Generate squeeze report",
      key_steps == ["Generate squeeze report"], key_steps)
check("F2 Key nicht job-/workflow-weit",
      "ANTHROPIC_API_KEY" not in (job.get("env") or {})
      and "ANTHROPIC_API_KEY" not in (wf.get("env") or {}))
i_leak = next((i for i, n in enumerate(names) if n.startswith("Leck-Sperre")), -1)
i_commit = names.index("Commit and publish report")
check("F3 Leck-Sperre direkt vor dem Commit-Schritt, ohne continue-on-error",
      i_leak == i_commit - 1 and not steps[i_leak].get("continue-on-error")
      and not steps[i_leak].get("if"), (i_leak, i_commit))

import leak_check  # noqa: E402
FAKE = "sk" + "-ant-" + "api03-" + "X" * 30


def _repo(files: dict[str, bytes]) -> str:
    d = tempfile.mkdtemp()
    subprocess.run(["git", "init", "-q", d], check=True)
    subprocess.run(["git", "-C", d, "config", "user.email", "t@t"], check=True)
    subprocess.run(["git", "-C", d, "config", "user.name", "t"], check=True)
    (pathlib.Path(d) / "a.json").write_text("{}")
    subprocess.run(["git", "-C", d, "add", "."], check=True)
    subprocess.run(["git", "-C", d, "commit", "-qm", "x"], check=True)
    for name, data in files.items():
        (pathlib.Path(d) / name).write_bytes(data)
    return d


def _leak(files):
    d = _repo(files)
    sent: list[str] = []
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = leak_check.main(d, notify=sent.append)
    return rc, buf.getvalue(), sent


rc, out, sent = _leak({"a.json": b'{"ok": 1}', "neu.jsonl": b'{"x": 2}\n'})
check("F4 sauberer Stand → grün, keine Meldung", rc == 0 and not sent, out)
rc, out, sent = _leak({"a.json": ('{"k": "' + FAKE + '"}').encode()})
check("F5 Muster in geänderter Datei → rot + ntfy", rc == 1 and len(sent) == 1, out)
check("F6 Treffer-Inhalt nie in Ausgabe/ntfy",
      FAKE not in out and all(FAKE not in m for m in sent)
      and FAKE[:12] not in out, out)
check("F7 Dateiname genannt", "a.json" in out)
rc, out, _ = _leak({"neu.txt": FAKE.encode()})
check("F8 Muster in neuer, nicht verfolgter Datei → rot", rc == 1, out)
rc, out, _ = _leak({"d.jsonl.gz": gzip.compress(FAKE.encode())})
check("F9 Muster in .gz → rot", rc == 1, out)
_ph = ("sk" + "-ant-").encode()
_gold = (ROOT / "tests/golden/report_outer_page.html").read_bytes()
check("F11 Golden (enthält den Hilfetext-Platzhalter) → kein Treffer",
      _ph in _gold and not any(p.search(_gold) for p in leak_check.PATTERNS))
_srcs = b"".join((ROOT / f).read_bytes() for f in ("generate_report.py", "ki_agent.py"))
check("F12 generate_report.py/ki_agent.py → kein Treffer",
      not any(p.search(_srcs) for p in leak_check.PATTERNS))
for _txt, _soll in ((b"x" + _ph + b"abcdefgh12345678901234567890", False),
                    (_ph + b"xxxxxxxxxxxxxxxxxxxxxxxx", False),
                    (b'"' + _ph + b"admin01-" + b"Y" * 40 + b'"', True)):
    check(f"F13 Muster-Form: {'Treffer' if _soll else 'kein Treffer'}",
          bool(any(p.search(_txt) for p in leak_check.PATTERNS)) == _soll)
check("F10 Präfix steht im Skript nicht am Stück",
      ("sk" + "-ant-") not in (ROOT / "scripts/leak_check.py").read_text(encoding="utf-8"))

print()
if FAILS:
    print(f"FEHLGESCHLAGEN: {len(FAILS)}")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("ALLE TESTS GRÜN")
