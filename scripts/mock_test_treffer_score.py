#!/usr/bin/env python3
"""Mock-Tests Treffer-Score (unvalidiert) — SUW-Schatten-Wert (15.11.2026).

Kein Netz. (a) Auswahl, Scores und gespeicherte Reihenfolge der Top-10 lesen
das Feld nie; (b) die Ansicht sortiert danach. Dazu: Rechenkern-Wiederverwendung
(Hand-Beispiel), Rang/Gleichstand, „leer statt Abbruch“ bei FINRA-/Yahoo-
Ausfall und Zeitlimit, Zwischenspeicher, Anzeige/Rundung, Workflow-Einträge.
"""
from __future__ import annotations

import ast
import copy
import json
import pathlib
import sys
import tempfile
from datetime import date, datetime, timedelta

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import treffer_score as T  # noqa: E402
import suw_eval as S  # noqa: E402

FAILS: list[str] = []


def check(name, cond, detail=""):
    print(("OK  " if cond else "FAIL") + f"  {name}" + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


D = date(2026, 9, 15)
from zoneinfo import ZoneInfo as _ZI
from datetime import datetime as _DT
NOW_PC = _DT(2026, 9, 15, 17, 0, tzinfo=_ZI("America/New_York"))  # gültiger Postclose (Vintage-Guard)
NOHOL: frozenset = frozenset()
W = S.window_days(D, holidays=NOHOL)


def finra_text(sv_by_sym: dict) -> str:
    return ("Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market\n"
            + "".join(f"x|{k}|{v}|0|1|Q\n" for k, v in sv_by_sym.items()))


def make_fetch(sv_fn, calls=None):
    def f(d, timeout):
        if calls is not None:
            calls.append(d)
        return finra_text(sv_fn(d)), "ok"
    return f


def stock(t, price, **kw):
    s = {"ticker": t, "price": price, "letzte_zeile": "vollstaendig", "bar_date": D.isoformat(),
         "score": 70.0}
    s.update(kw)
    return s


# 10 Tage sv=1 @ 10 $, 10 Tage sv=3 @ 20 $ → R = 17,5; c_D = 21 → +20 %
def closes_hand(tickers, start, end_excl):
    out = {}
    for t in tickers:
        out[t] = {d: (10.0 if i < 10 else 20.0) for i, d in enumerate(W)}
    return out


def sv_hand(d):
    i = W.index(d)
    return {"AA": 1 if i < 10 else 3, "BB": 1 if i < 10 else 3, "CC": 1}


# ── 1) Rechenkern + Hand-Beispiel ───────────────────────────────────────────
with tempfile.TemporaryDirectory() as td:
    top = [stock("AA", 21.0), stock("BB", 17.5), stock("CC", 30.0, letzte_zeile="vortag_rueckfall")]
    before = copy.deepcopy(top)
    items, info = T.compute_for_top10(top, D, cache_dir=td, fetch_finra=make_fetch(sv_hand),
                                      fetch_closes=closes_hand, holidays=NOHOL)
    by = {it["ticker"]: it for it in items}
    check("01 Hand-Beispiel: R = 17,5, c_D 21 → +20,0000 %", by["AA"]["wert"] == 20.0
          and by["AA"]["r"] == 17.5 and by["AA"]["fehlende_tage"] == 0, str(by["AA"]))
    check("02 c_D = R → 0,0 %", by["BB"]["wert"] == 0.0)
    check("03 vortag_rueckfall → kein Wert, Grund „Tagesschluss fehlt“, kein Rang",
          by["CC"]["wert"] is None and by["CC"]["grund"] == "Tagesschluss fehlt" and by["CC"]["rang"] is None)
    check("04 Rang 1/2, N = Einträge mit Wert", by["AA"]["rang"] == 1 and by["BB"]["rang"] == 2
          and by["AA"]["n_mit_wert"] == 2 and by["CC"]["n_mit_wert"] == 2)
    check("05 Top-10-Dicts unverändert (reine Leseoperation)", top == before)
    check("06 Stand immer vorläufig, Datum = Berichtstag", all(it["stand"] == "vorläufig"
          and it["datum"] == D.isoformat() for it in items))
    alt = T.compute_for_top10([stock("AA", 21.0, bar_date="2026-09-14")], D, cache_dir=td,
                              fetch_finra=make_fetch(sv_hand), fetch_closes=closes_hand, holidays=NOHOL)[0]
    check("07 Bar-Datum ≠ Berichtstag → Tagesschluss fehlt", alt[0]["grund"] == "Tagesschluss fehlt")
    # Zwischenspeicher: zweiter Lauf ohne Abruf
    calls: list = []
    T.compute_for_top10([stock("AA", 21.0)], D, cache_dir=td, fetch_finra=make_fetch(sv_hand, calls),
                        fetch_closes=closes_hand, holidays=NOHOL)
    check("08 Zwischenspeicher: zweiter Lauf lädt keine FINRA-Datei", calls == [])
    for i in range(30):
        (pathlib.Path(td) / f"CNMSshvol2025{i:04d}.txt").write_text("x", encoding="utf-8")
    T.prune_cache(td, keep=25)
    check("09 Zwischenspeicher behält 25 Börsentage", len(list(pathlib.Path(td).glob("CNMSshvol*.txt"))) == 25)

# ── 2) Rang und Gleichstand ─────────────────────────────────────────────────
its = [{"ticker": "Z", "pool_position": 3, "wert": 5.0}, {"ticker": "Y", "pool_position": 1, "wert": 5.0},
       {"ticker": "X", "pool_position": 1, "wert": 5.0}, {"ticker": "W", "pool_position": 2, "wert": None},
       {"ticker": "V", "pool_position": 4, "wert": 9.0}]
T.assign_ranks(its)
r = {i["ticker"]: i["rang"] for i in its}
check("10 Gleichstand: pool_position, dann Ticker; ohne Wert kein Rang",
      r == {"V": 1, "X": 2, "Y": 3, "Z": 4, "W": None} and its[0]["n_mit_wert"] == 4, str(r))

# ── 3) Leer statt Abbruch ───────────────────────────────────────────────────
with tempfile.TemporaryDirectory() as td:
    def boom_finra(d, timeout):
        raise RuntimeError("FINRA weg")

    def boom_yahoo(*a):
        raise RuntimeError("Yahoo weg")
    try:
        a, _ = T.compute_for_top10([stock("AA", 21.0)], D, cache_dir=td, fetch_finra=boom_finra,
                                   fetch_closes=closes_hand, holidays=NOHOL)
        ok = a[0]["wert"] is None and a[0]["grund"]
    except Exception as exc:  # noqa: BLE001
        ok = False
        a = str(exc)
    check("11 FINRA wirft → Feld leer, keine Exception", ok, str(a))
    b, info_b = T.compute_for_top10([stock("AA", 21.0)], D, cache_dir=td, fetch_finra=make_fetch(sv_hand),
                                    fetch_closes=boom_yahoo, holidays=NOHOL)
    check("12 Yahoo wirft → kein Wert (zu viele fehlende Tage), keine Exception",
          b[0]["wert"] is None and b[0]["grund"] == "zu_viele_fehlende_tage" and "yahoo_fehler" in info_b)
with tempfile.TemporaryDirectory() as td:
    t = [0.0]
    calls = []

    def slow_fetch(d, timeout):
        calls.append(d)
        t[0] += 7.0
        return finra_text(sv_hand(d)), "ok"
    c, info_c = T.compute_for_top10([stock("AA", 21.0)], D, cache_dir=td, fetch_finra=slow_fetch,
                                    fetch_closes=closes_hand, holidays=NOHOL, clock=lambda: t[0])
    check("13 Zeitlimit 60 s: Abrufe danach unterbleiben, Wert leer",
          len(calls) == 9 and c[0]["wert"] is None and len(info_c["finra"]["fehlend"]) == 11,
          f"{len(calls)} {info_c}")

# ── 4) Anwenden im Lauf (generate_report._apply_treffer_score) ──────────────
# generate_report über das Golden-Harness laden (stubbt yfinance/requests/bs4 —
# CI läuft auf stdlib + jinja2 + pyyaml).
import importlib.util  # noqa: E402
_spec = importlib.util.spec_from_file_location(
    "golden_harness_ts", ROOT / "scripts" / "mock_test_outer_page_golden.py")
golden = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(golden)
gr = golden.gr

def sv_wl(d):
    v = sv_hand(d)
    v["WL"] = v["AA"]
    return v


BERLIN_FIX = datetime(2026, 9, 15, 17, 42, tzinfo=__import__("zoneinfo").ZoneInfo("Europe/Berlin"))

with tempfile.TemporaryDirectory() as td:
    dp = pathlib.Path(td) / "suw_daily.jsonl"
    top = [stock("AA", 21.0, score=82.0, conviction={"score": 70}), stock("BB", 17.5, score=71.0)]
    wl = [stock("WL", 21.0)]
    before = copy.deepcopy(top)
    order_before = [s["ticker"] for s in top]

    def fake_compute(top10, rd, cache_dir=None, extra=(), intraday=False):
        return T.compute_for_top10(top10, rd, cache_dir=td, fetch_finra=make_fetch(sv_wl),
                                   fetch_closes=closes_hand, holidays=NOHOL,
                                   extra=extra, intraday=intraday)
    gr._apply_treffer_score(top, "postclose", D, compute=fake_compute, daily_path=dp, extra=wl, now_et=NOW_PC)
    check("14 Postclose: nur Feld treffer_score neu, Reihenfolge + alle anderen Felder gleich",
          [s["ticker"] for s in top] == order_before
          and all({k: v for k, v in s.items() if k != "treffer_score"} == b for s, b in zip(top, before)))
    rows = [json.loads(x) for x in dp.read_text(encoding="utf-8").splitlines()]
    check("15 suw_daily.jsonl: nur die Top-10 (keine Watchlist), 4 Nachkommastellen",
          len(rows) == 2 and rows[0]["wert"] == 20.0 and rows[0]["stand"] == "vorläufig"
          and "WL" not in {r["ticker"] for r in rows}, rows)
    check("15b Postclose-Watchlist: Wert ohne Rang, als Watchlist markiert",
          wl[0]["treffer_score"]["wert"] == 20.0 and wl[0]["treffer_score"]["rang"] is None
          and wl[0]["treffer_score"]["watchlist"] is True
          and top[0]["treffer_score"]["rang"] == 1 and top[0]["treffer_score"]["n_mit_wert"] == 2)
    dp_bytes = dp.read_bytes()

    # Vorschau-Lauf: c_D = aktueller Kurs desselben Laufs
    pre = [stock("AA", 24.5, bar_date="2026-09-14"), stock("BB", 17.5, letzte_zeile="vortag_rueckfall")]
    pwl = [stock("WL", 35.0)]
    gr._apply_treffer_score(pre, "premarket", D, compute=fake_compute, daily_path=dp,
                            extra=pwl, now_berlin=BERLIN_FIX)
    ta, tb, tw = (x["treffer_score"] for x in (pre[0], pre[1], pwl[0]))
    check("16 Vorschau: Wert mit aktuellem Kurs (24,5 / R 17,5 → +40 %), Bar-Datum egal",
          ta["wert"] == 40.0 and tb["wert"] == 0.0, (ta, tb))
    check("16b Vorschau: Rang nur unter den Top-10 desselben Laufs, Watchlist ohne Rang",
          ta["rang"] == 1 and tb["rang"] == 2 and ta["n_mit_wert"] == 2
          and tw["rang"] is None and tw["watchlist"] is True and tw["wert"] == 100.0)
    check("16c Vorschau: „vorläufig HH:MM Uhr“ (Berlin wie Kopfzeile)",
          ta["zeit"] == "17:42 Uhr" and not ta.get("aus_postclose")
          and "vorläufig 17:42 Uhr" in gr._treffer_pillar_html(pre[0]))
    check("16d Vorschau schreibt suw_daily.jsonl NIE (Freeze-Trennung, byte-gleich)",
          dp.read_bytes() == dp_bytes)

    # Rückfall: Tagesberechnung ohne Wert → letzter Abendwert ≤ 3 Handelstage
    td_leer = tempfile.mkdtemp()   # leerer Zwischenspeicher → FINRA scheitert wirklich

    def fail_compute(top10, rd, cache_dir=None, extra=(), intraday=False):
        return T.compute_for_top10(top10, rd, cache_dir=td_leer,
                                   fetch_finra=lambda d, timeout: (None, "fehler"),
                                   fetch_closes=closes_hand, holidays=NOHOL,
                                   extra=extra, intraday=intraday)
    D3 = date(2026, 9, 18)   # Fr: 3 Handelstage nach Di 15.09.
    D4 = date(2026, 9, 21)   # Mo: 4 Handelstage nach Di 15.09.
    r3 = [stock("AA", 30.0), stock("NEU", 5.0)]
    gr._apply_treffer_score(r3, "premarket", D3, compute=fail_compute, daily_path=dp,
                            now_berlin=BERLIN_FIX)
    f3 = r3[0]["treffer_score"]
    check("17a Rückfall (3 Handelstage alt): Abendwert mit „Stand TT.MM.“, OHNE Rang",
          f3["wert"] == 20.0 and f3["aus_postclose"] and f3["rang"] is None
          and "Stand 15.09." in gr._treffer_pillar_html(r3[0])
          and "Rang " not in gr._treffer_pillar_html(r3[0]).split("title=")[0]
          and 'treffer-sub' not in gr._treffer_pillar_html(r3[0])
          and gr._treffer_data_attr(r3[0]) == "", f3)
    check("17b ohne Abendwert → „—“ mit Grund, nie 0",
          r3[1]["treffer_score"]["wert"] is None and r3[1]["treffer_score"]["grund"]
          and ">—<" in gr._treffer_pillar_html(r3[1])
          and ">0,0" not in gr._treffer_pillar_html(r3[1]))
    r4 = [stock("AA", 30.0)]
    gr._apply_treffer_score(r4, "premarket", D4, compute=fail_compute, daily_path=dp,
                            now_berlin=BERLIN_FIX)
    f4 = r4[0]["treffer_score"]
    check("17c Rückfall-Grenze: 4 Handelstage alt → „—“ mit Grund „älter als 3 Handelstage“",
          f4["wert"] is None and "älter als 3 Handelstage" in str(f4["grund"]), f4)
    check("17d Grenze 3 zählt, 4 nicht (Handelstage; Wochenende zählt nicht)",
          T.trading_days_since("2026-09-15", D3) == 3 and T.trading_days_since("2026-09-15", D4) == 4
          and T.RUECKFALL_MAX_HANDELSTAGE == 3)
    check("17e Rückfall-Läufe schreiben suw_daily.jsonl nicht", dp.read_bytes() == dp_bytes)

    # Vorschau vor 09:30 ET / an Nicht-Handelstag: keine Berechnung (Guardian 23.11.)
    calls = []

    def spy_compute(top10, rd, cache_dir=None, extra=(), intraday=False):
        calls.append((len(top10), len(extra), intraday))
        return fake_compute(top10, rd, cache_dir=cache_dir, extra=extra, intraday=intraday)
    ZB = __import__("zoneinfo").ZoneInfo("Europe/Berlin")
    pre_open = [stock("AA", 30.0)]
    gr._apply_treffer_score(pre_open, "premarket", D, compute=spy_compute, daily_path=dp,
                            now_berlin=datetime(2026, 9, 15, 15, 0, tzinfo=ZB))  # 09:00 ET
    fp = pre_open[0]["treffer_score"]
    check("16e vor 09:30 ET: keine Berechnung, Rückfall auf Abendwert ohne Rang",
          calls == [] and fp["aus_postclose"] and fp["rang"] is None
          and fp["grund_tagsueber"] == T.GRUND_VOR_OEFFNUNG, (calls, fp))
    sat = [stock("NEU", 5.0)]
    gr._apply_treffer_score(sat, "premarket", date(2026, 9, 19), compute=spy_compute,
                            daily_path=dp, now_berlin=datetime(2026, 9, 19, 17, 42, tzinfo=ZB))
    check("16f Nicht-Handelstag: keine Berechnung, „—“ mit Grund „kein Handelstag“",
          calls == [] and sat[0]["treffer_score"]["wert"] is None
          and T.GRUND_KEIN_HANDELSTAG in str(sat[0]["treffer_score"]["grund"]))
    check("16g Vorschau-Gate schreibt suw_daily.jsonl nicht", dp.read_bytes() == dp_bytes)

    # Postclose: Top-10-Abruf ohne Watchlist; Watchlist-Fehler trifft Top-10 nicht
    with tempfile.TemporaryDirectory() as td2:
        dp2 = pathlib.Path(td2) / "suw_daily.jsonl"
        calls2 = []

        def wl_fails(top10, rd, cache_dir=None, extra=(), intraday=False):
            calls2.append((len(top10), len(extra), intraday))
            if extra:
                raise RuntimeError("watchlist-abruf kaputt")
            return fake_compute(top10, rd, cache_dir=cache_dir, extra=extra, intraday=intraday)
        t2 = [stock("AA", 21.0), stock("BB", 17.5)]
        w2 = [stock("WL", 21.0)]
        gr._apply_treffer_score(t2, "postclose", D, compute=wl_fails, daily_path=dp2, extra=w2, now_et=NOW_PC)
        rows2 = [json.loads(x) for x in dp2.read_text(encoding="utf-8").splitlines()]
        check("15c Postclose: Top-10-Abruf ohne Watchlist (getrennt), Watchlist-Fehler → "
              "Top-10-Werte + suw_daily.jsonl unberührt",
              calls2 == [(2, 0, False), (0, 1, False)] and len(rows2) == 2
              and t2[0]["treffer_score"]["wert"] == 20.0
              and w2[0]["treffer_score"]["wert"] is None
              and w2[0]["treffer_score"]["grund"] == "nicht_berechnet", (calls2, rows2))

    def raising(*a, **k):
        raise RuntimeError("kaputt")
    x = [stock("AA", 21.0)]
    try:
        gr._apply_treffer_score(x, "postclose", D, compute=raising, daily_path=dp, now_et=NOW_PC)
        ok17 = x[0]["treffer_score"]["wert"] is None
    except Exception:  # noqa: BLE001
        ok17 = False
    check("17 Fehler im Treffer-Score bricht den Lauf nicht ab", ok17)

# ── 5) Anzeige: dritte Säule ────────────────────────────────────────────────
def pil(t):
    return gr._treffer_pillar_html({"treffer_score": t})


p1 = pil({"wert": 12.4312, "rang": 3, "n_mit_wert": 10, "zeit": "11:42 Uhr"})
check("18 Säule: „+12,4 %“, „Rang 3 von 10“, Schild, Label",
      "+12,4 %" in p1 and "Rang 3 von 10" in p1 and gr.TREFFER_SCHILD in p1
      and "UNVALIDIERT · TEST LÄUFT" in p1 and ">Treffer-Score<" in p1)
check("19 Rundung eine Stelle, Minus, Null", "−2,5 %" in pil({"wert": -2.46, "rang": 1, "n_mit_wert": 1})
      and "0,0 %" in pil({"wert": -0.04, "rang": 1, "n_mit_wert": 1}))
import re as _re  # noqa: E402
hi = pil({"wert": 85.0, "rang": 1, "n_mit_wert": 10})
lo = pil({"wert": -60.0, "rang": 10, "n_mit_wert": 10})
_strip = lambda h: _re.sub(r'class="treffer-value">[^<]*<', "", _re.sub(r"Rang \d+", "", h))  # noqa: E731
check("19b Farbe hängt NICHT vom Wert ab (gleiches Markup bis auf Zahl/Rang, kein style, kein Balken)",
      _strip(hi) == _strip(lo) and "style=" not in hi and "pillar-bar" not in hi
      and "#22c55e" not in hi and "#ef4444" not in hi and "#f59e0b" not in hi)
check("19c Säule ohne cockpit-pillar-value (S9 zählt genau 2 Säulen-Werte je Karte)",
      "cockpit-pillar-value" not in hi and "cockpit-pillar-value" not in lo)
r_none = pil({"wert": None, "grund": "zu_viele_fehlende_tage"})
check("20 ohne Wert „—“ mit Grund, nie 0",
      'treffer-value">—<' in r_none and "zu_viele_fehlende_tage" in r_none and "0,0" not in r_none)
check("21 Abendwert: „Stand TT.MM.“", "Stand 15.09." in pil({"wert": 1.0, "rang": 1, "n_mit_wert": 1,
                                                           "datum": "2026-09-15", "aus_postclose": True}))
check("21b Watchlist: „Watchlist“ statt Rang",
      "Watchlist" in pil({"wert": 3.0, "rang": None, "watchlist": True, "zeit": "11:42 Uhr"})
      and 'class="treffer-sub">Rang' not in pil({"wert": 3.0, "rang": None, "watchlist": True}))
check("22 ohne Feld → keine Säule, kein Satz, kein Attribut",
      gr._treffer_pillar_html({}) == "" and gr._treffer_detail_row_html({}) == ""
      and gr._treffer_data_attr({}) == "")
check("23 data-treffer nur mit Rang (4 Stellen); Rückfall/Watchlist ohne",
      gr._treffer_data_attr({"treffer_score": {"wert": 13.6512, "rang": 2}}) == ' data-treffer="13.6512"'
      and gr._treffer_data_attr({"treffer_score": {"wert": 13.6512, "rang": None}}) == "")
check("24 Detail-Satz mit Pflichttext (Gegenprobe, Kein Kaufsignal, neutrale Farbe)",
      all(x in gr.TREFFER_NOTE for x in ("Misst, ob die Leerverkäufer der letzten 20 Tage im Minus sitzen.",
                                         "In Prüfung, Ergebnis ca. Februar 2027.",
                                         "Kein Kaufsignal.", "aktuellen Kurs", "Stand TT.MM.",
                                         "Gegenprobe an 30 anderen Aktien (2025/26): nicht bestätigt, "
                                         "dort zeigte der Wert in die Gegenrichtung. Richtung offen bis "
                                         "zum Test.", "keine Ampel")))
cp = gr._card_cockpit_html(0, {"ticker": "AA", "price": 1.0, "score": 70.0, "ki_signal_score": 40,
                               "treffer_score": {"wert": 5.0, "rang": 1, "n_mit_wert": 1}})
check("24b Cockpit: Säule unter KI in der Säulen-Spalte (Reihenfolge Setup, KI, Treffer)",
      cp.index('data-sb="setup"') < cp.index('data-sb="ki"') < cp.index('data-sb="treffer"')
      < cp.index('cockpit-donut-wrap') and "cockpit-treffer\"" not in cp)
_panel_rows, _ = gr._score_confidence_rows_html({"setup": {"n": 5, "data_tier": "klein"}})
_suw_li = next((li for li in _panel_rows.split("<li>") if "Treffer-Score (SUW)" in li), "")
check("24b Panel-Zeile Treffer-Score (SUW) nennt die Gegenprobe (Halbsatz, ohne Zahl)",
      "Gegenprobe an anderen Aktien: nicht bestätigt, Richtung offen" in _suw_li)

# ── 6) (a) Auswahl/Scores/Reihenfolge lesen das Feld nie ────────────────────
src_gr = (ROOT / "generate_report.py").read_text(encoding="utf-8")
tree = ast.parse(src_gr)
forbidden = {"score", "score_bonus", "_compute_sub_scores", "apply_conviction_scores",
             "compute_conviction_score", "apply_score_smoothing", "apply_late_runner_penalty",
             "apply_agent_boost", "apply_monster_score", "compute_earliness_pts", "_drivers_breakdown",
             "compute_exit_score", "process_exit_signals", "_wl_card_payload",
             "_build_chat_synthesis_ctx", "_write_app_data_json"}
hits = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in forbidden
        and "treffer" in ast.get_source_segment(src_gr, n).lower()]
check("25 Score-/Conviction-/Filter-/Export-Funktionen lesen treffer nie", hits == [], str(hits))
other = [f for f in ("backtest_history.py", "matured_export.py", "score_inflation_log.py", "ki_agent.py",
                     "scripts/suw_eval.py", "scripts/freeze_eval.py")
         if any(tok in (ROOT / f).read_text(encoding="utf-8")
                for tok in ("treffer_score", "suw_daily", "data-treffer"))]
check("26 Backtest/Export/KI-Agent/Freeze-Auswertung lesen Feld und Datei nie", other == [], str(other))
i_conv = src_gr.index("apply_conviction_scores(top10, _anomalies_today")
i_bt = src_gr.index("_n_backtest_appended = _append_backtest_entries(")
i_ts = src_gr.index("_apply_treffer_score(top10, run_phase, _report_day,\n                         extra=_wl_outsiders_for_pool, now_et=_vg_now_et)")
i_html = src_gr.index("html = generate_html(top10, report_date")
check("27 Aufruf nach Conviction und Backtest-Append, vor generate_html", i_conv < i_bt < i_ts < i_html)

# ── 7) (b) Ansichts-Sortierung ──────────────────────────────────────────────
js = src_gr[src_gr.index("const _SORT_KEY = 'squeeze_sort_mode';"):src_gr.index("// ── Dark Mode")]
check("28 Speicherbare Modi ohne treffer; treffer nur Ansicht",
      "const _SORT_VALID = ['setup', 'ki', 'conviction'];" in js and "const _SORT_VIEW_ONLY = ['treffer'];" in js)
sm = js[js.index("function setSortMode"):]
check("29 setSortMode('treffer') schreibt localStorage nie",
      sm.index("_SORT_VIEW_ONLY.indexOf(mode) >= 0") < sm.index("localStorage.setItem")
      and "return;" in sm[:sm.index("localStorage.setItem")])
check("30 Laden: unbekannter/treffer-Wert → setup", "if (_SORT_VALID.indexOf(cur) < 0) cur = 'setup';" in js)
check("31 Sortierung: data-treffer absteigend, ohne Wert ans Ende, Basis Server-Reihenfolge",
      "parseFloat(b.dataset.treffer) - parseFloat(a.dataset.treffer)" in js and "if (ah) return -1;" in js
      and "dataset.setupRank" in js[js.index("m === 'treffer'"):js.index("m === 'ki'")])
menu = src_gr[src_gr.index('id="menu-sort-submenu"'):src_gr.index('id="menu-sort-submenu"') + 1500]
check("32 Menü: vierter Eintrag unter Conviction, voller Wortlaut",
      menu.index("Conviction-Score") < menu.index("Treffer-Score (unvalidiert)")
      and 'id="menu-sort-check-treffer"' in menu)

# ── 8) Panel, Workflow, Datei, Digest ───────────────────────────────────────
rows_html, _ = gr._score_confidence_rows_html({"setup": {"n": 10, "data_tier": "klein"},
                                                "computed_at": "x"})
check("33 Panel-Zeile: Test läuft x von 60, Erkundung kein Beleg, grau",
      "Treffer-Score (SUW)" in rows_html and "von 60 Einstiegstagen" in rows_html
      and "Erkundung, kein Beleg" in rows_html and "conf-kind-heuristic" in rows_html[rows_html.index("Treffer-Score (SUW)"):])
wf = (ROOT / ".github/workflows/daily-squeeze-report.yml").read_text(encoding="utf-8")
check("34 Workflow: actions/cache finra_cache vor Generate, git add suw_daily.jsonl",
      "path: finra_cache" in wf and wf.index("path: finra_cache") < wf.index("name: Generate squeeze report")
      and "git add suw_daily.jsonl" in wf)
check("35 finra_cache/ nie im Repo", "finra_cache/" in (ROOT / ".gitignore").read_text(encoding="utf-8"))
with tempfile.TemporaryDirectory() as td:
    p = pathlib.Path(td) / "d.jsonl"
    T.append_daily([{"datum": "2026-09-15", "ticker": "AA", "wert": 1.0, "rang": 1, "n_mit_wert": 1,
                     "stand": "vorläufig"},
                    {"datum": "2026-09-15", "ticker": "BB", "wert": None, "rang": None, "n_mit_wert": 1,
                     "stand": "vorläufig"}], p,
                   now=datetime(2026, 9, 15, 21, 30, tzinfo=__import__("datetime").timezone.utc))
    check("36 Digest-Zeile „Treffer-Score: x/N mit Wert“",
          T.digest_line(p) == "📐 Treffer-Score: 1/2 mit Wert (Stand 15.09., vorläufig)", T.digest_line(p))
dg = (ROOT / "scripts" / "health_check_digest.py").read_text(encoding="utf-8")
check("37 Digest bindet die Zeile fail-soft ein", "treffer_score.digest_line(" in dg
      and "Treffer-Score-Digest unerwartet" in dg)
check("38 Rechenkern nur importiert (keine zweite SUW-Formel)",
      "suw_eval.suw_value(" in (ROOT / "treffer_score.py").read_text(encoding="utf-8")
      and "sv * c" not in (ROOT / "treffer_score.py").read_text(encoding="utf-8"))
# Feste Uhr wie mock_test_paper_c_marker/sparkline_view: der Render enthält einen
# sekundengenauen Zeitstempel (daily_run_ts_js); ohne feste Uhr wird v1 != v2,
# sobald ein Sekundenwechsel zwischen die beiden Renders fällt (CI-Flake 16.11.2026).
_orig_dt = gr.datetime
try:
    gr.datetime = golden._FixedDateTime
    gr._render_test(golden._fixture_stocks(), golden._FIXED_REPORT_DATE)
    ok39 = True
except Exception:  # noqa: BLE001
    ok39 = False
finally:
    gr.datetime = _orig_dt
check("39 v1 == v2 mit Treffer-Score-Fixture (_render_test)", ok39)

# ── Nachtrag #773 (03.12.2026): suw_daily nur aus einem gültigen Postclose ──────
from backtest_history import _vintage_gate_decision as _VG  # noqa: E402
with tempfile.TemporaryDirectory() as td7:
    dp7 = pathlib.Path(td7) / "suw_daily.jsonl"
    t7 = [stock("AA", 21.0), stock("BB", 17.5)]

    def fc7(top10, rd, cache_dir=None, extra=(), intraday=False):
        return T.compute_for_top10(top10, rd, cache_dir=td7, fetch_finra=make_fetch(sv_hand),
                                   fetch_closes=closes_hand, holidays=NOHOL,
                                   intraday=intraday)
    ET = __import__("zoneinfo").ZoneInfo("America/New_York")
    early = datetime(2026, 9, 15, 12, 1, tzinfo=ET)
    gr._apply_treffer_score([dict(x) for x in t7], "postclose", D, compute=fc7, daily_path=dp7, now_et=early)
    check("N1 (a) verfrühter Lauf (12:01 ET, before_close) schreibt nichts", not dp7.exists())
    # ungültige Bestandszeilen wie am 02.12. (berechnet 16:01 UTC = 12:01 EDT)
    dp7.write_text("".join(json.dumps({"datum": D.isoformat(), "ticker": t, "berechnet_utc":
                                       "2026-09-15T16:01:00+00:00"}) + "\n" for t in ("AA", "BB")),
                   encoding="utf-8")
    gr._apply_treffer_score([dict(x) for x in t7], "postclose", D, compute=fc7, daily_path=dp7,
                            now_et=datetime(2026, 9, 15, 17, 0, tzinfo=ET))
    rows7 = [json.loads(x) for x in dp7.read_text(encoding="utf-8").splitlines()]
    check("N2 (b) gültiger Lauf nach verfrühtem schreibt alle Top-10-Zeilen (ungültige blockieren nicht)",
          len(rows7) == 4 and sum(1 for r in rows7 if r["berechnet_utc"].startswith("2026-09-15T16:01")) == 2,
          str(len(rows7)))
    raw7 = dp7.read_bytes()
    gr._apply_treffer_score([dict(x) for x in t7], "postclose", D, compute=fc7, daily_path=dp7,
                            now_et=datetime(2026, 9, 16, 1, 0, tzinfo=ET))
    check("N3 (c) zweiter gültiger Lauf (Nachtlauf) schreibt 0, Datei byte-gleich", dp7.read_bytes() == raw7)
    n = T.append_daily([{"datum": "2026-11-26", "ticker": "CC"}], dp7, gate_fn=_VG)
    check("N4 (d) Feiertag 26.11. schreibt 0", n == 0 and dp7.read_bytes() == raw7)
    check("N5 bestehende Zeilen nie geändert (nur angehängt)", dp7.read_bytes().startswith(
        "".join(json.dumps({"datum": D.isoformat(), "ticker": t, "berechnet_utc": "2026-09-15T16:01:00+00:00"})
                + "\n" for t in ("AA", "BB")).encode("utf-8")))
# echte Bestandszeilen: genau 26.11., 02.12. 17:01 UTC und 03.12. 21:09 UTC ungültig
_real = [json.loads(x) for x in (ROOT / "suw_daily.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
_bad = sorted({(r["datum"], r["berechnet_utc"][:16]) for r in _real if not T._row_valid(r, _VG)})
_exp = {("2026-11-26", "2026-11-27T03:46"), ("2026-12-02", "2026-12-02T17:01"), ("2026-12-03", "2026-12-03T21:09")}
check("N6 echte Datei: ungültige Läufe = Feiertag + zwei verfrühte (andere gültig)",
      set(_bad) <= _exp and {("2026-11-26", "2026-11-27T03:46"), ("2026-12-02", "2026-12-02T17:01")} <= set(_bad),
      str(_bad))
# N8 (Guardian #776): synthetische Datei, in der die UNGÜLTIGE Zeile jeweils die
# letzte für Datum/Ticker bzw. der jüngste Tag ist — ohne Filter gewänne sie.
_rows8 = [
    {"datum": "2026-12-03", "ticker": "AA", "wert": 1.0, "berechnet_utc": "2026-12-03T21:43:00+00:00"},
    {"datum": "2026-12-03", "ticker": "AA", "wert": 2.0, "berechnet_utc": "2026-12-03T21:09:00+00:00"},
    {"datum": "2026-12-04", "ticker": "AA", "wert": 3.0, "berechnet_utc": "2026-12-04T17:00:00+00:00"},
]
_all_append = lambda *_a, **_k: ("append", "ok")  # noqa: E731 — Gegenprobe ohne Filterwirkung
with tempfile.TemporaryDirectory() as _td8:
    _p8 = pathlib.Path(_td8) / "suw_daily.jsonl"
    _p8.write_text("".join(json.dumps(r) + "\n" for r in _rows8), encoding="utf-8")
    _d8, _r8 = T.load_last_postclose(_p8, gate_fn=_VG)
    _lv8 = T.load_last_value_per_ticker(_p8, gate_fn=_VG)
    _d8g, _r8g = T.load_last_postclose(_p8, gate_fn=_all_append)
    _lv8g = T.load_last_value_per_ticker(_p8, gate_fn=_all_append)
check("N8 Leser überspringen ungültige Zeilen (verfrühter Lauf gewinnt nie, auch als letzte Zeile)",
      _d8 == "2026-12-03" and _r8["AA"]["wert"] == 1.0 and _lv8["AA"]["wert"] == 1.0,
      f"{_d8} {_r8.get('AA', {}).get('wert')} {_lv8.get('AA', {}).get('wert')}")
check("N8 Gegenprobe: ohne Filterwirkung gewönne die ungültige Zeile (Test hat Zähne)",
      _d8g == "2026-12-04" and _r8g["AA"]["wert"] == 3.0 and _lv8g["AA"]["wert"] == 3.0)
_d_last, _rows_last = T.load_last_postclose(ROOT / "suw_daily.jsonl", gate_fn=_VG)
_lv = T.load_last_value_per_ticker(ROOT / "suw_daily.jsonl", gate_fn=_VG)
check("N8 echte Datei: Leser liefern nur gültige Zeilen",
      all(T._row_valid(r, _VG) for r in _rows_last.values()) and all(T._row_valid(r, _VG) for r in _lv.values()),
      str(_d_last))
_src = (ROOT / "generate_report.py").read_text(encoding="utf-8")
_m = _src.index('_vg_now_et = datetime.now(ZoneInfo("America/New_York"))')
check("N9 EINE Uhrzeit für Backtest-Append, Pool-Schatten, Sucher-Schatten und suw_daily (nach der KI-Berechnung)",
      _src.count("now_et=_vg_now_et") == 4 and _m < _src.index("now_et=_vg_now_et")
      and _src.index("_fresh_ki_signals = _compute_fresh_ki_signals_for_backtest(top10)") < _m)
_dw = (ROOT / ".github/workflows/health_check_digest.yml").read_text(encoding="utf-8")
check("N10 Digest-Workflow installiert yfinance (Guard für die Treffer-Zeile)",
      "pip install requests yfinance" in _dw)
_i = _src.index("def _apply_treffer_score(")
_seg = _src[_i:_src.index("\ndef ", _i + 10)]
check("N7 generate_report: Vintage-Guard vor append_daily, gleiche Funktion, Logzeile mit Grund",
      _seg.index("_vintage_gate_decision") < _seg.index("_ts.append_daily(") and
      "suw_daily nicht geschrieben — Vintage-Guard" in _seg and "gate_fn=_vg" in _seg)

# ── Treffer-Kachel (Easy-Entscheid 01.12.2026): Split-Hinweis + „Stand TT.MM.“ ──
def closes_split(splits_by_t):
    def f(tickers, start, end_excl, *, splits_out=None):
        out = closes_hand(tickers, start, end_excl)
        if splits_out is not None:
            for t in tickers:
                if t in splits_by_t:
                    splits_out[t] = dict(splits_by_t[t])
        return out
    return f


with tempfile.TemporaryDirectory() as td:
    top = [stock("AA", 21.0), stock("BB", 17.5), stock("CC", 21.0)]
    base, _ = T.compute_for_top10(top, D, cache_dir=td, fetch_finra=make_fetch(sv_hand),
                                  fetch_closes=closes_hand, holidays=NOHOL)
    # RETO-artig: AA Reverse-Split 1:10 mitten im Fenster; CC: zwei Splits (einer vor
    # dem Fenster, einer im Fenster); BB ohne Split; DD ohne Spalte (unbekannt).
    sp = {"AA": {W[7]: 0.1}, "BB": {}, "CC": {W[0] - timedelta(days=4): 2.0, W[12]: 3.0, W[15]: 0.5}}
    got, _ = T.compute_for_top10(top, D, cache_dir=td, fetch_finra=make_fetch(sv_hand),
                                 fetch_closes=closes_split(sp), holidays=NOHOL)
    gb = {it["ticker"]: it for it in got}
    check("K1 RETO-artig: Split im Fenster → Kennzeichen + Datum/Faktor",
          gb["AA"]["split_im_fenster"] is True
          and gb["AA"]["split_tage"] == [{"datum": W[7].isoformat(), "faktor": 0.1}], str(gb["AA"]))
    check("K2 ohne Split → False, leere Liste", gb["BB"]["split_im_fenster"] is False and gb["BB"]["split_tage"] == [])
    check("K3 zwei Splits im Fenster beide gelistet, Split vor dem Fenster nicht",
          [x["datum"] for x in gb["CC"]["split_tage"]] == [W[12].isoformat(), W[15].isoformat()])
    keys = ("wert", "rang", "n_mit_wert", "r", "c_d", "fehlende_tage", "grund", "stand", "datum")
    check("K4 Werte vor/nach identisch (Split wird NICHT umgerechnet)",
          all(a[k] == b[k] for a, b in zip(base, got) for k in keys))
    check("K5 Abruf-Attrappe ohne splits_out → Split unbekannt (None), Werte gleich",
          all(it["split_im_fenster"] is None and it["split_tage"] == [] for it in base))
    top_wl = [stock("DD", 21.0)]
    wl, _ = T.compute_for_top10([], D, cache_dir=td, fetch_finra=make_fetch(lambda d: {"DD": 1}),
                                fetch_closes=closes_split(sp), holidays=NOHOL, extra=top_wl)
    check("K6 Ticker ohne Split-Spalte → unbekannt (None)", wl[0]["split_im_fenster"] is None)
    boom = lambda tickers, start, end_excl, *, splits_out=None: (_ for _ in ()).throw(RuntimeError("x"))  # noqa: E731
    bad, _ = T.compute_for_top10(top, D, cache_dir=td, fetch_finra=make_fetch(sv_hand),
                                 fetch_closes=boom, holidays=NOHOL)
    check("K7 Yahoo-Fehler → Split unbekannt, kein Abbruch", all(it["split_im_fenster"] is None for it in bad))
    f = T.field_from_item(gb["AA"])
    check("K8 Feld treffer_score trägt split_im_fenster + split_tage (Erweiterung)",
          f["split_im_fenster"] is True and f["split_tage"][0]["faktor"] == 0.1
          and all(k in f for k in ("wert", "rang", "n_mit_wert", "datum", "stand", "grund")))
    p = pathlib.Path(td) / "suw_daily.jsonl"
    T.append_daily(got, p, now=datetime(2026, 9, 15, 21, 0), gate_fn=None)
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
    old_keys = {"schema_v", "datum", "ticker", "pool_position", "wert", "rang", "n_mit_wert", "stand",
                "grund", "c_d", "r", "fehlende_tage", "berechnet_utc"}
    check("K9 suw_daily: alte Schlüssel unverändert, nur zwei neue, schema_v bleibt",
          all(set(r) == old_keys | {"split_im_fenster", "split_tage"} and r["schema_v"] == T.SCHEMA_V
              for r in rows) and rows[0]["split_im_fenster"] is True)

# echter Abruf-Pfad mit einer yfinance-Attrappe (ohne pandas, ohne Netz)
class _Idx:
    def __init__(self, d):
        self._d = d

    def date(self):
        return self._d


class _Col:
    def __init__(self, m):
        self.m = m

    def items(self):
        return [(_Idx(d), v) for d, v in self.m.items()]


class _Frame:
    def __init__(self, cols):
        self.cols = cols
        self.empty = False

    def __getitem__(self, k):
        return self.cols[k]


_dl_kw = {}


def _fake_download(tickers, **kw):
    _dl_kw.update(kw)
    a = _Frame({"Close": _Col({W[0]: 10.0, W[1]: 11.0}), "Stock Splits": _Col({W[0]: 0.0, W[1]: 0.25})})
    b = _Frame({"Close": _Col({W[0]: 5.0})})  # ohne Split-Spalte
    return _Frame({"AA": a, "BB": b})


import types as _types  # noqa: E402
_saved_yf = sys.modules.get("yfinance")
sys.modules["yfinance"] = _types.SimpleNamespace(download=_fake_download)
try:
    _spl: dict = {}
    _cl = T._fetch_closes_yf(["AA", "BB"], W[0], D, splits_out=_spl)
    _cl2 = T._fetch_closes_yf(["AA", "BB"], W[0], D)
finally:
    if _saved_yf is not None:
        sys.modules["yfinance"] = _saved_yf
    else:
        sys.modules.pop("yfinance", None)
check("K10 Abruf: actions=True, auto_adjust=False, Ende exklusiv D",
      _dl_kw.get("actions") is True and _dl_kw.get("auto_adjust") is False and _dl_kw.get("end") == D.isoformat())
check("K11 Abruf: Split-Spalte gelesen (Faktor != 0), Ticker ohne Spalte fehlt (= unbekannt)",
      _spl == {"AA": {W[1]: 0.25}}, str(_spl))
check("K12 Abruf: Schlusskurse mit und ohne splits_out gleich", _cl == _cl2 == {"AA": {W[0]: 10.0, W[1]: 11.0}, "BB": {W[0]: 5.0}})
check("K13 _accepts_splits: echter Abruf ja, alte Attrappe nein",
      T._accepts_splits(T._fetch_closes_yf) and not T._accepts_splits(closes_hand))

ps = pil({"wert": 4.0, "rang": 1, "n_mit_wert": 3, "datum": "2026-09-15", "split_im_fenster": True,
          "split_tage": [{"datum": "2026-09-03", "faktor": 0.1}]})
check("K14 Kachel: „Split im Fenster“ + Tooltip mit Datum, Wert unverändert",
      "Split im Fenster" in ps and "03.09." in ps and "nicht umgerechnet" in ps and "+4,0\u00a0%" in ps)
pn = pil({"wert": 4.0, "rang": 1, "n_mit_wert": 3, "datum": "2026-09-15", "split_im_fenster": False})
pu = pil({"wert": 4.0, "rang": 1, "n_mit_wert": 3, "datum": "2026-09-15", "split_im_fenster": None})
check("K15 ohne Split / unbekannt → kein Hinweis", "Split" not in pn and "Split" not in pu)
check("K16 Abendwert (Postclose, ohne Zeit) → „Stand 15.09.“",
      "Stand 15.09." in pn and "vorläufig" not in pn.split("treffer-stand")[1])
pv = pil({"wert": 4.0, "rang": 1, "n_mit_wert": 3, "datum": "2026-09-15", "zeit": "17:42 Uhr"})
check("K17 Vorschau weiter „vorläufig HH:MM Uhr“, kein Stand", "vorläufig 17:42 Uhr" in pv and 'treffer-stand">Stand' not in pv)
p0 = pil({"wert": None, "grund": "Tagesschluss fehlt", "datum": "2026-09-15"})
check("K18 ohne Wert: kein Stand (nur „—“ + Grund)", "treffer-stand" not in p0 and "Tagesschluss fehlt" in p0)

sc = T.split_count_text([{"split_im_fenster": True}, {"split_im_fenster": False}, {"split_im_fenster": None}])
check("K19 Split-Zählung je Lauf", sc == "Split ja 1 · nein 1 · unbekannt 1", sc)
sa = T.split_count_text([{"split_im_fenster": None}, {}])
check("K20 alle unbekannt → Warnhinweis (nie still)", sa.startswith("⚠ Split-Kennzeichen fehlt") and "unbekannt 2" in sa, sa)
check("K21 Logzeile im Report nutzt die Zählung", "_ts.split_count_text(items[:n_top])" in (ROOT / "generate_report.py").read_text(encoding="utf-8"))

# ── Easy-Entscheid 05.12.2026 (Guardian #779, Fund 3): Etikett folgt dem Vintage-Guard ──
_ETZ = __import__("zoneinfo").ZoneInfo("America/New_York")


def stand_of(html):
    """Text des Etiketts (div treffer-stand), ohne Tooltip."""
    import re as _re
    m = _re.search(r'<div class="treffer-stand">([^<]*)</div>', html)
    return m.group(1) if m else ""

with tempfile.TemporaryDirectory() as tdg:
    dpg = pathlib.Path(tdg) / "suw_daily.jsonl"

    def fcg(top10, rd, cache_dir=None, extra=(), intraday=False):
        return T.compute_for_top10(top10, rd, cache_dir=tdg, fetch_finra=make_fetch(sv_wl),
                                   fetch_closes=closes_hand, holidays=NOHOL,
                                   extra=extra, intraday=intraday)

    def run_pc(now):
        tt, ww = [stock("AA", 21.0), stock("BB", 17.5)], [stock("WL", 21.0)]
        gr._apply_treffer_score(tt, "postclose", D, compute=fcg, daily_path=dpg, extra=ww, now_et=now)
        return tt, ww
    ta, wa = run_pc(datetime(2026, 9, 15, 17, 0, tzinfo=_ETZ))
    pa = gr._treffer_pillar_html(ta[0])
    check("G1 Guard erlaubt (17:00 ET) → „Stand 15.09.“, kein „vorläufig“, Rang bleibt",
          stand_of(pa) == "Stand 15.09." and "zeit" not in ta[0]["treffer_score"]
          and isinstance(ta[0]["treffer_score"]["rang"], int), ta[0]["treffer_score"])
    for hh, mm, lbl, berlin in ((12, 1, "12:01 ET", "18:01 Uhr"), (16, 9, "16:09 ET", "22:09 Uhr")):
        before = dpg.read_bytes() if dpg.exists() else b""
        tr, wr = run_pc(datetime(2026, 9, 15, hh, mm, tzinfo=_ETZ))
        pr = gr._treffer_pillar_html(tr[0])
        pw = gr._treffer_pillar_html(wr[0])
        check(f"G2 Guard lehnt ab ({lbl}) → „vorläufig {berlin}“ statt „Stand“ (Top-10 + Watchlist)",
              stand_of(pr) == f"vorläufig {berlin}" and stand_of(pw) == f"vorläufig {berlin}", pr[-300:])
        check(f"G3 ({lbl}) nur das Etikett: Wert und Rang wie im erlaubten Lauf, suw_daily unverändert",
              tr[0]["treffer_score"]["wert"] == ta[0]["treffer_score"]["wert"]
              and tr[0]["treffer_score"]["rang"] == ta[0]["treffer_score"]["rang"]
              and (dpg.read_bytes() if dpg.exists() else b"") == before)
    pv = gr._treffer_pillar_html({"treffer_score": {"wert": 4.0, "rang": 1, "n_mit_wert": 3,
                                                    "datum": "2026-09-15", "zeit": "17:42 Uhr"}})
    check("G4 Vorschau unverändert „vorläufig HH:MM Uhr“", stand_of(pv) == "vorläufig 17:42 Uhr")
    # Rückfall: ungültige (abgelehnte) Abendzeile 16.09. 12:01 ET + gültige 15.09. → Stand 15.09.
    dpr = pathlib.Path(tdg) / "suw_rf.jsonl"
    dpr.write_text(
        json.dumps({"datum": "2026-09-15", "ticker": "AA", "wert": 20.0, "stand": "vorläufig",
                    "berechnet_utc": "2026-09-15T21:00:00+00:00"}) + "\n"
        + json.dumps({"datum": "2026-09-16", "ticker": "AA", "wert": 99.0, "stand": "vorläufig",
                      "berechnet_utc": "2026-09-16T16:01:00+00:00"}) + "\n", encoding="utf-8")
    td_l = tempfile.mkdtemp()
    rr = [stock("AA", 30.0)]
    gr._apply_treffer_score(rr, "premarket", date(2026, 9, 17), daily_path=dpr, now_berlin=BERLIN_FIX,
                            compute=lambda t10, rd, cache_dir=None, extra=(), intraday=False:
                            T.compute_for_top10(t10, rd, cache_dir=td_l,
                                                fetch_finra=lambda d, timeout: (None, "fehler"),
                                                fetch_closes=closes_hand, holidays=NOHOL,
                                                extra=extra, intraday=intraday))
    prr = gr._treffer_pillar_html(rr[0])
    check("G5 Rückfall auf letzten GÜLTIGEN Abendwert → dessen „Stand 15.09.“ (abgelehnte 16.09. übersprungen)",
          rr[0]["treffer_score"].get("wert") == 20.0 and stand_of(prr) == "Stand 15.09.",
          rr[0]["treffer_score"])

# G6 (Guardian #779 Nachlauf): Guard wirft → „vorläufig“ (Lauf-Uhrzeit), nichts geschrieben, Wert/Rang gleich
import backtest_history as _BH  # noqa: E402
with tempfile.TemporaryDirectory() as tdx:
    dpx = pathlib.Path(tdx) / "suw_daily.jsonl"

    def fcx(top10, rd, cache_dir=None, extra=(), intraday=False):
        return T.compute_for_top10(top10, rd, cache_dir=tdx, fetch_finra=make_fetch(sv_wl),
                                   fetch_closes=closes_hand, holidays=NOHOL,
                                   extra=extra, intraday=intraday)
    _orig_vg = _BH._vintage_gate_decision
    _BH._vintage_gate_decision = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("kaputt"))
    try:
        tx = [stock("AA", 21.0), stock("BB", 17.5)]
        gr._apply_treffer_score(tx, "postclose", D, compute=fcx, daily_path=dpx,
                                now_et=datetime(2026, 9, 15, 17, 0, tzinfo=_ETZ))
    finally:
        _BH._vintage_gate_decision = _orig_vg
    px = gr._treffer_pillar_html(tx[0])
    check("G6 Guard wirft → „vorläufig 23:00 Uhr“, suw_daily nicht geschrieben, Wert/Rang wie G1",
          stand_of(px) == "vorläufig 23:00 Uhr" and not dpx.exists()
          and tx[0]["treffer_score"]["wert"] == ta[0]["treffer_score"]["wert"]
          and tx[0]["treffer_score"]["rang"] == ta[0]["treffer_score"]["rang"], tx[0]["treffer_score"])

print()
if FAILS:
    print(f"FEHLER: {len(FAILS)} Test(s) rot: {FAILS}")
    sys.exit(1)
print("Alle Tests grün.")
