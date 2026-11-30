"""FINRA-Split-Liste je Stichtag — stille Sammlung (Easy-Entscheid E4, 30.11.2026).

Schreibt ``finra_split_liste.jsonl`` (append-only, eine Zeile je FINRA-Stichtag):
alle Symbole, die FINRA in ``consolidatedShortInterest`` mit ``stockSplitFlag``
kennzeichnet („Split im Meldezeitraum“, ohne Richtung), dazu der aktuelle und der
vorige Bestand. Daraus lässt sich die Richtung grob ablesen (Faktor vorher/jetzt
≥ 3 → Zusammenlegung wahrscheinlich, ≤ 1/3 → Teilung wahrscheinlich, sonst
unklar) — nur ein Hinweis, kein Beleg.

Ablauf (ein Lauf, fail-soft, raise nie, Exit-Code immer 0):
  1. Stichtage über einen liquiden Anker (AAPL, ein Abruf) im Fenster ab
     ``START`` ermitteln (Muster ``scripts/erkundungsfeld.finra_settlement_dates``).
  2. Je Stichtag, der veröffentlicht ist (``finra_publication_date`` < heute)
     und noch nicht in der Datei steht: EIN gefilterter Abruf
     (settlementDate EQUAL + stockSplitFlag EQUAL "S").
  3. Plausibilität: Jede Zeile muss den Stichtag und das Kennzeichen tragen,
     sonst hat FINRA den Filter ignoriert → nichts schreiben (Grund im Log).
     Antwort genau ``LIMIT`` Zeilen → abgeschnitten → nichts schreiben.
  4. Rate-Limit (HTTP 429) → sofort Ende, KEIN Retry; der nächste Lauf holt nach.

Keine Kurse, kein Score-, Filter-, Push- oder Anzeige-Effekt. Kein Konsument
außer Menschen (Auswertung nur nach §7·0b). Der erste Lauf holt die Stichtage
ab 15.10.2026 nach (30.10. und 13.11. ausdrücklich gefordert).
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import date, datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from config import FINRA_CSI_URL  # noqa: E402

OUT_FILE = "finra_split_liste.jsonl"
SCHEMA_V = 1
START = date(2026, 10, 15)       # erster Stichtag der Sammlung (Nachholen ab hier)
LIMIT = 5000                     # Zeilen je Abruf; ~30–50 erwartet (Archiv 08–10/2026)
TIMEOUT_S = 20
BUDGET_S = 90.0
ANCHOR = "AAPL"
FAKTOR_GRENZE = 3.0

_F_SYMBOL = ("symbolCode", "issueSymbolIdentifier", "symbol")
_F_DATE = ("settlementDate",)
_F_QTY = ("currentShortPositionQuantity", "currentShortShareNumber")
_F_PREV = ("previousShortPositionQuantity", "previousShortShareNumber")
_F_SPLIT = ("stockSplitFlag",)
_F_CLASS = ("marketClassCode",)


def _pick(rec: dict, keys):
    for k in keys:
        if k in rec:
            return rec[k]
    return None


def _int0(x):
    if isinstance(x, bool) or x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if v != v or v in (float("inf"), float("-inf")) or v < 0:
        return None
    return int(v)


def richtung(vorher, jetzt) -> tuple[float | None, str]:
    """(Faktor vorher/jetzt, Hinweis). Pure."""
    if not vorher or not jetzt:
        return None, "unklar"
    f = vorher / jetzt
    if f >= FAKTOR_GRENZE:
        return round(f, 3), "zusammenlegung_wahrscheinlich"
    if f <= 1.0 / FAKTOR_GRENZE:
        return round(f, 3), "teilung_wahrscheinlich"
    return round(f, 3), "unklar"


class _Stop(Exception):
    """Rate-Limit oder Budget — Lauf beenden, kein Retry."""


def _post(payload: dict, post_fn, clock, deadline: float):
    if clock() > deadline:
        raise _Stop("budget")
    try:
        r = post_fn(FINRA_CSI_URL, json=payload, timeout=TIMEOUT_S,
                    headers={"Content-Type": "application/json",
                             "Accept": "application/json"})
    except Exception as exc:  # noqa: BLE001
        return f"fehler:{type(exc).__name__}", None
    code = getattr(r, "status_code", None)
    if code == 429:
        raise _Stop("rate_limit")
    if code == 204:
        return "ok", []
    if code != 200:
        return f"http_{code}", None
    try:
        raw = r.json() if (getattr(r, "text", "") or "").strip() else []
    except Exception:  # noqa: BLE001
        return "unlesbar", None
    return ("ok", raw) if isinstance(raw, list) else ("unlesbar", None)


def settlement_dates(post_fn, clock, deadline, start: date, end: date) -> tuple[str, list[date]]:
    st, raw = _post({"limit": 200, "compareFilters": [
        {"compareType": "EQUAL", "fieldName": "symbolCode", "fieldValue": ANCHOR}],
        "dateRangeFilters": [{"fieldName": "settlementDate", "startDate": start.isoformat(),
                              "endDate": end.isoformat()}]}, post_fn, clock, deadline)
    if st != "ok":
        return st, []
    out = set()
    for r in raw:
        if isinstance(r, dict):
            try:
                out.add(date.fromisoformat(str(_pick(r, _F_DATE))[:10]))
            except ValueError:
                continue
    return "ok", sorted(out)


def fetch_split_rows(d: date, post_fn, clock, deadline) -> tuple[str, list[dict] | None]:
    """Ein gefilterter Abruf je Stichtag. Plausibilität wie ``aktienbasis_check.
    symbol_check``: ignoriert FINRA den Filter, wird nichts geschrieben."""
    st, raw = _post({"limit": LIMIT, "compareFilters": [
        {"compareType": "EQUAL", "fieldName": "settlementDate", "fieldValue": d.isoformat()},
        {"compareType": "EQUAL", "fieldName": "stockSplitFlag", "fieldValue": "S"}]},
        post_fn, clock, deadline)
    if st != "ok":
        return st, None
    if len(raw) >= LIMIT:
        return "abgeschnitten", None
    # 0 Zeilen ist unplausibel (Archiv 49 Stichtage: je 13–66 mit „S“) → eher
    # Filter-/Schnittstellen-Eigenheit; nicht als „keine Splits“ festschreiben,
    # der nächste Lauf fragt erneut (Guardian #767).
    if not raw:
        return "leer_unplausibel", None
    rows = []
    for r in raw:
        if not isinstance(r, dict):
            return "unlesbar", None
        if str(_pick(r, _F_DATE) or "")[:10] != d.isoformat():
            return "filter_ignoriert_datum", None
        if str(_pick(r, _F_SPLIT) or "").strip() != "S":
            return "filter_ignoriert_split", None
        sym = str(_pick(r, _F_SYMBOL) or "").strip().upper()
        if not sym:
            return "symbol_fehlt", None
        jetzt, vorher = _int0(_pick(r, _F_QTY)), _int0(_pick(r, _F_PREV))
        faktor, hinweis = richtung(vorher, jetzt)
        rows.append({"symbol": sym, "bestand": jetzt, "bestand_vorher": vorher,
                     "faktor_vorher_jetzt": faktor, "richtung_hinweis": hinweis,
                     "markt": _pick(r, _F_CLASS)})
    rows.sort(key=lambda x: x["symbol"])
    return "ok", rows


def read_done(path: str) -> set[str]:
    done = set()
    try:
        with open(path, encoding="utf-8") as fh:
            for ln in fh:
                try:
                    o = json.loads(ln)
                except ValueError:
                    continue
                if isinstance(o, dict) and o.get("stichtag"):
                    done.add(str(o["stichtag"]))
    except FileNotFoundError:
        pass
    return done


def append_line(path: str, obj: dict) -> None:
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n")


def run(*, path: str = OUT_FILE, today: date | None = None, post_fn=None,
        clock=time.monotonic, now_utc: datetime | None = None,
        pub_fn=None) -> dict:
    """Ein Sammel-Lauf. Raise nie. Returnt Zählungen für die Logzeile."""
    res = {"geschrieben": [], "uebersprungen": {}, "stopp": None, "fehler": None}
    try:
        if post_fn is None:
            import requests
            post_fn = requests.post
        if pub_fn is None:
            from scripts.business_days import finra_publication_date as pub_fn
        today = today or datetime.now(timezone.utc).date()
        now_utc = now_utc or datetime.now(timezone.utc)
        deadline = clock() + BUDGET_S
        done = read_done(path)
        st, dates = settlement_dates(post_fn, clock, deadline, START, today)
        if st != "ok":
            res["fehler"] = f"stichtage:{st}"
            return res
        for d in dates:
            if d.isoformat() in done:
                continue
            if pub_fn(d) >= today:          # Veröffentlichung + 1 Tag Abstand
                res["uebersprungen"][d.isoformat()] = "noch_nicht_veroeffentlicht"
                continue
            st, rows = fetch_split_rows(d, post_fn, clock, deadline)
            if st != "ok":
                res["uebersprungen"][d.isoformat()] = st
                continue
            append_line(path, {"schema_v": SCHEMA_V, "stichtag": d.isoformat(),
                               "abgerufen_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                               "quelle": "finra_consolidatedShortInterest",
                               "n": len(rows), "symbole": rows})
            res["geschrieben"].append((d.isoformat(), len(rows)))
    except _Stop as s:
        res["stopp"] = str(s)
    except Exception as exc:  # noqa: BLE001 — darf den Tageslauf nie abbrechen
        res["fehler"] = f"{type(exc).__name__}: {str(exc)[:120]}"
    return res


def log_line(res: dict) -> str:
    parts = [f"{d}: {n} Symbole" for d, n in res.get("geschrieben", [])]
    txt = "[finra_split_liste] " + ("geschrieben " + ", ".join(parts) if parts else "nichts neu")
    if res.get("uebersprungen"):
        txt += " · übersprungen " + ", ".join(f"{d} ({g})" for d, g in sorted(res["uebersprungen"].items()))
    if res.get("stopp"):
        txt += f" · Abbruch: {res['stopp']} (kein Retry)"
    if res.get("fehler"):
        txt += f" · Fehler: {res['fehler']}"
    return txt


if __name__ == "__main__":
    try:
        print(log_line(run()), flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[finra_split_liste] Fehler: {type(exc).__name__}", flush=True)
    sys.exit(0)
