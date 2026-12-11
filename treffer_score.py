"""Treffer-Score (unvalidiert) — täglicher SUW-Schatten-Wert für die Top-10.

Easy-Entscheid 15.11.2026: Der SUW-Wert („Leerverkäufer unter Wasser“, von
Beschwitz/Massa) erscheint auf der Hauptkarte unter dem Namen
„Treffer-Score (unvalidiert)“ und als vierter Eintrag im Sortier-Menü.

SCHATTEN-WERT: kein Einfluss auf Setup-Score, KI-Score, Conviction, Filter,
Auswahl oder gespeicherte Reihenfolge der Top-10. Berechnet wird er in
``generate_report.main()`` erst, wenn die Top-10 fest steht; er landet NUR im
Feld ``treffer_score`` und in ``suw_daily.jsonl``.

FREEZE-TRENNUNG (bindend): Der eingefrorene Test „VORABREGISTRIERUNG — SUW“
liest dieses Tagesfeld und ``suw_daily.jsonl`` NIE. Er rechnet selbst aus
endgültigen Daten (``scripts/suw_eval.py``, Betriebsart test). Das Tagesfeld
ist immer vorläufig: der Schlusskurs des Einstiegstags kommt aus dem
Postclose-Lauf und gilt erst am Folgetag ab 07:00 ET als endgültig.

Rechenkern: ``scripts/suw_eval.py`` (``window_days``, ``parse_finra``,
``suw_value``; Lesarten L1–L9) — keine zweite Formel. Neu hier sind nur
Abruf (Zwischenspeicher ``finra_cache/``, Zeitlimit), Rang und Speicherung.

Fail-soft: jeder Fehler (FINRA, Yahoo, Zeitlimit, Datei) lässt das Feld leer;
der Daily-Lauf läuft normal weiter. Unbekannt ist nicht 0: ohne Wert kein Rang.
"""
from __future__ import annotations

import json
import math
import pathlib
import sys
import time
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Sequence

_ROOT = pathlib.Path(__file__).resolve().parent
_SCRIPTS = _ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import suw_eval  # noqa: E402  — Rechenkern (eingefroren, Lesarten L1–L9)

DAILY_FILE = "suw_daily.jsonl"
CACHE_DIR = "finra_cache"
CACHE_KEEP_DAYS = 25            # Easy-Entscheid: 25 Börsentage im Zwischenspeicher
FINRA_TIMEOUT_S = 10            # je Datei
TOTAL_BUDGET_S = 60             # FINRA gesamt
YAHOO_TIMEOUT_S = 20
STAND_VORLAEUFIG = "vorläufig"
GRUND_TAGESSCHLUSS_FEHLT = "Tagesschluss fehlt"
GRUND_KURS_FEHLT = "Kurs fehlt"
RUECKFALL_MAX_HANDELSTAGE = 3   # Easy-Entscheid 23.11.2026: 3 zählt, 4 nicht
GRUND_VOR_OEFFNUNG = "vor Börsenöffnung"      # Vorschau vor 09:30 ET: kein Tageskurs
GRUND_KEIN_HANDELSTAG = "kein Handelstag"   # Vorschau an Wochenende/Feiertag
SCHEMA_V = 1


def _finite(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


# ── Abruf FINRA mit Zwischenspeicher und Zeitlimit ───────────────────────────
def _fetch_finra_http(d: date, timeout: float) -> tuple[str | None, str]:
    import requests
    try:
        r = requests.get(suw_eval.FINRA_URL.format(d=d.strftime("%Y%m%d")), timeout=timeout,
                         headers={"User-Agent": "squeeze-report-treffer-score"})
    except Exception as exc:  # noqa: BLE001
        return None, f"fehler:{type(exc).__name__}"
    if r.status_code != 200:
        return None, f"http_{r.status_code}"
    return r.text, "ok"


def load_finra(dates: Sequence[date], *, cache_dir, fetch=_fetch_finra_http,
               budget_s: float = TOTAL_BUDGET_S, clock: Callable[[], float] = time.monotonic
               ) -> tuple[dict, dict]:
    """{date: Dateitext} für die gefragten Tage. Erst Zwischenspeicher, dann
    Abruf (Zeitlimit je Datei + Gesamtbudget). Liefert (texte, status)."""
    cdir = pathlib.Path(cache_dir)
    try:
        cdir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    texts, status = {}, {}
    start = clock()
    for d in sorted(set(dates)):
        f = cdir / f"CNMSshvol{d.strftime('%Y%m%d')}.txt"
        try:
            if f.is_file():
                texts[d] = f.read_text(encoding="utf-8")
                status[d.isoformat()] = "cache"
                continue
        except OSError:
            pass
        rest = budget_s - (clock() - start)
        if rest <= 0:
            status[d.isoformat()] = "zeitlimit"
            continue
        text, why = fetch(d, min(FINRA_TIMEOUT_S, rest))
        status[d.isoformat()] = why
        if text is None:
            continue
        texts[d] = text
        try:
            f.write_text(text, encoding="utf-8")
        except OSError:
            pass
    return texts, status


def prune_cache(cache_dir, keep: int = CACHE_KEEP_DAYS) -> int:
    """Behält die jüngsten ``keep`` Dateien (Börsentage) im Zwischenspeicher."""
    cdir = pathlib.Path(cache_dir)
    try:
        files = sorted(cdir.glob("CNMSshvol*.txt"))
    except OSError:
        return 0
    n = 0
    for f in files[:-keep] if keep > 0 else files:
        try:
            f.unlink()
            n += 1
        except OSError:
            pass
    return n


# ── Abruf Yahoo (ohne Dividenden-Bereinigung) ────────────────────────────────
def _fetch_closes_yf(tickers: Sequence[str], start: date, end_excl: date, *,
                     splits_out: dict | None = None) -> dict:
    """{ticker: {date: Close}} — yfinance auto_adjust=False, Spalte Close.

    ``actions=True`` (Easy-Entscheid 01.12.2026, Treffer-Kachel): derselbe Abruf
    liefert die Spalte „Stock Splits“; ist ``splits_out`` übergeben, landen dort
    je Ticker {Datum: Faktor} für Tage mit Split (Faktor != 0). Die Schlusskurse
    bleiben unverändert (Probe E5c: mit und ohne actions an allen 8199 Tagen
    gleich). Ticker ohne Spalte fehlen in ``splits_out`` (= unbekannt)."""
    import yfinance as yf
    out: dict = {}
    df = yf.download(list(tickers), start=start.isoformat(), end=end_excl.isoformat(),
                     interval="1d", auto_adjust=False, actions=True, group_by="ticker",
                     threads=True, progress=False, timeout=YAHOO_TIMEOUT_S)
    if df is None or getattr(df, "empty", True):
        return out
    for t in tickers:
        try:
            sub = df[t] if len(tickers) > 1 else df
            col = sub["Close"]
        except Exception:  # noqa: BLE001
            continue
        if splits_out is not None:
            try:
                sp = {}
                for idx, f in sub["Stock Splits"].items():
                    try:
                        f = float(f)
                    except (TypeError, ValueError):
                        continue
                    if math.isfinite(f) and f != 0:
                        sp[idx.date()] = f
                splits_out[t] = sp
            except Exception:  # noqa: BLE001 — Spalte fehlt: Split unbekannt
                pass
        vals = {}
        for idx, c in col.items():
            try:
                c = float(c)
            except (TypeError, ValueError):
                continue
            if math.isfinite(c) and c > 0:
                vals[idx.date()] = c
        if vals:
            out[t] = vals
    return out


def _accepts_splits(fn) -> bool:
    """Nimmt der Abruf ``splits_out`` an? (Test-Attrappen ohne den Parameter
    rechnen unverändert, Split dann unbekannt.)"""
    try:
        import inspect
        return "splits_out" in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


def _mark_split(it: dict, splits: dict | None, ticker, wdays, report_day: date) -> None:
    """Kennzeichen „Split im Fenster“ (nur Kennzeichen, der Wert wird NICHT
    umgerechnet). Fenster = die Fenstertage D−20 … D−1 des Rechenkerns; der Abruf
    endet vor D, ein Split AM Tag D ist darin nicht sichtbar (dokumentiert).
    ``split_im_fenster``: True / False / None (unbekannt: kein Abruf, keine
    Spalte); ``split_tage``: [{datum, faktor}] aufsteigend."""
    if splits is None or ticker not in splits:
        it["split_im_fenster"] = None
        it["split_tage"] = []
        return
    lo = min(wdays) if wdays else report_day
    hits = sorted((d, f) for d, f in (splits.get(ticker) or {}).items() if lo <= d <= report_day)
    it["split_im_fenster"] = bool(hits)
    it["split_tage"] = [{"datum": d.isoformat(), "faktor": round(float(f), 6)} for d, f in hits]


# ── Rang (Gleichstand wie im Freeze-Block: pool_position, dann Ticker) ───────
def assign_ranks(items: Sequence[dict]) -> None:
    """Setzt ``rang`` (1 = höchster Wert) und ``n_mit_wert`` für Einträge mit
    endlichem ``wert``; ohne Wert: rang None. Gleichstand: kleinere
    pool_position, dann Ticker alphabetisch (L8)."""
    with_val = [it for it in items if _finite(it.get("wert"))]

    def pos(it):
        p = it.get("pool_position")
        return p if _finite(p) else float("inf")

    ordered = sorted(with_val, key=lambda it: (-it["wert"], pos(it), str(it["ticker"])))
    n = len(ordered)
    for i, it in enumerate(ordered, start=1):
        it["rang"] = i
        it["n_mit_wert"] = n
    for it in items:
        if not _finite(it.get("wert")):
            it["rang"] = None
            it["n_mit_wert"] = n


# ── Hauptfunktion ───────────────────────────────────────────────────────────
def compute_for_top10(top10: Sequence[dict], report_day: date, *, cache_dir=CACHE_DIR,
                      fetch_finra=_fetch_finra_http, fetch_closes=_fetch_closes_yf,
                      clock: Callable[[], float] = time.monotonic, holidays=None,
                      budget_s: float = TOTAL_BUDGET_S, extra: Sequence[dict] = (),
                      intraday: bool = False) -> tuple[list[dict], dict]:
    """Berechnet je Top-10-Eintrag den Treffer-Score. Reine Leseoperation auf
    ``top10`` (kein Schreiben ins Stock-Dict). Liefert (items, info). Wirft
    nie: jeder Fehler → Einträge ohne Wert mit Grund.

    ``extra`` (23.11.2026): weitere angezeigte Aktien (Watchlist außerhalb der
    Top-10) im SELBEN Abruf — Wert ohne Rang (``top10`` = False). ``intraday``:
    Vorschau-Lauf, c_D = aktueller Kurs des Laufs (``s["price"]``) statt
    Tagesschluss; Fenster, Gewichtung und Fehl-Regel unverändert (derselbe
    Kern ``suw_eval.suw_value``)."""
    items: list[dict] = []
    info: dict = {}
    for i, s in enumerate(top10, start=1):
        items.append({"ticker": s.get("ticker"), "pool_position": i, "wert": None,
                      "grund": None, "c_d": None, "r": None, "fehlende_tage": None,
                      "top10": True, "split_im_fenster": None, "split_tage": []})
    for s in extra or ():
        items.append({"ticker": s.get("ticker"), "pool_position": None, "wert": None,
                      "grund": None, "c_d": None, "r": None, "fehlende_tage": None,
                      "top10": False, "split_im_fenster": None, "split_tage": []})
    stocks = list(top10) + list(extra or ())
    try:
        wdays = suw_eval.window_days(report_day, holidays=holidays)
        texts, fstatus = load_finra(wdays, cache_dir=cache_dir, fetch=fetch_finra,
                                    budget_s=budget_s, clock=clock)
        info["finra"] = {"benoetigt": len(wdays),
                         "aus_cache": sum(1 for v in fstatus.values() if v == "cache"),
                         "fehlend": sorted(k for k, v in fstatus.items() if v not in ("ok", "cache"))}
        tickers = [it["ticker"] for it in items if it["ticker"]]
        sv_by_t: dict = {}
        for d, txt in texts.items():
            for sym, v in suw_eval.parse_finra(txt, set(tickers)).items():
                sv_by_t.setdefault(sym, {})[d] = v
        splits: dict | None = {} if _accepts_splits(fetch_closes) else None
        try:
            if splits is not None:
                closes = fetch_closes(tickers, min(wdays) - timedelta(days=5), report_day,
                                      splits_out=splits)
            else:
                closes = fetch_closes(tickers, min(wdays) - timedelta(days=5), report_day)
        except Exception as exc:  # noqa: BLE001
            closes = {}
            splits = None
            info["yahoo_fehler"] = type(exc).__name__
        for it, s in zip(items, stocks):
            t = it["ticker"]
            _mark_split(it, splits, t, wdays, report_day)
            c_d = s.get("price")
            if intraday:
                if not (_finite(c_d) and c_d > 0):
                    it["grund"] = GRUND_KURS_FEHLT
                    continue
            else:
                bar_ok = (s.get("letzte_zeile") != "vortag_rueckfall"
                          and (s.get("bar_date") in (None, report_day.isoformat())))
                if not (bar_ok and _finite(c_d) and c_d > 0):
                    it["grund"] = GRUND_TAGESSCHLUSS_FEHLT
                    continue
            # nur Tage VOR D aus dem Abruf (D selbst kommt aus der reparierten
            # letzten Tageszeile des Daily-Laufs)
            cl = {k: v for k, v in (closes.get(t) or {}).items() if k < report_day}
            cl[report_day] = float(c_d)
            v, why, miss = suw_eval.suw_value(report_day, wdays, sv_by_t.get(t, {}), cl)
            it["fehlende_tage"] = miss
            it["c_d"] = round(float(c_d), 4)
            if v is None:
                it["grund"] = why
                continue
            # R nur für die Log-Zeile, aus dem Kern-Ergebnis zurückgerechnet
            # (SUW = c_D / R − 1) — keine zweite Formel.
            it["r"] = round(float(c_d) / (1 + v / 100.0), 4)
            it["wert"] = round(v, 4)
    except Exception as exc:  # noqa: BLE001 — leer statt Abbruch
        info["fehler"] = type(exc).__name__
        for it in items:
            if it["wert"] is None and it["grund"] is None:
                it["grund"] = "nicht_berechnet"
    # Rang nur unter den Top-10 des Laufs; Watchlist-Werte ohne Rang.
    assign_ranks([it for it in items if it["top10"]])
    for it in items:
        if not it["top10"]:
            it["rang"] = None
            it["n_mit_wert"] = None
    datum = report_day.isoformat()
    for it in items:
        it["datum"] = datum
        it["stand"] = STAND_VORLAEUFIG
    return items, info


def field_from_item(it: dict) -> dict:
    """Feld ``treffer_score`` für das Stock-Dict."""
    return {"wert": it.get("wert"), "rang": it.get("rang"), "n_mit_wert": it.get("n_mit_wert"),
            "datum": it.get("datum"), "stand": it.get("stand"), "grund": it.get("grund"),
            "split_im_fenster": it.get("split_im_fenster"),
            "split_tage": list(it.get("split_tage") or [])}


def _row_valid(o: dict, gate_fn) -> bool:
    """Zählt eine BESTEHENDE ``suw_daily``-Zeile für den Doppelschutz mit?

    Nur, wenn sie aus einem gültigen Postclose stammt (Nachtrag #773, 03.12.2026):
    ``datum`` ist ein US-Handelstag UND derselbe Vintage-Guard wie beim Backtest-
    Append (``backtest_history._vintage_gate_decision``, Laufzeit-Teil) hätte zum
    Zeitpunkt ``berechnet_utc`` angehängt. So blockieren die ungültigen
    Bestandszeilen (26.11. Feiertag, 02.12. 17:01 UTC, 03.12. 21:09 UTC —
    before_close) keinen späteren gültigen Lauf. Unlesbare Zeitstempel zählen
    als gültig (lieber keine Doppelzeile)."""
    try:
        d = date.fromisoformat(str(o.get("datum")))
    except ValueError:
        return True
    if not suw_eval.is_trading_day(d):
        return False
    if gate_fn is None:
        return True
    try:
        from zoneinfo import ZoneInfo
        ts = datetime.fromisoformat(str(o.get("berechnet_utc")).replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        act, _ = gate_fn(d.strftime("%d.%m.%Y"), d.isoformat(), ts.astimezone(ZoneInfo("America/New_York")))
    except Exception:  # noqa: BLE001
        return True
    return act == "append"


def append_daily(items: Sequence[dict], path=DAILY_FILE, *, now: datetime | None = None,
                 gate_fn=None) -> int:
    """Hängt je Eintrag eine Zeile an ``suw_daily.jsonl`` (nur anhängen).

    Seit 08.12.2026 (Tagesschutz): hat ``datum`` schon Zeilen eines gültigen
    Laufs, wird für diesen Tag gar nichts mehr geschrieben.
    Seit 02.12.2026 (Nachhol-Wächter, A2): keine Doppelzeile über (datum, ticker)
    — gezählt werden dabei nur Zeilen eines GÜLTIGEN Laufs (``_row_valid``;
    ``gate_fn`` = Vintage-Guard, vom Aufrufer übergeben). Und kein Schreiben für
    einen Nicht-Handelstag (Thanksgiving 26.11.2026: 10 leere Zeilen; diese
    bleiben stehen, jede Auswertung überspringt Feiertags-Zeilen). Ob DIESER Lauf
    überhaupt schreiben darf, entscheidet der Aufrufer mit demselben Guard.
    Rückgabe: Zahl der geschriebenen Zeilen."""
    ts = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    seen: set[tuple] = set()
    days_present: set = set()   # Tagesschutz (08.12.2026): Tag mit gültigen Zeilen
    try:
        with open(path, encoding="utf-8") as fh:
            for ln in fh:
                try:
                    o = json.loads(ln)
                except ValueError:
                    continue
                if isinstance(o, dict) and _row_valid(o, gate_fn):
                    seen.add((o.get("datum"), o.get("ticker")))
                    days_present.add(o.get("datum"))
    except OSError:
        pass
    lines = []
    for it in items:
        key = (it.get("datum"), it.get("ticker"))
        # Tagesschutz (Easy-Entscheid 08.12.2026): hat der Tag schon Zeilen eines
        # gültigen Laufs, schreibt ein weiterer Lauf nichts — auch nicht für
        # Ticker nur seiner abweichenden Top-10 (07.12.2026: FUBO als 11. Zeile).
        if key in seen or it.get("datum") in days_present:
            continue
        try:
            if not suw_eval.is_trading_day(date.fromisoformat(str(it.get("datum")))):
                continue
        except ValueError:
            pass
        seen.add(key)
        row = {"schema_v": SCHEMA_V, "datum": it.get("datum"), "ticker": it.get("ticker"),
               "pool_position": it.get("pool_position"), "wert": it.get("wert"),
               "rang": it.get("rang"), "n_mit_wert": it.get("n_mit_wert"),
               "stand": it.get("stand"), "grund": it.get("grund"), "c_d": it.get("c_d"),
               "r": it.get("r"), "fehlende_tage": it.get("fehlende_tage"), "berechnet_utc": ts,
               "split_im_fenster": it.get("split_im_fenster"),
               "split_tage": list(it.get("split_tage") or [])}
        lines.append(json.dumps(row, ensure_ascii=False, sort_keys=True))
    with open(path, "a", encoding="utf-8") as fh:
        for ln in lines:
            fh.write(ln + "\n")
    return len(lines)


def _default_gate():
    """Vintage-Guard für die Leser (lazy; ohne ``backtest_history`` im Pfad —
    z. B. ohne yfinance — bleibt nur die Handelstag-Prüfung)."""
    try:
        from backtest_history import _vintage_gate_decision
        return _vintage_gate_decision
    except Exception:  # noqa: BLE001
        return None


def load_last_postclose(path=DAILY_FILE, *, gate_fn=None) -> tuple[str | None, dict]:
    """Letzter Postclose-Tag in ``suw_daily.jsonl``: (Datum ISO, {ticker: Zeile}).
    Nur Zeilen eines gültigen Laufs (``_row_valid``, Guardian #773).
    Fehlende/kaputte Datei → (None, {})."""
    gate_fn = gate_fn or _default_gate()
    rows: list[dict] = []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                try:
                    obj = json.loads(line)
                except (json.JSONDecodeError, ValueError):
                    continue
                if (isinstance(obj, dict) and obj.get("datum") and obj.get("ticker")
                        and _row_valid(obj, gate_fn)):
                    rows.append(obj)
    except OSError:
        return None, {}
    if not rows:
        return None, {}
    last = max(r["datum"] for r in rows)
    out = {}
    for r in rows:
        if r["datum"] == last:
            out[r["ticker"]] = r     # spätere Zeile desselben Tages gewinnt
    return last, out


def load_last_value_per_ticker(path=DAILY_FILE, *, gate_fn=None) -> dict:
    """{ticker: jüngste Postclose-Zeile mit endlichem Wert} aus
    ``suw_daily.jsonl`` (für den Rückfall im Vorschau-Lauf). Nur Zeilen eines
    gültigen Laufs (``_row_valid``, Guardian #773). Fail-soft."""
    gate_fn = gate_fn or _default_gate()
    out: dict = {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                try:
                    obj = json.loads(line)
                except (json.JSONDecodeError, ValueError):
                    continue
                if not (isinstance(obj, dict) and obj.get("ticker") and obj.get("datum")
                        and _finite(obj.get("wert")) and _row_valid(obj, gate_fn)):
                    continue
                cur = out.get(obj["ticker"])
                if cur is None or str(obj["datum"]) >= str(cur["datum"]):
                    out[obj["ticker"]] = obj
    except OSError:
        return {}
    return out


def trading_days_since(datum_iso: str, report_day: date, holidays=None) -> int | None:
    """US-Handelstage NACH ``datum_iso`` bis einschließlich ``report_day``
    (Wochenenden/Feiertage zählen nicht). None bei unlesbarem Datum."""
    try:
        d0 = date.fromisoformat(str(datum_iso))
    except (TypeError, ValueError):
        return None
    n = 0
    x = d0 + timedelta(days=1)
    while x <= report_day:
        if suw_eval.is_trading_day(x, holidays):
            n += 1
        x += timedelta(days=1)
    return n


def split_count_text(items: Sequence[dict]) -> str:
    """Zählung der Split-Kennzeichen je Lauf (Guardian #779: „alle unbekannt“
    darf nicht still bleiben). Rückgabe z. B. „Split ja 1 · nein 9 · unbekannt 0“;
    sind ALLE unbekannt, mit Warn-Präfix „⚠ Split-Kennzeichen fehlt“."""
    ja = nein = unb = 0
    for it in items or []:
        v = it.get("split_im_fenster") if isinstance(it, dict) else None
        if v is True:
            ja += 1
        elif v is False:
            nein += 1
        else:
            unb += 1
    txt = f"Split ja {ja} · nein {nein} · unbekannt {unb}"
    if unb and not ja and not nein:
        txt = "⚠ Split-Kennzeichen fehlt (Spalte 'Stock Splits' nicht gelesen) · " + txt
    return txt


def log_line(items: Sequence[dict]) -> str | None:
    """Eine Zeile für die Hand-Nachrechnung: erster Eintrag mit Wert."""
    for it in items:
        if _finite(it.get("wert")):
            return (f"[treffer_score] {it['ticker']} D={it['datum']} c_D={it['c_d']} "
                    f"R={it['r']} fehlende_tage={it['fehlende_tage']} wert={it['wert']}")
    return None


def digest_line(path=DAILY_FILE) -> str:
    """„Treffer-Score: x/10 mit Wert“ für den letzten Postclose-Tag (fail-soft)."""
    try:
        d, rows = load_last_postclose(path)
        if not rows:
            return "📐 Treffer-Score: noch kein Postclose-Wert"
        n_val = sum(1 for r in rows.values() if _finite(r.get("wert")))
        dd = datetime.strptime(d, "%Y-%m-%d").strftime("%d.%m.")
        return f"📐 Treffer-Score: {n_val}/{len(rows)} mit Wert (Stand {dd}, vorläufig)"
    except Exception:  # noqa: BLE001
        return "📐 Treffer-Score: nicht ermittelbar"
