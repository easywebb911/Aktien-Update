"""Probe E5 (Easy-Entscheid 30.11.2026): ändert ``actions=True`` den Batch-Abruf?

Vergleicht DENSELBEN Abruf wie ``generate_report.get_yfinance_batch``
(``yf.download(tickers, period="1y", group_by="ticker", auto_adjust=True,
threads=True)``) einmal ohne und einmal mit ``actions=True``.

Gibt NUR Ja/Nein-Vergleiche und Zählungen aus — KEINE Kurs-, Volumen- oder
Datumswerte einzelner Zeilen (Blindfenster, §7·0b). Ticker = Top-10 der jüngsten 5
Backtest-Tage (aus dem Repo, ohne Netz). Kein Schreiben ins Repo, kein Eingriff in den Tageslauf.
Endet immer mit 0.

Teil E5c (Easy-Entscheid 01.12.2026, nur Zählungen/Ja-Nein, keine Kurswerte):
1. Abweichende Ticker (MPT): Zeilenzahl, Zeitraum, Lage zu Dividenden-Stichtagen,
   einheitlicher Faktor oder punktuell.
2. Welche Variante ist richtig: Vergleich ohne/mit actions gegen ``auto_adjust=False``
   (Close = unbereinigt bis auf Splits, Adj Close = dividendenbereinigt) und gegen den
   Abruf des Wahrheits-Abgleichs (``Ticker.history(auto_adjust=True, actions=True)``).
3. Betroffenheit: Top-10-Einträge seit 21.07.2026 mit Dividende im 1-Jahres-Fenster;
   Zusammenhang mit S17 (entry_price ≠ Schluss D) — nur Zählungen.
Zeilen ab BLIND_FROM (24.10.2026) gehen in keinen Kursvergleich ein, nur in Zählungen
„ausgelassen“.
"""
from __future__ import annotations

import json
import math
import os
import sys

OHLCV = ["Open", "High", "Low", "Close", "Volume"]


def tickers_from_repo(root: str = ".", n_days: int = 5) -> list[str]:
    """Top-10 der jüngsten ``n_days`` Backtest-Tage (ohne Bootstrap), aus dem Repo."""
    out: set[str] = set()
    try:
        with open(os.path.join(root, "backtest_history.json"), encoding="utf-8") as fh:
            bt = json.load(fh)
        def _iso(d):
            p = str(d).split(".")
            return f"{p[2]}-{p[1]}-{p[0]}" if len(p) == 3 else ""
        days = sorted({_iso(e.get("date")) for e in bt if not e.get("bootstrap")} - {""})
        keep = set(days[-n_days:])
        out |= {e["ticker"] for e in bt if _iso(e.get("date")) in keep and not e.get("bootstrap")}
    except Exception:  # noqa: BLE001
        pass
    return sorted(t for t in out if t)


def _same(a, b) -> bool:
    """Gleiche Werte inkl. NaN==NaN, ohne Werte auszugeben."""
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        xn = x is None or (isinstance(x, float) and math.isnan(x))
        yn = y is None or (isinstance(y, float) and math.isnan(y))
        if xn and yn:
            continue
        if xn != yn or x != y:
            return False
    return True


def compare(df0, df1, tickers) -> dict:
    res = {"ticker": len(tickers), "spalten_neu": [], "index_gleich": 0, "index_ungleich": [],
           "zeilen_mehr_mit_actions": [], "ohlcv_gleich": 0, "ohlcv_ungleich": {},
           "letzte_zeile_gleich": 0, "letzte_zeile_ungleich": [],
           "mit_split_im_jahr": 0, "mit_dividende_im_jahr": 0, "fehlt": []}
    multi = len(tickers) > 1
    for t in tickers:
        try:
            a = df0[t] if multi else df0
            b = df1[t] if multi else df1
        except Exception:  # noqa: BLE001
            res["fehlt"].append(t)
            continue
        # Rohvergleich (ohne dropna): genau so sieht der Tageslauf das Frame
        if list(a.index) == list(b.index):
            res["roh_index_gleich"] = res.get("roh_index_gleich", 0) + 1
        else:
            res.setdefault("roh_index_ungleich", []).append(t)
        a = a.dropna(how="all")
        b = b.dropna(how="all", subset=[c for c in OHLCV if c in b.columns])
        # Leere Ticker (Abruf-Ausfall) nie als „gleich“ zählen (Guardian #768)
        if a.empty or b.empty:
            key = ("leer_in_beiden" if a.empty and b.empty
                   else "leer_nur_ohne_actions" if a.empty else "leer_nur_mit_actions")
            res.setdefault(key, []).append(t)
            continue
        neu = [c for c in b.columns if c not in a.columns]
        for c in neu:
            if c not in res["spalten_neu"]:
                res["spalten_neu"].append(c)
        if list(a.index) == list(b.index):
            res["index_gleich"] += 1
        else:
            res["index_ungleich"].append(t)
            if len(b.index) > len(a.index):
                res["zeilen_mehr_mit_actions"].append(t)
            elif len(b.index) < len(a.index):
                res.setdefault("zeilen_weniger_mit_actions", []).append(t)
            # Zeilen, die nur ohne actions existieren, gelten als ungleich
            if set(a.index) - set(b.index):
                res.setdefault("ohlcv_ungleich", {}).setdefault(t, []).append("zeilen_fehlen_mit_actions")
        bad = [c for c in OHLCV if c in a.columns and (c not in b.columns
               or not _same(list(a[c].reindex(b.index)), list(b[c])))]
        if bad or t in res["ohlcv_ungleich"]:
            res["ohlcv_ungleich"].setdefault(t, []).extend(bad)
        else:
            res["ohlcv_gleich"] += 1
        same_last = (len(a) and len(b) and a.index[-1] == b.index[-1]
                     and _same(list(a.iloc[-1][[c for c in OHLCV if c in a.columns]]),
                               list(b.iloc[-1][[c for c in OHLCV if c in a.columns]])))
        if same_last:
            res["letzte_zeile_gleich"] += 1
        else:
            res["letzte_zeile_ungleich"].append(t)
        if "Stock Splits" in b.columns and (b["Stock Splits"].fillna(0) != 0).any():
            res["mit_split_im_jahr"] += 1
        if "Dividends" in b.columns and (b["Dividends"].fillna(0) != 0).any():
            res["mit_dividende_im_jahr"] += 1
    return res


BLIND_FROM = "2026-10-24"
START_3 = "2026-07-21"
REL_TOL = 1e-6


def _d(ts) -> str:
    return str(getattr(ts, "date", lambda: ts)())[:10]


def _eq(x, y) -> bool:
    try:
        x, y = float(x), float(y)
    except (TypeError, ValueError):
        return False
    if math.isnan(x) or math.isnan(y) or y == 0:
        return False
    return abs(x / y - 1.0) <= REL_TOL


def _sub(df, t, multi):
    try:
        x = df[t] if multi else df
    except Exception:  # noqa: BLE001
        return None
    x = x.dropna(subset=[c for c in ("Close",) if c in x.columns])
    return None if x.empty else x


def _exdates(df) -> list[str]:
    if df is None or "Dividends" not in df.columns:
        return []
    return [_d(i) for i, v in df["Dividends"].fillna(0).items() if v and v > 0]


def part1(t, a, b, exd) -> dict:
    """Abweichende Zeilen ohne vs. mit actions — nur Zählungen und Datumsangaben."""
    idx = [i for i in a.index if i in b.index]
    diff = [i for i in idx if not _eq(a.at[i, "Close"], b.at[i, "Close"])]
    vor = [i for i in diff if _d(i) < BLIND_FROM]
    out = {"zeilen_gemeinsam": len(idx), "abweichend": len(diff),
           "abweichend_vor_blind": len(vor), "abweichend_ab_blind_nur_gezaehlt": len(diff) - len(vor),
           "erste_abweichung": _d(vor[0]) if vor else None,
           "letzte_abweichung": _d(vor[-1]) if vor else None,
           "dividenden_stichtage": exd}
    if not vor:
        return out
    last_ex = max(exd) if exd else None
    out["abweichend_vor_letztem_stichtag"] = sum(1 for i in vor if last_ex and _d(i) < last_ex)
    out["abweichend_am_oder_nach_letztem_stichtag"] = len(vor) - out["abweichend_vor_letztem_stichtag"]
    # Faktor-Stufen (Verhältnis ohne/mit actions), gerundet — nur Anzahl ausgegeben
    lv = [round(float(a.at[i, "Close"]) / float(b.at[i, "Close"]), 6)
          if float(b.at[i, "Close"]) else float("nan") for i in vor]
    stufen, wechsel = 1, []
    for k in range(1, len(lv)):
        if lv[k] != lv[k - 1]:
            stufen += 1
            wechsel.append(_d(vor[k]))
    out["faktor_stufen"] = stufen
    out["faktor_wechsel_an_stichtag"] = sum(1 for w in wechsel if w in exd)
    out["faktor_wechsel_sonst"] = len(wechsel) - out["faktor_wechsel_an_stichtag"]
    # gleicher Faktor auf Open/High/Low wie auf Close?
    same_ohl = 0
    for i, f in zip(vor, lv):
        try:
            ok = all(c in a.columns and _eq(float(a.at[i, c]) / float(b.at[i, c]), f)
                     for c in ("Open", "High", "Low"))
        except (ZeroDivisionError, TypeError, ValueError):
            ok = False
        same_ohl += 1 if ok else 0
    out["zeilen_ohl_gleicher_faktor"] = same_ohl
    # zusammenhängend? (abweichende Zeilen lückenlos im gemeinsamen Index)
    pos = [idx.index(i) for i in vor]
    out["zusammenhaengend"] = pos == list(range(pos[0], pos[0] + len(pos)))
    nxt = pos[-1] + 1
    out["erste_gleiche_zeile_danach_ist_stichtag"] = (
        _d(idx[nxt]) in exd if nxt < len(idx) and _d(idx[nxt]) < BLIND_FROM else None)
    return out


def part2(t, v0, v1, raw, r1) -> dict:
    """Je Variante: Tage mit Übereinstimmung zu raw Close / Adj Close / Wahrheits-Abruf."""
    out = {"tage": 0, "ab_blind_ausgelassen": 0, "tage_raw_ne_adj": 0}
    for key in ("v0_raw", "v0_adj", "v1_raw", "v1_adj", "tage_wa", "v0_wa", "v1_wa", "raw_wa", "adj_wa"):
        out[key] = 0
    for key in ("v0_raw", "v0_adj", "v0_keins", "v1_raw", "v1_adj", "v1_keins"):
        out["an_div_tagen_" + key] = 0
    for i in raw.index:
        if _d(i) >= BLIND_FROM:
            out["ab_blind_ausgelassen"] += 1
            continue
        if i not in v0.index or i not in v1.index:
            continue
        out["tage"] += 1
        rc, ac = raw.at[i, "Close"], raw.at[i, "Adj Close"] if "Adj Close" in raw.columns else None
        c0, c1 = v0.at[i, "Close"], v1.at[i, "Close"]
        out["v0_raw"] += _eq(c0, rc)
        out["v0_adj"] += _eq(c0, ac)
        out["v1_raw"] += _eq(c1, rc)
        out["v1_adj"] += _eq(c1, ac)
        if r1 is not None and i in r1.index:
            w = r1.at[i, "Close"]
            out["tage_wa"] += 1
            out["v0_wa"] += _eq(c0, w)
            out["v1_wa"] += _eq(c1, w)
            out["raw_wa"] += _eq(rc, w)
            out["adj_wa"] += _eq(ac, w)
        if ac is not None and not _eq(rc, ac):      # Zeilen, an denen Dividende wirkt
            out["tage_raw_ne_adj"] += 1
            for v, c in (("v0", c0), ("v1", c1)):
                k = "raw" if _eq(c, rc) else "adj" if _eq(c, ac) else "keins"
                out[f"an_div_tagen_{v}_{k}"] += 1
    if r1 is None:
        for key in ("tage_wa", "v0_wa", "v1_wa", "raw_wa", "adj_wa"):
            out.pop(key)
    return out


def entries_since(root: str = ".", start: str = START_3) -> list[tuple[str, str]]:
    """Top-10-Einträge (Forward, ohne Bootstrap) ab ``start``: Export ∪ backtest_history."""
    def _iso(d):
        p = str(d).split(".")
        return f"{p[2]}-{p[1]}-{p[0]}" if len(p) == 3 else ""
    out: set[tuple[str, str]] = set()
    try:
        with open(os.path.join(root, "matured_backtest_export.jsonl"), encoding="utf-8") as fh:
            for ln in fh:
                try:
                    r = json.loads(ln)
                except ValueError:
                    continue
                if r.get("provenance") == "forward" and _iso(r.get("date")) >= start and r.get("ticker"):
                    out.add((r["ticker"], _iso(r["date"])))
    except OSError:
        pass
    try:
        with open(os.path.join(root, "backtest_history.json"), encoding="utf-8") as fh:
            for e in json.load(fh):
                if not e.get("bootstrap") and _iso(e.get("date")) >= start and e.get("ticker"):
                    out.add((e["ticker"], _iso(e["date"])))
    except (OSError, ValueError):
        pass
    return sorted(out)


def s17_breakdown(root: str = ".") -> dict:
    """entry_price ≠ close_d (outcome_path) je Kennzeichen — ohne Netz, nur Zählungen."""
    try:
        import config
        tol = float(getattr(config, "TRUTH_CHECK_ENTRY_PRICE_TOL_PCT", 0.02))
    except Exception:  # noqa: BLE001
        tol = 0.02
    op = {}
    try:
        with open(os.path.join(root, "outcome_path.jsonl"), encoding="utf-8") as fh:
            for ln in fh:
                try:
                    r = json.loads(ln)
                    op[(r.get("ticker"), r.get("date"))] = r
                except ValueError:
                    continue
    except OSError:
        return {}
    out: dict = {}
    seen = set()
    try:
        fh = open(os.path.join(root, "matured_backtest_export.jsonl"), encoding="utf-8")
    except OSError:
        return {}
    with fh:
        for ln in fh:
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            k = (r.get("ticker"), r.get("date"))
            if k in seen:
                continue
            seen.add(k)
            o = op.get(k)
            ep = r.get("entry_price")
            cd = o.get("close_d") if o else None
            if not (isinstance(ep, (int, float)) and isinstance(cd, (int, float)) and cd > 0):
                continue
            if abs(ep - cd) / cd * 100 <= tol + 1e-9:
                continue
            kz = ("split+div" if o.get("split_im_fenster") and o.get("dividende_im_fenster")
                  else "split" if o.get("split_im_fenster")
                  else "dividende" if o.get("dividende_im_fenster") else "keine")
            rich = "close_d_kleiner" if cd < ep else "close_d_groesser"
            key = f"{kz}/{rich}"
            out[key] = out.get(key, 0) + 1
    return out


def _ticker_e5c(yf, t, a, b, r, raw0, multi, res1, res2, div_t) -> None:
    exd = _exdates(r)
    if exd:
        div_t.append(t)
    p1 = part1(t, a, b, exd)
    if p1["abweichend"]:
        res1[t] = p1
    r1 = None
    if exd or p1["abweichend"]:
        try:
            r1 = yf.Ticker(t).history(period="1y", interval="1d", auto_adjust=True, actions=True)
            r1 = None if r1 is None or r1.empty else r1
        except Exception:  # noqa: BLE001
            r1 = None
        if r1 is not None:
            r1.index = r1.index.tz_localize(None) if getattr(r1.index, "tz", None) else r1.index
            r1.index = [i.normalize() for i in r1.index]
    res2[t] = part2(t, a, b, r, r1)
    # Punkt 4: ändert actions=True den unbereinigten Abruf (treffer_score)?
    r0 = _sub(raw0, t, multi)
    if r0 is not None:
        n = g = 0
        for i in r0.index:
            if _d(i) < BLIND_FROM and i in r.index:
                n += 1
                g += _eq(r0.at[i, "Close"], r.at[i, "Close"])
        res2[t]["raw_ohne_vs_mit_actions_tage"] = n
        res2[t]["raw_ohne_vs_mit_actions_gleich"] = g


def main_e5c(yf) -> None:
    print("[probe_actions_true] === Teil E5c ===", flush=True)
    tickers = tickers_from_repo(".")
    kw = dict(period="1y", group_by="ticker", threads=True, progress=False)
    try:
        v0 = yf.download(tickers, auto_adjust=True, **kw)
        v1 = yf.download(tickers, auto_adjust=True, actions=True, **kw)
        raw = yf.download(tickers, auto_adjust=False, actions=True, **kw)
        raw0 = yf.download(tickers, auto_adjust=False, **kw)   # wie treffer_score (Punkt 4)
    except Exception as exc:  # noqa: BLE001
        print(f"[probe_actions_true] E5c Abruf fehlgeschlagen: {type(exc).__name__} — kein Retry", flush=True)
        return
    multi = len(tickers) > 1
    res1, res2, div_t, fehlt = {}, {}, [], []
    for t in tickers:
        a, b, r = _sub(v0, t, multi), _sub(v1, t, multi), _sub(raw, t, multi)
        if a is None or b is None or r is None:
            fehlt.append(t)
            continue
        try:
            _ticker_e5c(yf, t, a, b, r, raw0, multi, res1, res2, div_t)
        except Exception as exc:  # noqa: BLE001 — je Ticker, Rest läuft weiter (Guardian #770)
            res2.setdefault("_fehler", {})[t] = type(exc).__name__
    res2_fehler = res2.pop("_fehler", {})
    agg = {}
    for t, d in res2.items():
        for k, v in d.items():
            agg[k] = agg.get(k, 0) + v
    print(json.dumps({"teil1_abweichende_ticker": res1,
                      "teil2_summe_alle": agg,
                      "teil2_dividenden_ticker": {t: res2[t] for t in div_t if t in res2},
                      "dividenden_ticker": div_t, "fehlt": fehlt,
                      "fehler_je_ticker": res2_fehler},
                     ensure_ascii=False, indent=1, sort_keys=True), flush=True)
    # Teil 3
    ent = entries_since(".")
    tk = sorted({t for t, _ in ent})
    out3 = {"eintraege_seit_21_07": len(ent), "ticker": len(tk)}
    try:
        act = yf.download(tk, auto_adjust=False, actions=True, **kw)
    except Exception as exc:  # noqa: BLE001
        print(f"[probe_actions_true] Teil 3 Abruf fehlgeschlagen: {type(exc).__name__} — kein Retry", flush=True)
        act = None
    if act is not None and not getattr(act, "empty", True):
        mul = len(tk) > 1
        exmap, leer = {}, 0
        for t in tk:
            x = _sub(act, t, mul)
            if x is None:
                leer += 1
                continue
            exmap[t] = _exdates(x)
        from datetime import date, timedelta
        def _plus(d, n):
            return (date.fromisoformat(d) + timedelta(days=n)).isoformat()
        out3.update({
            "ticker_ohne_daten": leer,
            "ticker_mit_dividende_im_jahr": sum(1 for v in exmap.values() if v),
            "eintraege_ticker_mit_dividende_im_jahr": sum(1 for t, _ in ent if exmap.get(t)),
            "eintraege_stichtag_nach_D_bis_D+16_kalendertage": sum(
                1 for t, d in ent if any(d < x <= _plus(d, 16) for x in exmap.get(t, []))),
            "davon_ab_blind_nur_gezaehlt": sum(
                1 for t, d in ent if d >= BLIND_FROM
                and any(d < x <= _plus(d, 16) for x in exmap.get(t, []))),
        })
    out3["s17_entry_price_ungleich_close_d"] = s17_breakdown(".")
    print("[probe_actions_true] Teil 3:", flush=True)
    print(json.dumps(out3, ensure_ascii=False, indent=1, sort_keys=True), flush=True)


def main() -> int:
    # Vorbehalt (Guardian #768): die zwei Abrufe laufen nacheinander. Läuft die
    # Probe in der US-Sitzung oder bevor der Schluss endgültig ist (bis 07:00 ET
    # des Folgetags), kann sich die letzte Zeile dazwischen ändern → ein
    # „ungleich“ dort ist dann kein actions-Effekt. Laufzeit wird geloggt.
    from datetime import datetime, timezone
    print(f"[probe_actions_true] Laufzeit UTC {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')}"
          " — bitte außerhalb 09:30 ET bis 07:00 ET (Folgetag) starten", flush=True)
    tickers = tickers_from_repo(".")
    print(f"[probe_actions_true] Ticker aus dem Repo: {len(tickers)}", flush=True)
    if not tickers:
        print("[probe_actions_true] keine Ticker — Ende", flush=True)
        return 0
    try:
        import yfinance as yf
        print(f"[probe_actions_true] yfinance {getattr(yf, '__version__', '?')}", flush=True)
        kw = dict(period="1y", group_by="ticker", auto_adjust=True, threads=True, progress=False)
        df0 = yf.download(tickers, **kw)
        df1 = yf.download(tickers, actions=True, **kw)
    except Exception as exc:  # noqa: BLE001
        print(f"[probe_actions_true] Abruf fehlgeschlagen: {type(exc).__name__} — kein Retry", flush=True)
        return 0
    if df0 is None or df1 is None or getattr(df0, "empty", True) or getattr(df1, "empty", True):
        print("[probe_actions_true] leere Antwort (Rate-Limit?) — kein Retry", flush=True)
        return 0
    res = compare(df0, df1, tickers)
    print("[probe_actions_true] Ergebnis (nur Vergleiche/Zählungen, keine Werte):", flush=True)
    print(json.dumps(res, ensure_ascii=False, indent=1, sort_keys=True), flush=True)
    try:
        main_e5c(yf)
    except Exception as exc:  # noqa: BLE001
        print(f"[probe_actions_true] E5c Fehler: {type(exc).__name__}", flush=True)
    return 0


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        print(f"[probe_actions_true] Fehler: {type(exc).__name__}", flush=True)
    sys.exit(0)
