"""Probe E5 (Easy-Entscheid 30.11.2026): ändert ``actions=True`` den Batch-Abruf?

Vergleicht DENSELBEN Abruf wie ``generate_report.get_yfinance_batch``
(``yf.download(tickers, period="1y", group_by="ticker", auto_adjust=True,
threads=True)``) einmal ohne und einmal mit ``actions=True``.

Gibt NUR Ja/Nein-Vergleiche und Zählungen aus — KEINE Kurs-, Volumen- oder
Datumswerte einzelner Zeilen (Blindfenster, §7·0b). Ticker = Top-10 der jüngsten 5
Backtest-Tage (aus dem Repo, ohne Netz). Kein Schreiben ins Repo, kein Eingriff in den Tageslauf.
Endet immer mit 0.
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
    return 0


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        print(f"[probe_actions_true] Fehler: {type(exc).__name__}", flush=True)
    sys.exit(0)
