"""Sucher-Schatten 1 — zweiter Kandidaten-Sucher als SCHATTEN (Easy-Entscheid 05.12.2026).

Hintergrund: Der Finviz-Screener liefert seit 26.05.2026 nichts (open_item
``finviz-screener-ausfall``); der Kandidatenkreis besteht nur aus Yahoos
„most shorted“-Listen. Was ein zweiter Sucher an einem Tag gefunden hätte, ist
später nicht beschaffbar — deshalb wird es je Postclose-Tag still mitgeschrieben.

Quelle: FINRA ``consolidatedShortInterest`` (dieselbe Schnittstelle wie
``aktienbasis_check`` / ``scripts/finra_split_liste``), NUR gefilterte Abrufe je
veröffentlichtem Stichtag — keine Abrufe je Ticker:
  1. Anker-Abruf (AAPL) → vorhandene Stichtage; gewählt wird der jüngste mit
     ``finra_publication_date(stichtag) <= D`` (Merkmale nur von D oder früher).
  2. Zweig A (Short-Stau): daysToCover >= 20 UND Ø-Tagesvolumen >= 100 000.
  3. Zweig B (Aufbau): Short-Bestand +25 % zum Vor-Stichtag UND daysToCover >= 5
     UND Ø-Tagesvolumen >= 100 000 UND kein FINRA-Split-Kennzeichen (bei Split
     ist die Veränderung zum Vor-Stichtag verzerrt).
  Beide Zweige: Börsenklasse NNM/SC/NYSE/AMEX (ohne OTC, ohne ARCA/BZX =
  überwiegend ETFs), Symbol nur 1–5 Großbuchstaben (ohne Vorzüge, Optionsscheine).
  Die Schwellen sind aus Merkmalen und Listengröße gewählt (30–100 je Stichtag),
  nie an Ergebnissen. Regel-Version ``REGEL_VERSION``.

Datei: ``sucher_schatten/JJJJ-MM.jsonl`` (Monat des Berichtstags), append-only,
atomar (tmp + replace). Je Postclose-Tag eine Zeile je Kandidat. Der Stichtag
ändert sich nur zweimal im Monat; die tägliche Zeile hält fest, was der Sucher an
diesem Tag geliefert hätte, und ob der Ticker an diesem Tag im Yahoo-Kreis (Pool)
oder in der Top-10 stand — beides ändert sich täglich.

Schutz wie die übrigen Abend-Schreiber seit #773: Wochenende/Feiertag → nichts;
Vintage-Guard mit derselben Lauf-Uhrzeit; ``kein_bar_des_tages`` wie
Pool-Schatten; steht der Berichtstag schon mit einer GÜLTIGEN Zeile in der Datei,
wird nichts abgerufen und nichts geschrieben (ein Stichtag je Tag); zusätzlich
Doppelschutz je (date, ticker) nur gegen GÜLTIGE Bestandszeilen
(Handelstag + Guard zur Zeit ``berechnet_utc``); Privatsphäre-Riegel auf die
Feldnamen; raise-frei. Antwort leer, abgeschnitten, Filter ignoriert, Fehler oder
Rate-Limit → NICHTS schreiben, kein Retry; der nächste Lauf versucht es neu.

NUTZUNGSREGEL (§7·0b, open_items ``fenster-rollregel``): Für Sucher-Schatten-
Zeilen bis Stichtag 1 KEINE Folgekurse, Renditen oder Treffer — für keinen
Ticker, auch nicht zur Wahl der Sucher-Regel. Kurslose Zählungen erlaubt.
Kein Score-, Filter-, Auswahl-, Boost-, Anzeige- oder Push-Effekt; einziger
Konsument ist der Health-Check-Digest (``digest_line`` / ``warn_line``).
"""
from __future__ import annotations

import json
import math
import os
import re
import time
from datetime import date, datetime, timedelta, timezone

SCHEMA_V = 1
REGEL_VERSION = "v1-2026-12-06"
SUCHER_DIR = "sucher_schatten"
QUELLE = "finra_consolidatedShortInterest"
ANCHOR = "AAPL"
LIMIT = 5000            # Zeilen je Abruf; erwartet je Zweig < 100
TIMEOUT_S = 15
BUDGET_S = 45.0         # Obergrenze aller Abrufe je Lauf (Stopp-Punkt S2: ~60 s)
ANKER_FENSTER_TAGE = 60

LISTED_CLASSES = frozenset({"NNM", "SC", "NYSE", "AMEX"})
SYMBOL_RE = re.compile(r"^[A-Z]{1,5}$")
A_DTC_MIN = 20.0
B_CHANGE_PCT_MIN = 25.0
B_DTC_MIN = 5.0
ADV_MIN = 100000

# Feld-Kandidaten (FINRA-Namen; Muster aus finra_split_liste)
_F_SYMBOL = ("symbolCode",)
_F_DATE = ("settlementDate",)
_F_CLASS = ("marketClassCode",)
_F_DTC = ("daysToCoverQuantity",)
_F_ADV = ("averageDailyVolumeQuantity",)
_F_QTY = ("currentShortPositionQuantity",)
_F_PREV = ("previousShortPositionQuantity",)
_F_CHG_PCT = ("changePercent",)
_F_CHG_QTY = ("changePreviousNumber",)
_F_SPLIT = ("stockSplitFlag",)
_F_REV = ("revisionFlag",)

# Privatsphäre-Riegel (Datei ist öffentlich): Feldnamen mit Positions-/Nutzerbezug
# werden nie geschrieben (gleiche Liste wie der Pool-Schatten).
DENY_PREFIXES = ("position", "entry_", "pnl", "token", "gist", "secret")
DENY_EXACT = frozenset({"shares", "thesis", "lesson"})


class _Stop(Exception):
    """Rate-Limit oder Budget — Lauf beenden, kein Retry."""


# ── reine Helfer ─────────────────────────────────────────────────────────────
def _pick(rec: dict, keys):
    for k in keys:
        if k in rec:
            return rec[k]
    return None


def _num(x):
    if isinstance(x, bool) or x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _de_to_iso(report_date: str) -> str | None:
    try:
        return datetime.strptime(report_date, "%d.%m.%Y").date().isoformat()
    except (TypeError, ValueError):
        return None


def privacy_clean(row: dict) -> dict:
    """Entfernt Felder mit Positions-/Nutzerbezug (rekursiv)."""
    out = {}
    for k, v in row.items():
        kl = str(k).lower()
        if kl in DENY_EXACT or kl.startswith(DENY_PREFIXES):
            continue
        out[k] = privacy_clean(v) if isinstance(v, dict) else v
    return out


def zweige(rec: dict) -> list[str]:
    """Welche Regel-Zweige der FINRA-Datensatz erfüllt (pure)."""
    if _pick(rec, _F_CLASS) not in LISTED_CLASSES:
        return []
    if not SYMBOL_RE.match(str(_pick(rec, _F_SYMBOL) or "")):
        return []
    dtc, adv = _num(_pick(rec, _F_DTC)), _num(_pick(rec, _F_ADV))
    chg = _num(_pick(rec, _F_CHG_PCT))
    if dtc is None or adv is None or adv < ADV_MIN:
        return []
    out = []
    if dtc >= A_DTC_MIN:
        out.append("A")
    if (chg is not None and chg >= B_CHANGE_PCT_MIN and dtc >= B_DTC_MIN
            and not _pick(rec, _F_SPLIT)):
        out.append("B")
    return out


def _payload(stichtag: str, extra: list[dict]) -> dict:
    return {"limit": LIMIT, "compareFilters": [
        {"compareType": "EQUAL", "fieldName": "settlementDate", "fieldValue": stichtag}] + extra}


PAYLOAD_A = [{"compareType": "GTE", "fieldName": "daysToCoverQuantity", "fieldValue": A_DTC_MIN},
             {"compareType": "GTE", "fieldName": "averageDailyVolumeQuantity", "fieldValue": ADV_MIN}]
PAYLOAD_B = [{"compareType": "GTE", "fieldName": "changePercent", "fieldValue": B_CHANGE_PCT_MIN},
             {"compareType": "GTE", "fieldName": "daysToCoverQuantity", "fieldValue": B_DTC_MIN},
             {"compareType": "GTE", "fieldName": "averageDailyVolumeQuantity", "fieldValue": ADV_MIN}]


def check_answer(rows, stichtag: str, zweig: str) -> str | None:
    """Plausibilität einer gefilterten Antwort. None = in Ordnung, sonst Grund.
    Jede Zeile muss den Stichtag tragen und die Server-Filter des Zweigs
    erfüllen (sonst hat FINRA den Filter ignoriert); genau LIMIT Zeilen =
    abgeschnitten."""
    if not isinstance(rows, list):
        return "unlesbar"
    if len(rows) >= LIMIT:
        return "abgeschnitten"
    for r in rows:
        if not isinstance(r, dict):
            return "unlesbar"
        if _pick(r, _F_DATE) != stichtag:
            return "filter_ignoriert"
        dtc, adv = _num(_pick(r, _F_DTC)), _num(_pick(r, _F_ADV))
        if dtc is None or adv is None or adv < ADV_MIN:
            return "filter_ignoriert"
        if zweig == "A" and dtc < A_DTC_MIN:
            return "filter_ignoriert"
        if zweig == "B":
            chg = _num(_pick(r, _F_CHG_PCT))
            if dtc < B_DTC_MIN or chg is None or chg < B_CHANGE_PCT_MIN:
                return "filter_ignoriert"
    return None


def _post(payload: dict, post_fn, clock, deadline: float, url: str):
    if clock() > deadline:
        raise _Stop("budget")
    try:
        r = post_fn(url, json=payload, timeout=TIMEOUT_S,
                    headers={"Content-Type": "application/json", "Accept": "application/json"})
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


def pick_stichtag(dates: list[date], d: date, pub_fn) -> date | None:
    """Jüngster Stichtag mit Veröffentlichung <= D (pure)."""
    ok = [s for s in dates if s <= d and pub_fn(s) <= d]
    return max(ok) if ok else None


def split_info(root, stichtag: str) -> tuple[dict, bool]:
    """{symbol: (faktor, hinweis)} aus finra_split_liste.jsonl für den Stichtag
    (nur lesend). Zweiter Wert: Stichtag in der Liste vorhanden."""
    path = os.path.join(str(root), "finra_split_liste.jsonl")
    out: dict = {}
    found = False
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(o, dict) or o.get("stichtag") != stichtag:
                    continue
                found = True
                for s in o.get("symbole") or []:
                    if isinstance(s, dict) and s.get("symbol"):
                        out[s["symbol"]] = (s.get("faktor_vorher_jetzt"), s.get("richtung_hinweis"))
    except FileNotFoundError:
        pass
    return out, found


def build_rows(records: dict, *, date_iso: str, stichtag: str, pub: str, pool: set,
               top10: set, watchlist: set = frozenset(), run_ts: str, berechnet_utc: str, code_sha, splits: dict,
               split_liste_da: bool) -> list[dict]:
    """Zeilen für den Berichtstag, sortiert nach Ticker (deterministisch).
    ``records``: {symbol: (FINRA-Datensatz, [zweige])}."""
    rows = []
    for sym in sorted(records):
        rec, zw = records[sym]
        flag = _pick(rec, _F_SPLIT)
        if flag:
            fak, hin = splits.get(sym, (None, None))
            richtung = hin or ("nicht_in_split_liste" if split_liste_da else "split_liste_fehlt")
        else:
            fak, richtung = None, None
        row = {
            "schema_v": SCHEMA_V,
            "date": date_iso,
            "ticker": sym,
            "run_ts": run_ts,
            "berechnet_utc": berechnet_utc,
            "quelle": QUELLE,
            "stichtag": stichtag,
            "veroeffentlicht": pub,
            "regel_version": REGEL_VERSION,
            "regel_zweig": zw,
            "merkmale": {
                "days_to_cover": _num(_pick(rec, _F_DTC)),
                "avg_daily_volume": _num(_pick(rec, _F_ADV)),
                "short_bestand": _num(_pick(rec, _F_QTY)),
                "short_bestand_vorher": _num(_pick(rec, _F_PREV)),
                "veraenderung_pct": _num(_pick(rec, _F_CHG_PCT)),
                "veraenderung_stueck": _num(_pick(rec, _F_CHG_QTY)),
                "boersenklasse": _pick(rec, _F_CLASS),
                "split_kennzeichen": flag or None,
                "split_richtung": richtung,
                "split_faktor": fak,
                "revision": _pick(rec, _F_REV),
            },
            "im_yahoo_pool": sym in pool,
            "im_top10": sym in top10,
            "im_watchlist": sym in watchlist,
            "code_sha": code_sha,
        }
        rows.append(privacy_clean(row))
    return rows


def month_path(root, date_iso: str) -> str:
    return os.path.join(str(root), SUCHER_DIR, f"{date_iso[:7]}.jsonl")


def _read_jsonl(path) -> list[dict]:
    out: list[dict] = []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                if isinstance(o, dict):
                    out.append(o)
    except FileNotFoundError:
        pass
    return out


def row_valid(o: dict, gate_fn, is_trading_fn) -> bool:
    """Zählt eine BESTEHENDE Zeile für den Doppelschutz mit? Nur, wenn ihr Tag
    ein Handelstag ist UND derselbe Vintage-Guard zur Zeit ``berechnet_utc``
    angehängt hätte (Muster treffer_score._row_valid). Unlesbare Zeitstempel
    zählen als gültig (lieber keine Doppelzeile)."""
    try:
        d = date.fromisoformat(str(o.get("date")))
    except ValueError:
        return True
    if not is_trading_fn(d.isoformat()):
        return False
    try:
        from zoneinfo import ZoneInfo
        ts = datetime.fromisoformat(str(o.get("berechnet_utc")).replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        act, _ = gate_fn(d.strftime("%d.%m.%Y"), d.isoformat(),
                         ts.astimezone(ZoneInfo("America/New_York")))
    except Exception:  # noqa: BLE001
        return True
    return act == "append"


def write_rows(rows: list[dict], root, *, gate_fn, is_trading_fn) -> tuple[str, int, int]:
    """Hängt Zeilen an (atomar). (date, ticker), die schon GÜLTIG in der Datei
    stehen, werden übersprungen. Rückgabe (status, geschrieben, übersprungen)."""
    if not rows:
        return "leer", 0, 0
    path = month_path(root, rows[0]["date"])
    have = {(o.get("date"), o.get("ticker")) for o in _read_jsonl(path)
            if row_valid(o, gate_fn, is_trading_fn)}
    new_rows = [r for r in rows if (r["date"], r["ticker"]) not in have]
    skipped = len(rows) - len(new_rows)
    if not new_rows:
        return "schon_vorhanden", 0, skipped
    os.makedirs(os.path.dirname(path), exist_ok=True)
    old = b""
    if os.path.exists(path):
        with open(path, "rb") as fh:
            old = fh.read()
        if old and not old.endswith(b"\n"):
            old += b"\n"
    new = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n"
                  for r in new_rows).encode("utf-8")
    tmp = path + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(old + new)
    os.replace(tmp, path)
    return "geschrieben", len(new_rows), skipped


def _default_gate():
    from backtest_history import _vintage_gate_decision  # lazy
    return _vintage_gate_decision


def _is_trading_day(date_iso: str) -> bool:
    import trading_date
    from config import US_MARKET_HOLIDAYS
    return trading_date.is_us_trading_day(date.fromisoformat(date_iso), US_MARKET_HOLIDAYS)


def _default_pub_fn():
    import sys
    sd = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts")
    if sd not in sys.path:
        sys.path.insert(0, sd)
    from business_days import finra_publication_date
    return finra_publication_date


def run(pool_tickers, top10_tickers, *, watchlist_tickers=None, report_date: str, root: str = ".", now_et=None,
        code_sha=None, bar_dates=None, post_fn=None, clock=None, gate_fn=None,
        is_trading_fn=None, pub_fn=None, url=None) -> dict:
    """Postclose-Hook. Raise nie: Fehler → ``status = fehler`` + Grund.
    Merkmale nur vom Tag D oder früher (Stichtag mit Veröffentlichung <= D).
    ``pool_tickers`` = Yahoo-Kreis OHNE Watchlist-Bypass (``manual_personal``);
    ``watchlist_tickers`` = Bypass-Ticker (Feld ``im_watchlist``)."""
    calls = 0
    t0 = None
    try:
        from zoneinfo import ZoneInfo
        clock = clock or time.monotonic
        t0 = clock()
        if now_et is None:
            now_et = datetime.now(ZoneInfo("America/New_York"))
        berechnet_utc = now_et.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        run_ts = berechnet_utc
        gate_fn = gate_fn or _default_gate()
        is_trading_fn = is_trading_fn or _is_trading_day
        pub_fn = pub_fn or _default_pub_fn()
        if url is None:
            from config import FINRA_CSI_URL as url
        if post_fn is None:
            import requests
            post_fn = requests.post
        date_iso = _de_to_iso(report_date)
        if date_iso is None:
            return {"status": "uebersprungen", "grund": "kein_berichtstag"}
        d = date.fromisoformat(date_iso)
        if d.weekday() >= 5:
            return {"status": "uebersprungen", "grund": "wochenende", "date": date_iso}
        if not is_trading_fn(date_iso):
            return {"status": "uebersprungen", "grund": "feiertag", "date": date_iso}
        act, grund = gate_fn(report_date, date_iso, now_et)
        if act == "skip":
            return {"status": "uebersprungen", "grund": grund, "date": date_iso}
        bars = {str(b) for b in (bar_dates or []) if b}
        if bars and date_iso not in bars:
            return {"status": "uebersprungen", "grund": "kein_bar_des_tages", "date": date_iso}
        # Ein Stichtag je Berichtstag: schon eine gültige Zeile für D → nichts (kein Abruf).
        if any(o.get("date") == date_iso and row_valid(o, gate_fn, is_trading_fn)
               for o in _read_jsonl(month_path(root, date_iso))):
            return {"status": "schon_vorhanden", "date": date_iso, "abrufe": 0}
        deadline = t0 + BUDGET_S
        # 1) Stichtage
        st, raw = _post({"limit": 200, "compareFilters": [
            {"compareType": "EQUAL", "fieldName": "symbolCode", "fieldValue": ANCHOR}],
            "dateRangeFilters": [{"fieldName": "settlementDate",
                                  "startDate": (d - timedelta(days=ANKER_FENSTER_TAGE)).isoformat(),
                                  "endDate": d.isoformat()}]}, post_fn, clock, deadline, url)
        calls += 1
        if st != "ok":
            return {"status": "nicht_geschrieben", "grund": f"anker_{st}", "date": date_iso,
                    "abrufe": calls}
        dates = set()
        for r in raw or []:
            try:
                dates.add(date.fromisoformat(str(_pick(r, _F_DATE))))
            except (ValueError, TypeError, AttributeError):
                continue
        sd = pick_stichtag(sorted(dates), d, pub_fn)
        if sd is None:
            return {"status": "nicht_geschrieben", "grund": "kein_veroeffentlichter_stichtag",
                    "date": date_iso, "abrufe": calls}
        stichtag = sd.isoformat()
        # 2) gefilterte Abrufe je Zweig
        records: dict = {}
        for zw, extra in (("A", PAYLOAD_A), ("B", PAYLOAD_B)):
            st, rows = _post(_payload(stichtag, extra), post_fn, clock, deadline, url)
            calls += 1
            if st != "ok":
                return {"status": "nicht_geschrieben", "grund": f"zweig_{zw}_{st}",
                        "date": date_iso, "stichtag": stichtag, "abrufe": calls}
            bad = check_answer(rows, stichtag, zw)
            if bad:
                return {"status": "nicht_geschrieben", "grund": f"zweig_{zw}_{bad}",
                        "date": date_iso, "stichtag": stichtag, "abrufe": calls}
            for r in rows:
                z = zweige(r)
                sym = _pick(r, _F_SYMBOL)
                if zw in z and sym:
                    prev = records.get(sym)
                    merged = sorted(set((prev[1] if prev else []) + z))
                    records[sym] = (r, merged)
        if not records:
            return {"status": "nicht_geschrieben", "grund": "keine_kandidaten",
                    "date": date_iso, "stichtag": stichtag, "abrufe": calls}
        splits, split_da = split_info(root, stichtag)
        out = build_rows(records, date_iso=date_iso, stichtag=stichtag,
                         pub=pub_fn(sd).isoformat(), pool=set(pool_tickers or []),
                         top10=set(top10_tickers or []),
                         watchlist=set(watchlist_tickers or []), run_ts=run_ts,
                         berechnet_utc=berechnet_utc, code_sha=code_sha, splits=splits,
                         split_liste_da=split_da)
        status, n, n_skip = write_rows(out, root, gate_fn=gate_fn, is_trading_fn=is_trading_fn)
        return {"status": status, "date": date_iso, "stichtag": stichtag, "zeilen": n,
                "uebersprungen_doppelt": n_skip, "kandidaten": len(out),
                "nicht_im_pool": sum(1 for r in out if not r["im_yahoo_pool"]),
                "zweig_a": sum(1 for r in out if "A" in r["regel_zweig"]),
                "zweig_b": sum(1 for r in out if "B" in r["regel_zweig"]),
                "abrufe": calls, "dauer_s": round(clock() - t0, 1)}
    except _Stop as exc:
        return {"status": "nicht_geschrieben", "grund": f"{exc} (kein Retry)", "abrufe": calls}
    except Exception as exc:  # noqa: BLE001
        return {"status": "fehler", "grund": f"{type(exc).__name__}: {str(exc)[:160]}",
                "abrufe": calls}


def log_line(res: dict) -> str:
    st = res.get("status")
    if st in ("geschrieben", "schon_vorhanden"):
        return (f"[sucher_schatten] {st} {res.get('date')} (Stichtag {res.get('stichtag')}): "
                f"{res.get('zeilen')} Zeilen von {res.get('kandidaten')} Kandidaten "
                f"(A {res.get('zweig_a')}, B {res.get('zweig_b')}, nicht im Yahoo-Kreis "
                f"{res.get('nicht_im_pool')}) · {res.get('abrufe')} Abrufe · {res.get('dauer_s')} s")
    return (f"[sucher_schatten] {st}: {res.get('grund')}"
            + (f" · {res.get('abrufe')} Abrufe" if res.get("abrufe") is not None else ""))


def is_warning(res: dict) -> bool:
    return res.get("status") in ("fehler", "nicht_geschrieben")


# ── Digest (einziger Konsument) ──────────────────────────────────────────────
ROT_AB_HANDELSTAGEN = 3


def _all_rows(root) -> list[dict]:
    d = os.path.join(str(root), SUCHER_DIR)
    try:
        names = sorted(n for n in os.listdir(d) if n.endswith(".jsonl"))
    except FileNotFoundError:
        return []
    rows: list[dict] = []
    for n in names:
        rows.extend(_read_jsonl(os.path.join(d, n)))
    return rows


def _fmt(d_iso: str) -> str:
    return f"{d_iso[8:10]}.{d_iso[5:7]}."


def digest_line(root) -> str:
    """„Sucher-Schatten: läuft · letzter Tag · Zeilen · davon nicht im Yahoo-Kreis“."""
    try:
        rows = _all_rows(root)
        if not rows:
            return "🔎 Sucher-Schatten: sammelt ab dem nächsten Postclose (noch keine Zeile)"
        days = sorted({r.get("date") for r in rows if isinstance(r.get("date"), str)})
        last = days[-1]
        day = [r for r in rows if r.get("date") == last]
        n_out = sum(1 for r in day if r.get("im_yahoo_pool") is False)
        n_a = sum(1 for r in day if "A" in (r.get("regel_zweig") or []))
        n_b = sum(1 for r in day if "B" in (r.get("regel_zweig") or []))
        st = {r.get("stichtag") for r in day}
        st_s = _fmt(sorted(x for x in st if isinstance(x, str))[-1]) if st else "?"
        return (f"🔎 Sucher-Schatten: läuft · letzter Tag {_fmt(last)} (Stichtag {st_s}) · "
                f"Zeilen {len(rows)} · am letzten Tag {len(day)} (A {n_a} · B {n_b}), "
                f"davon nicht im Yahoo-Kreis {n_out}")
    except Exception:  # noqa: BLE001
        return "🔎 Sucher-Schatten: Status nicht ermittelbar"


def warn_line(root, bh_path) -> str | None:
    """🔴, wenn an den letzten ``ROT_AB_HANDELSTAGEN`` Postclose-Tagen
    (backtest_history, ohne Bootstrap) keine Sucher-Zeile steht — erst ab der
    ersten geschriebenen Zeile (kein Fehlalarm vor dem Start). Deckt „0
    Kandidaten“ und „kein Schreiben“ ab (bei 0 Kandidaten wird nichts geschrieben)."""
    try:
        rows = _all_rows(root)
        days = {r.get("date") for r in rows if isinstance(r.get("date"), str)}
        if not days:
            return None
        first = min(days)
        with open(bh_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        bt = set()
        for e in data if isinstance(data, list) else []:
            if isinstance(e, dict) and not e.get("bootstrap"):
                iso = _de_to_iso(str(e.get("date", "")))
                if iso and iso > first:
                    bt.add(iso)
        lastn = sorted(bt)[-ROT_AB_HANDELSTAGEN:]
        if len(lastn) < ROT_AB_HANDELSTAGEN:
            return None
        if not any(x in days for x in lastn):
            return (f"🔴 Sucher-Schatten: an den letzten {ROT_AB_HANDELSTAGEN} Postclose-Tagen "
                    f"({', '.join(_fmt(x) for x in lastn)}) keine Zeile — FINRA-Abruf oder "
                    f"0 Kandidaten? Logzeile [sucher_schatten] im Tageslauf ansehen")
        return None
    except Exception:  # noqa: BLE001
        return None
