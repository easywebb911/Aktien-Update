#!/usr/bin/env python3
"""
KI-Agent — ki_agent.py

Läuft alle 30 Minuten, 24/7.
Überwacht die aktuellen Top-10-Kandidaten auf Squeeze-Trigger aus mehreren
kostenlosen Quellen und sendet Alert-E-Mails bei relevanten Signalen.

Datenquellen:
  1. Yahoo Finance (yfinance)   — Kurs, Intraday-Volumen, Rel. Volumen, Spanne
  2. Yahoo Finance News RSS     — Schlagzeilen
  3. Reddit (public JSON API)   — Erwähnungen + Sentiment in WSB/stocks/shortsqueeze
  4. SEC EDGAR RSS              — neue 8-K-Meldungen, inhaltlich gewichtet
  5. Finviz News RSS            — alternative Nachrichtenquelle
  6. yfinance calendar          — Earnings-Datum je Ticker
  7. FDA Press Release RSS      — PDUFA-Meldungen (kein Bot-Schutz)
  8. OpenInsider RSS            — Insider-Käufe (letzte 30 Tage)
  9. FINRA Daily Short Volume   — Short-Volumenanteil je Ticker (kostenlos)
 10. SEC Form 4                 — Insider-Transaktionsmeldungen (7-Tage-Fenster)

Outputs:
  agent_signals.json  — Signal-Score + insider_buy-Flag je Ticker, gelesen von der Website
  agent_state.json    — Cooldown-Tracking, committet nach jedem Run
"""

import json
import logging
import math
import os
import re
import smtplib
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import pandas as pd
import requests
import yfinance as yf

from config import *   # zentrale Konstanten (Schwellen, Score-Gewichte, Timeouts, Pfade)

# Konstanten (Alert-Schwellen, Score-Gewichte, Trigger, Keywords, Pfade)
# kommen aus config.py — Anpassungen dort vornehmen.

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger(__name__)


# ── Zeitzonen-Hilfsfunktionen ─────────────────────────────────────────────────

def now_berlin() -> datetime:
    return datetime.now(BERLIN)


def get_market_phase() -> str:
    """Gibt die aktuelle US-Marktphase zurück (Eastern Time)."""
    now_et = datetime.now(EASTERN)
    if now_et.weekday() >= 5:
        return "Geschlossen"
    mins = now_et.hour * 60 + now_et.minute
    if 4 * 60 <= mins < 9 * 60 + 30:
        return "Pre-Market"
    if 9 * 60 + 30 <= mins < 16 * 60:
        return "Regulär"
    if 16 * 60 <= mins < 20 * 60:
        return "After-Hours"
    return "Geschlossen"


def get_alert_threshold(phase: str) -> int:
    """Gibt die phasenabhängige Alert-Schwelle zurück (Fix 2)."""
    return {
        "Regulär":     ALERT_THRESHOLD_REGULAR,
        "Pre-Market":  ALERT_THRESHOLD_PREMARKET,
        "After-Hours": ALERT_THRESHOLD_AFTERHOURS,
        "Geschlossen": ALERT_THRESHOLD_CLOSED,
    }.get(phase, ALERT_THRESHOLD_REGULAR)


# ── index.html parsen → Top-10-Ticker ─────────────────────────────────────────

def parse_top_tickers() -> list[str]:
    """Extrahiert Ticker aus dem gerenderten Content (Bootstrap-Shell-Vorbau:
    app.html ist der kanonische Content-Pfad, Fallback index.html).

    Filtert Phantom-Einträge („TICKER", Platzhalter, Flag-Emoji-Reste) und
    akzeptiert nur valide Symbole: 1–6 Zeichen, nur Buchstaben/Zahlen.
    """
    # Phase 0: app.html bevorzugt (kanonisch); index.html-Fallback deckt die
    # erste Zyklus-Runde ab, bevor der erste Daily-Run app.html committed hat
    # → nie leere Top-10 durch fehlende app.html (Zero-Downtime-Repoint).
    _src = APP_HTML if APP_HTML.exists() else INDEX_HTML
    if not _src.exists():
        log.error("Weder app.html noch index.html gefunden.")
        return []
    html = _src.read_text(encoding="utf-8")
    tickers = re.findall(r'<span class="ticker">([^<]+)</span>', html)
    clean: list[str] = []
    for raw in tickers:
        # Ticker-Symbol extrahieren (ohne Flag-Emoji, Whitespace etc.)
        m = re.search(r'[A-Z0-9][A-Z0-9.\-]*', raw.strip().upper())
        if not m:
            continue
        t = m.group().split(".")[0]   # US-Ticker ohne Exchange-Suffix
        # Phantom-Ticker herausfiltern: kein Platzhalter, nur Buchstaben/Zahlen,
        # Länge 1–6 — verhindert dass z.B. "TICKER" aus Template-Resten in die
        # Pipeline gelangt und FINRA/Reddit-Queries verschmutzt.
        if t == "TICKER" or not re.match(r"^[A-Z0-9]{1,6}$", t):
            continue
        if t not in clean:
            clean.append(t)
    log.info("Top-Ticker aus %s: %s", _src.name, clean)
    return clean


_TICKER_RE = re.compile(r"^[A-Z0-9]{1,6}$")


def parse_monitored_tickers() -> list[str]:
    """Coverage-Pool für KI-Agent-Tick (Phase 2, 16.05.2026).

    Pool = Top-10 (aus ``index.html``) ∪ persönliche Watchlist (aus
    ``watchlist_personal.json``) ∪ aktive Positionen (aus
    ``positions.json``). Set-Union vermeidet Duplikate.

    Hintergrund: KI-Agent lief bislang nur über Top-10. Watchlist-
    Outsider (z. B. Easys offene Positionen außerhalb der Top-10) hatten
    keinen KI-Score / StockTwits / UOA / EDGAR-Tracking. Nach Phase 1
    (Conviction-Coverage, PR #176) steht Conviction-Gating auch für
    Watchlist-Outsider zur Verfügung — der Coverage-Pool kann
    sicher erweitert werden, Push-Spam-Schutz bleibt durch das Gating
    (≥ 75) erhalten.

    Fail-soft: fehlende oder kaputte Dateien werden geskippt; Watchlist
    und Positions sind beide optional. Returnt mindestens den
    Top-10-Pool.

    Ticker-Hygiene: 1–6 alphanumerische Zeichen (analog
    parse_top_tickers); ungültige Symbole werden gefiltert.
    """
    tickers: set[str] = set(parse_top_tickers())

    # Persönliche Watchlist (manual_personal-Tickers, materialisiert
    # vom pull_gist_data.py-Workflow-Step).
    wl_path = Path("watchlist_personal.json")
    if wl_path.exists():
        try:
            wl = json.loads(wl_path.read_text(encoding="utf-8"))
            if isinstance(wl, list):
                for raw in wl:
                    if not raw:
                        continue
                    t = str(raw).strip().upper().split(".")[0]
                    if _TICKER_RE.match(t):
                        tickers.add(t)
        except (OSError, json.JSONDecodeError) as exc:
            log.debug("parse_monitored_tickers: watchlist_personal "
                      "Lese-Fehler: %s", exc)

    # Aktive Positionen (gerade auch wenn nicht in Top-10 / Watchlist).
    pos_path = Path("positions.json")
    if pos_path.exists():
        try:
            pos = json.loads(pos_path.read_text(encoding="utf-8"))
            if isinstance(pos, dict):
                for raw in pos.keys():
                    t = str(raw).strip().upper().split(".")[0]
                    if _TICKER_RE.match(t):
                        tickers.add(t)
        except (OSError, json.JSONDecodeError) as exc:
            log.debug("parse_monitored_tickers: positions Lese-Fehler: %s",
                      exc)

    result = sorted(tickers)
    log.info("Monitored Coverage-Pool: %d Tickers (Top-10 ∪ Watchlist ∪ "
             "Positions): %s", len(result), result)
    return result


# ── Zustand laden/speichern ───────────────────────────────────────────────────

def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"last_run": None, "cooldowns": {}}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


# Schützt den Alert-Block (is_on_cooldown-Check + send_alert + set_cooldown)
# gegen Doppel-Alerts, falls der Block jemals aus mehreren Threads erreicht
# wird. Aktuell ist der Versand sequenziell, aber der Lock härtet die
# Check-then-Act-Sequenz für künftige Parallelisierung ab.
_alert_lock = threading.Lock()

# Aktueller VIX-Schluss, einmal pro KI-Agent-Run gesetzt. None bei Fetch-
# Fehler oder bevor main() läuft. Wird als „vix_current" in app_data.json
# persistiert (analog zu _FX_USD_EUR in generate_report.py) und steuert
# das Anomaly-Push-Gating (ANOMALY_VIX_PAUSE_THRESHOLD / WARN_THRESHOLD).
_VIX_CURRENT: float | None = None


def _fetch_vix_current() -> float | None:
    """Letzter VIX-Schluss via yfinance ``^VIX``. None bei Fetch-Fehler."""
    try:
        import yfinance as _yf  # local import — yf ist global, aber Klarheit
        h = _yf.download("^VIX", period="5d",
                         progress=False, threads=False)
        if h is not None and not h.empty:
            return round(float(h["Close"].squeeze().dropna().iloc[-1]), 2)
    except Exception as exc:
        log.debug("^VIX fetch failed: %s", exc)
    return None


def _finite(v) -> bool:
    """PRÄDIKAT: ist ``v`` eine echte, endliche Zahl (kein None/NaN/Inf/bool)?

    Lokale Kopie von ``generate_report._finite`` (gleicher Vertrag) —
    bewusst dupliziert statt importiert, um keine Cross-Modul-Kopplung
    zwischen ki_agent.py und generate_report.py einzuführen (analog dem
    im backtest_history.py-Modul-Docstring dokumentierten Zirkular-
    Import-Verzicht). NaN-Härtung 15.08.2026: der Push-Stille-Filter
    prüfte bisher nur ``isinstance(x, (int, float))`` — NaN IST eine
    ``float``-Instanz, das lässt sie durch (``nan > schwelle`` ist
    ``False``, das Silence-Kriterium feuert also NICHT bei einer
    kaputten/fehlenden Kurszelle, obwohl die Bewegung ggf. genau deshalb
    fehlt, weil sie extrem war). ``_finite`` schließt NaN/Inf/bool korrekt
    aus.
    """
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    return math.isfinite(v)


def is_on_cooldown(ticker: str, state: dict) -> bool:
    ts = state.get("cooldowns", {}).get(ticker)
    if not ts:
        return False
    last = datetime.fromisoformat(ts)
    return (now_berlin() - last).total_seconds() < ALERT_COOLDOWN_HOURS * 3600


def set_cooldown(ticker: str, state: dict) -> None:
    state.setdefault("cooldowns", {})[ticker] = now_berlin().isoformat()


# ── Push-History (Phase 2 Stufe 3c-1) ────────────────────────────────────────
# Single-Source-of-Truth lebt in ``push_history.py`` (Repo-Root). Schema-
# Änderungen am push_history-Eintrag müssen dort gemacht werden.
from push_history import _record_push  # noqa: E402
import health_check  # noqa: E402
import trading_date  # noqa: E402
import exit_shadow  # noqa: E402  — Exit-Shadow-Forward-Backfill (Read-only)
# Ausführungskosten-Haircut (12.09.2026) — Single-Source-of-Truth-Funktion lebt
# in backtest_history.py (dort auch von der max_gain_pct-Rolling-Update-Logik
# genutzt), NICHT hier dupliziert.
from backtest_history import apply_round_trip_haircut  # noqa: E402


# Health-Check Phase 2 PR 3 — Tier-3-Provider-Akkumulatoren.
# Pro Provider: per-Call-Latency + Success-Bool wird in _process_ticker
# (oder direkt in main() für single-call Provider) akkumuliert; main()
# emittiert am Ende eine konsolidierte ``record_provider_call``-Zeile,
# sofern ``calls > 0`` (call_attempted-Gating). Reset via
# ``_reset_tier3_accumulators()`` am Anfang von main().
_STOCKTWITS_ACCT:   dict = {"latency_ms": 0, "calls": 0, "failures": 0, "successes": 0, "last_error_repr": None}
_UOA_ACCT:          dict = {"latency_ms": 0, "calls": 0, "failures": 0, "successes": 0, "last_error_repr": None}
_NEWS_RSS_ACCT:     dict = {"latency_ms": 0, "calls": 0, "failures": 0, "successes": 0, "last_error_repr": None}
_EDGAR_8K_ACCT:     dict = {"latency_ms": 0, "calls": 0, "failures": 0, "successes": 0, "last_error_repr": None}
_EDGAR_FORM4_ACCT:  dict = {"latency_ms": 0, "calls": 0, "failures": 0, "successes": 0, "last_error_repr": None}
_EDGAR_13D_G_ACCT:  dict = {"latency_ms": 0, "calls": 0, "failures": 0, "successes": 0, "last_error_repr": None}

# KI-Score-Coverage-Fix (11.10.2026) — Fehlerart-Zähler für claude_sentiment_
# score(). Rein informativ (log.warning pro Fall + ein konsolidierter Zähler-
# Log am Lauf-Ende), KEIN neues Verhalten: der Keyword-Fallback bleibt exakt
# wie vorher. Macht sichtbar, OB der niedrige LLM-Anteil (16,7 % laut Diagnose
# 10.10.2026) eher Rate-Limits, Timeouts oder Parse-Fehler sind — vorher
# ausschließlich auf log.debug (praktisch unsichtbar in Standard-CI-Logs).
_KI_SENTIMENT_ERROR_COUNTS: dict = {
    "no_api_key": 0, "no_headlines": 0, "rate_limit": 0, "http_other": 0,
    "timeout": 0, "request_error": 0, "parse_error": 0,
}
# Sichtbarkeit Haiku (Easy-Entscheid 22.11.2026, Vorschlag A): Versuche und
# Erfolge je Lauf → eine provider_health-Zeile „ki_sentiment“ + Digest-Zeile;
# beim ERSTEN Parse-Fehler je Lauf der Anfang der Rohantwort im Log. Rein
# beobachtend — Rückgabewerte, Prompt, max_tokens, Parser und compute_signal
# bleiben unverändert (KI-Score im Freeze; Reparatur erst nach Freeze-Ende).
_KI_SENTIMENT_CALLS: dict = {"versuche": 0, "erfolg": 0, "rohantwort_geloggt": False}
KI_SENTIMENT_ROH_LOG_CHARS = 80

# KI-Schatten v2 (Variante 0, Easy-Entscheid 06.12./14.12.2026, Weg A) —
# NUR für den frischen Postclose-Pfad (generate_report.
# _compute_fresh_ki_signals_for_backtest, shared["with_v2"]). Thread-lokal,
# weil _process_ticker parallel in Worker-Threads läuft und compute_signal
# (geschützt, unverändert) claude_sentiment_score selbst aufruft:
#   override gesetzt → claude_sentiment_score gibt genau diesen Wert zurück,
#   ohne HTTP-Aufruf und ohne Zähler. v1 im frischen Pfad bekommt (None, "")
#   = exakt das heutige Ergebnis ohne Key (Stichwort-Weg, byte-gleich); v2
#   bekommt die Zahl aus claude_sentiment_score_v2.
# Im stündlichen KI-Lauf ist override nie gesetzt → Verhalten unverändert.
_KI_SENT_TLS = threading.local()
_KI_SENT_KEIN_OVERRIDE = object()


def _sec_note_error(acct: dict, ticker: str, resp=None, exc=None) -> str:
    """EDGAR Fix (a), Easy-Entscheid 17./18.11.2026: Fehlergrund eines
    fehlgeschlagenen SEC-Abrufs festhalten statt nur auf ``debug`` zu loggen
    (Ausfall 16./17.11.2026 — HTTP 400 „Invalid count“ war im Workflow-Log
    unsichtbar). Merkt den ERSTEN Grund je Lauf im Provider-Akkumulator
    (first-fail-wins wie ``provider_acct_record``), damit er in
    ``provider_health.jsonl`` als ``error`` und damit im Digest erscheint.
    Liefert den Text (für das Log)."""
    if resp is not None:
        body = " ".join((getattr(resp, "text", "") or "").split())
        # Der Text landet im öffentlichen provider_health.jsonl/Digest: einen
        # gespiegelten User-Agent und adressartige Angaben vorher entfernen
        # (Guardian #748).
        _ua = (SEC_HEADERS or {}).get("User-Agent") or ""
        if _ua:
            body = body.replace(_ua, "[User-Agent]")
        body = re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "[Adresse]", body)[:100]
        msg = f"HTTP {getattr(resp, 'status_code', '?')}" + (f": {body}" if body else "")
    elif exc is not None:
        msg = f"{type(exc).__name__}: {str(exc)[:100]}"
    else:
        msg = "unbekannter Fehler"
    if not acct.get("last_error_repr"):
        acct["last_error_repr"] = f"{msg} (erster Fehler: {ticker})"
    return msg


# ── EDGAR Fix (b) (Easy-Entscheid 22.11.2026): Abruf per CIK ──────────────
# 8-K und Form 4 kommen aus EINEM Abruf je Ticker (data.sec.gov/submissions)
# statt aus zwei browse-edgar-Abrufen per Ticker (die VEEA/MPT nicht auflösten).
# Die SEC-Tickerliste (company_tickers.json) wird EINMAL je Lauf geholt. Ein
# Fehlschlag wird je Lauf gemerkt (kein Retry). Titel/Präfix/Fenster bilden die
# alte Quelle exakt nach (sec_meldungen.py) → KI-Score unverändert (Freeze).
import material_8k as _m8k          # noqa: E402  (build_cik_index/resolve_cik)
import sec_meldungen as _secm       # noqa: E402

_SEC_COMPANY_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
_SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
_SEC_LOCK = threading.Lock()
_SEC_STATE: dict = {"cik_index": None, "cik_error": None, "subs": {}, "raw": []}


def _sec_reset() -> None:
    with _SEC_LOCK:
        _SEC_STATE["cik_index"] = None
        _SEC_STATE["cik_error"] = None
        _SEC_STATE["subs"] = {}
        _SEC_STATE["raw"] = []


def _sec_get(url: str):
    """Ein GET mit dem SEC-User-Agent. (resp, None) oder (None, exc)."""
    try:
        return requests.get(url, headers={**SEC_HEADERS, "Accept": "application/json"},
                            timeout=12), None
    except Exception as exc:  # noqa: BLE001
        return None, exc


def _sec_cik_index():
    """(index, fehlergrund). Einmal je Lauf; Fehlschlag wird gemerkt."""
    with _SEC_LOCK:
        if _SEC_STATE["cik_index"] is not None or _SEC_STATE["cik_error"] is not None:
            return _SEC_STATE["cik_index"], _SEC_STATE["cik_error"]
        resp, exc = _sec_get(_SEC_COMPANY_TICKERS_URL)
        if resp is None:
            _SEC_STATE["cik_error"] = ("Tickerliste", None, exc)
        elif resp.status_code != 200:
            _SEC_STATE["cik_error"] = ("Tickerliste", resp, None)
        else:
            try:
                _SEC_STATE["cik_index"] = _m8k.build_cik_index(resp.json())
            except Exception as e:  # noqa: BLE001
                _SEC_STATE["cik_error"] = ("Tickerliste", None, e)
        return _SEC_STATE["cik_index"], _SEC_STATE["cik_error"]


def _sec_submissions(ticker: str):
    """(submissions-json, cik, fehler) — EIN Abruf je Ticker und Lauf, geteilt
    von fetch_sec_8k und fetch_sec_form4. ``fehler`` = (art, resp, exc) oder
    (art, None, None) mit Text in art."""
    with _SEC_LOCK:
        hit = _SEC_STATE["subs"].get(ticker)
    if hit is not None:
        return hit
    idx, err = _sec_cik_index()
    if idx is None:
        res = (None, None, err)
    else:
        cik = _m8k.resolve_cik(ticker, idx)
        if cik is None:
            res = (None, None, ("keine eindeutige CIK in der SEC-Tickerliste", None, None))
        else:
            time.sleep(0.5)
            resp, exc = _sec_get(_SEC_SUBMISSIONS_URL.format(cik=cik))
            if resp is None:
                res = (None, cik, ("Meldungsliste", None, exc))
            elif resp.status_code != 200:
                res = (None, cik, ("Meldungsliste", resp, None))
            else:
                try:
                    res = (resp.json(), cik, None)
                except Exception as e:  # noqa: BLE001
                    res = (None, cik, ("Meldungsliste", None, e))
    with _SEC_LOCK:
        _SEC_STATE["subs"][ticker] = res
    return res


def _sec_note_fail(acct: dict, ticker: str, err) -> str:
    """Lesbarer Grund für „unbekannt“ (None) in den Provider-Akkumulator."""
    art, resp, exc = err if err else ("unbekannt", None, None)
    if resp is not None or exc is not None:
        # Text über denselben Bereiniger wie Fix (a) (User-Agent/Adressen raus)
        msg = f"{art}: {_sec_note_error({}, ticker, resp=resp, exc=exc)}"
    else:
        msg = art
    if not acct.get("last_error_repr"):
        acct["last_error_repr"] = f"{msg} (erster Fehler: {ticker})"
    return msg


def _sec_keep_raw(ticker: str, cik: str | None, filings: list) -> None:
    if not filings or not cik:
        return
    recs = _secm.raw_records(ticker, cik, filings, now_utc=datetime.now(timezone.utc))
    with _SEC_LOCK:
        _SEC_STATE["raw"].extend(recs)


def _sec_flush_raw(path: str = _secm.RAW_FILE) -> int:
    """Rohdaten des Laufs nach sec_meldungen.jsonl (Haupt-Thread, fail-soft)."""
    with _SEC_LOCK:
        recs = list(_SEC_STATE["raw"])
    try:
        return _secm.append_raw(recs, path)
    except Exception as exc:  # noqa: BLE001
        log.warning("sec_meldungen: Schreiben fehlgeschlagen (fail-soft): %s", exc)
        return 0


def _reset_tier3_accumulators() -> None:
    _sec_reset()
    for acct in (_STOCKTWITS_ACCT, _UOA_ACCT, _NEWS_RSS_ACCT,
                 _EDGAR_8K_ACCT, _EDGAR_FORM4_ACCT, _EDGAR_13D_G_ACCT):
        health_check.provider_acct_reset(acct)
    for _k in _KI_SENTIMENT_ERROR_COUNTS:
        _KI_SENTIMENT_ERROR_COUNTS[_k] = 0
    _KI_SENTIMENT_CALLS.update({"versuche": 0, "erfolg": 0, "rohantwort_geloggt": False})
    _coverage_acct_reset()


# Generischer Daten-Abdeckungs-Wächter (21.10.2026) — Akkumulator für die
# 3 ki_agent.py-Quellen aus der Inventur (``open_items.json``
# "datenquellen-coverage-inventur"): reddit_mentions (fetch_reddit_mentions),
# fda_calendar (fetch_fda_calendar), openinsider (fetch_openinsider).
# "erwartet" wird am jeweiligen Call-Site erhöht (1 je Aufruf), "fehler"
# NUR bei einem ECHTEN Provider-/Netzwerk-Fehler (NICHT bei legitim leeren
# Ergebnissen — kein Reddit-Mention, kein PDUFA-Treffer im RSS, kein
# Insider-Kauf ist jeweils ein legitimes Nicht-Ergebnis). Reiner
# Side-Effect-Zähler — KEINE Änderung an Rückgabewerten/Verhalten
# (Test-Beleg: scripts/mock_test_coverage_watchdog.py). Geteiltes Schema/
# Persistenz mit generate_report.py via ``health_check.persist_coverage_
# row`` — EINE gemeinsame ``coverage_history.jsonl``.
#
# "n_mit_daten" (Folge-PR 22.10.2026, Stiller-Leer-Ausfall-Lücke): zählt AM
# CALL-SITE, wie viele Calls tatsächlich NICHT-leere Daten lieferten —
# unabhängig davon, ob die Leere "legitim" war oder ein stiller Schluck-
# Pfad (z. B. Reddit liefert HTTP 200 mit einer Rate-Limit-Fehler-JSON statt
# echter Suchergebnisse — ``.get("data",{}).get("children",[])`` liefert
# dann ``[]`` OHNE Exception, identisch zu "genuin 0 Mentions"). Reine
# BEOBACHTUNG des bereits berechneten Rückgabewerts — KEINE Änderung an
# Rückgabewerten/Anfragezahl.
_COVERAGE_ACCT: dict = {
    q: {"n_erwartet": 0, "n_fehler": 0, "n_mit_daten": 0, "error_counts": {}}
    for q in ("reddit_mentions", "fda_calendar", "openinsider")
}


def _coverage_acct_reset() -> None:
    for q in _COVERAGE_ACCT:
        _COVERAGE_ACCT[q]["n_erwartet"] = 0
        _COVERAGE_ACCT[q]["n_fehler"] = 0
        _COVERAGE_ACCT[q]["n_mit_daten"] = 0
        _COVERAGE_ACCT[q]["error_counts"] = {}


def _coverage_record_error(quelle: str, exc: BaseException) -> None:
    acct = _COVERAGE_ACCT[quelle]
    acct["n_fehler"] += 1
    _exc_name = type(exc).__name__
    acct["error_counts"][_exc_name] = acct["error_counts"].get(_exc_name, 0) + 1


def _unpack_or_default(result, default):
    """Default-Unpack-Helper für Tier-3-Fetcher (16.05.2026).

    Nach success_check-Recalibration returnen die Fetcher None bei
    echtem Provider-Fehler. Caller braucht aber den vorherigen Tuple-
    bzw. Dict-Default, damit nachgelagerte Pipeline-Schritte stabil
    bleiben. Einzeiler-Pattern statt verstreuter if-Blöcke.
    """
    return result if result is not None else default


# ── Signale laden/speichern ───────────────────────────────────────────────────

def load_signals() -> dict:
    if SIGNALS_FILE.exists():
        try:
            return json.loads(SIGNALS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"updated": None, "run_info": {}, "signals": {}}


def _sanitize_for_json(obj):
    """NaN/Infinity-Floats rekursiv durch None ersetzen — browser-safe JSON.

    Gleiche Implementierung wie generate_report._sanitize_for_json. Inline
    statt Cross-Modul-Import, damit ki_agent keine neue Abhängigkeit zu
    generate_report bekommt. Bei Schema-Änderung beide Stellen synchron
    halten.
    """
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    if isinstance(obj, dict):
        return {k: _sanitize_for_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_for_json(v) for v in obj]
    return obj


def save_signals(signals: dict) -> None:
    SIGNALS_FILE.write_text(
        json.dumps(signals, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    # Kombinierte app_data.json aktualisieren — Browser-PWA kann dann mit einem
    # einzigen fetch('app_data.json') beide Datensätze laden.
    try:
        if not GENERATE_APP_DATA_JSON:
            return
    except NameError:
        # Falls Flag nicht importiert — still skip
        return
    try:
        score_history_path = Path("score_history.json")
        if score_history_path.exists():
            score_history = json.loads(score_history_path.read_text(encoding="utf-8"))
        else:
            score_history = {}
    except (OSError, json.JSONDecodeError):
        score_history = {}

    # Read-modify-write: vom Daily-Report geschriebene Felder (monster_scores,
    # setup_scores, gap_states, watchlist_cards, fx_usd_eur) durchreichen —
    # der KI-Agent besitzt nur score_history, agent_signals, generated_at und
    # vix_current. Ohne diese Preservation würde der Alert-Pfad nach dem
    # ersten Stundentick keine Monster-/Setup-Scores, Gap-States oder FX-Rate
    # mehr finden und Anomalie-Trigger / Chat-Format still scheitern.
    existing: dict = {}
    try:
        path = Path("app_data.json")
        if path.exists():
            existing = json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, json.JSONDecodeError):
        existing = {}
    payload = {
        **existing,
        "score_history": score_history,
        "agent_signals": signals,
        "generated_at":  datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    # vix_current nur überschreiben wenn dieser Run einen erfolgreichen
    # Fetch hatte — sonst bleibt der vorige Wert via existing erhalten.
    if _VIX_CURRENT is not None:
        payload["vix_current"] = _VIX_CURRENT
    # Browser-strict-JSON: NaN/Infinity → None (siehe Hinweis in
    # generate_report._sanitize_for_json — gleiche Inline-Implementierung,
    # damit ki_agent.py keinen neuen Import von generate_report braucht).
    payload = _sanitize_for_json(payload)
    Path("app_data.json").write_text(
        json.dumps(payload, separators=(",", ":"), allow_nan=False),
        encoding="utf-8",
    )


# ── Backtest-History: return_3d/5d/10d nachführen ────────────────────────────

def _trading_days_elapsed(entry_date_str: str, today: datetime.date = None) -> int:
    """Zählt Mo–Fr-Tage strikt NACH dem Entry-Datum bis heute (inklusive).
    Feiertage werden vereinfacht ignoriert — Wochenenden reichen für eine
    robuste Heuristik (3/5/10 Tage vs. ggf. 4/6/12 bei Feiertagen ist OK).
    """
    try:
        start = datetime.strptime(entry_date_str, "%d.%m.%Y").date()
    except ValueError:
        return -1
    today = today or datetime.now(timezone.utc).date()
    n = 0
    d = start
    while d < today:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return n


def update_backtest_returns(now_utc: datetime | None = None) -> None:
    """Füllt T+0 und T+1 Return-Felder sobald genug Handelstage vergangen sind.

    NUR ENDGÜLTIGE SCHLUSSKURSE (Fix 03.11.2026, verschärft 12.11.2026): eine
    Tageszeile wird nur gelesen, wenn ihr Datum ``<=``
    ``trading_date.last_settled_close_date(now)`` ist — Folgetag ab 07:00 ET
    (vorher 16:20 ET am Zieltag; dort stand teils noch ein vorläufiger Close,
    open_item rendite-forward-abendzeile-nicht-final). Fehlt die Zeile oder
    ist sie noch nicht final, bleibt das Feld leer (None) und der nächste
    Lauf versucht es erneut. Vorher wurde der laufende Intraday-Kurs von T+N
    als „Schlusskurs" gespeichert und nie überschrieben. Unvollständige
    Zeilen (Close NaN) fallen wie bisher über ``dropna()`` heraus.
    ``_trading_days_elapsed`` bleibt unverändert (nur Vorfilter, welche
    Einträge überhaupt geprüft werden); entschieden wird über die Zeile.
    ``now_utc`` injizierbar (Tests); ``None`` = jetzt.

    Für jeden daily-Eintrag werden bei jedem Aufruf nachgetragen:
      • ``entry_price_t1``             — Close am nächsten Handelstag
      • ``return_{win}d`` (T+0)        — Close[entry + win] / Close[entry]
                                         (beide aus demselben auto_adjust-
                                         Download → split-konsistent)
      • ``return_{win}d_t1`` (T+1)     — Close[entry + 1 + win] / entry_price_t1

    Holt ~90 Handelstage History pro Ticker und liest die benötigten Close-
    Werte an den konkreten Handelstag-Offsets ab. Idempotent — bereits
    gefüllte Felder werden nicht überschrieben.
    """
    try:
        if not BACKTEST_ENABLED:
            return
    except NameError:
        return
    path = Path(BACKTEST_FILE)
    if not path.exists():
        return
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        log.warning("backtest_history.json ist corrupt — übersprungen")
        return
    if not isinstance(entries, list) or not entries:
        return

    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    today = now.astimezone(timezone.utc).date()
    # Letzter Tag mit ENDGÜLTIGEM Schlusskurs (Fix 12.11.2026: Folgetag ab
    # 07:00 ET, trading_date.last_settled_close_date). Vorher 16:20 ET am
    # Zieltag (last_final_close_date) — dann stand teils noch ein vorläufiger
    # Close in der Tageszeile, und das Feld wird nie überschrieben.
    final_cut = trading_date.last_settled_close_date(now)
    deferred: set = set()   # (ticker, date, feld) zurückgestellt bis endgültig

    def _needs_update(e: dict) -> bool:
        elapsed = _trading_days_elapsed(e.get("date", ""), today)
        if elapsed < 0:
            return False
        if e.get("entry_price_t1") is None and elapsed >= 1:
            return True
        for win in BACKTEST_RETURN_WINDOWS:
            if e.get(f"return_{win}d") is None and elapsed >= win:
                return True
            if e.get(f"return_{win}d_t1") is None and elapsed >= win + 1:
                return True
        return False

    pending = [e for e in entries if _needs_update(e)]
    tickers = sorted({e["ticker"] for e in pending})
    if not tickers:
        return

    log.info("Backtest-Returns: %d Ticker mit fälligen Windows (T+0 oder T+1)",
             len(tickers))
    try:
        hist = yf.download(tickers, period="90d", auto_adjust=True,
                           progress=False, threads=True,
                           group_by="ticker")
    except Exception as exc:
        log.warning("Backtest-Returns yf.download failed: %s", exc)
        return

    def _closes_for(ticker: str):
        try:
            df = hist if len(tickers) == 1 else hist[ticker]
            closes = df["Close"].dropna() if "Close" in df else None
            return closes
        except (KeyError, ValueError, AttributeError):
            return None

    # SPY-Benchmark (18.09.2026): EIN zusätzlicher Fetch pro Aufruf (nicht
    # pro Ticker — SPYs Serie ist für alle fälligen Entries identisch).
    # Fail-soft: schlägt der SPY-Fetch fehl, bleiben nur die neuen
    # return_Nd_vs_spy-Felder None — die bestehenden return_Nd-Felder sind
    # davon unberührt (eigener try/except, kein gemeinsamer Fehlerpfad mit
    # dem Ticker-Fetch oben).
    try:
        spy_hist = yf.download("SPY", period="90d", auto_adjust=True,
                               progress=False, threads=False)
        spy_closes = (spy_hist["Close"].squeeze().dropna()
                     if spy_hist is not None and not spy_hist.empty else None)
    except Exception as exc:
        log.warning("Backtest-Returns SPY-Fetch failed (vs_spy-Felder "
                    "bleiben None, return_Nd unberührt): %s", exc)
        spy_closes = None
    spy_idx_dates = ([ts.date() for ts in spy_closes.index]
                     if spy_closes is not None else [])

    def _spy_close_at(entry_dt, offset: int) -> float | None:
        """Liest SPYs Close am (Entry-Datum + offset Handelstage) — sucht
        entry_dt SEPARAT in SPYs EIGENER Datums-Index-Liste (nicht den
        Ticker-Offset ``ei`` wiederverwenden!). Ein Ticker mit Datenlücke
        (Handelsaussetzung) hat eine andere Index-Länge/-Belegung als SPY —
        ein gemeinsamer Offset würde SPY und Ticker gegeneinander
        verschieben und eine falsche SPY-Rendite liefern."""
        if not spy_idx_dates:
            return None
        ei_spy = next((i for i, d in enumerate(spy_idx_dates) if d == entry_dt), -1)
        if ei_spy < 0:
            return None
        pos = ei_spy + offset
        if 0 <= pos < len(spy_closes) and spy_idx_dates[pos] <= final_cut:
            return float(spy_closes.iloc[pos])
        return None

    n_filled = 0
    for e in pending:
        closes = _closes_for(e["ticker"])
        if closes is None or len(closes) == 0:
            continue
        try:
            entry_dt = datetime.strptime(e.get("date", ""), "%d.%m.%Y").date()
        except ValueError:
            continue
        # Position des Entry-Datums im History-Index finden
        idx_dates = [ts.date() for ts in closes.index]
        ei = next((i for i, d in enumerate(idx_dates) if d == entry_dt), -1)
        if ei < 0:
            continue

        def _close_at(offset: int, field: str | None = None) -> float | None:
            pos = ei + offset
            # Nur endgültige Tageszeilen (siehe Docstring): eine Zeile nach
            # final_cut (laufend oder Abend-vorläufig) zählt als „noch nicht da".
            if 0 <= pos < len(closes) and idx_dates[pos] <= final_cut:
                return float(closes.iloc[pos])
            if field is not None and 0 <= pos < len(closes):
                deferred.add((e["ticker"], e.get("date"), field))
            return None

        # Split-konsistente Return-Basis (Diagnose 01.06.2026): die T+0-
        # Returns wurden früher gegen den GESPEICHERTEN entry_price gerechnet
        # (am Entry-Tag persistierter Adjust-Stand). Liegt ein Split zwischen
        # Entry und T+N, ist dieser Wert in einer ANDEREN Adjust-Epoche als
        # die jetzt frisch geladenen auto_adjust-Closes → Skalensprung →
        # extremes Falsch-Return. Fix: Entry-Basis aus DEMSELBEN Download
        # (_close_at(0) = Close am Entry-Index). ei>=0 ist hier garantiert
        # (Z. 458 continue), daher ist _close_at(0) nie None. Der gespeicherte
        # entry_price bleibt als Feld erhalten (Position-/Display-Konsumenten),
        # wird aber NICHT mehr als Return-Basis genutzt.
        entry_basis = _close_at(0) or 0.0
        close_t1    = _close_at(1, "entry_price_t1" if e.get("entry_price_t1") is None else None)

        if e.get("entry_price_t1") is None and close_t1 is not None:
            e["entry_price_t1"] = round(close_t1, 4)
            n_filled += 1

        for win in BACKTEST_RETURN_WINDOWS:
            k0 = f"return_{win}d"
            if e.get(k0) is None and entry_basis > 0:
                c = _close_at(win, k0)
                if c is not None:
                    e[k0] = round((c / entry_basis - 1) * 100, 2)
                    n_filled += 1
                    # Netto-Geschwisterfeld (12.09.2026, Ausführungskosten-
                    # Haircut) — im selben Zug aus dem frisch berechneten
                    # Brutto-Wert abgeleitet, nie aus einem Platzhalter.
                    e[f"{k0}_net"] = apply_round_trip_haircut(e[k0])
                    log.info("  %s [%s] T+0 %dd-Return: %+.2f%% (netto %+.2f%%)",
                             e["ticker"], e.get("date"), win, e[k0], e[f"{k0}_net"])
                    # SPY-Benchmark-Differenz (18.09.2026): BRUTTO return_Nd
                    # minus SPY-Rendite über dasselbe Entry-Fenster — bewusst
                    # gegen den Brutto-Wert, nicht gegen return_Nd_net. Nur
                    # berechnet, wenn return_Nd HIER frisch gesetzt wird
                    # (kein Backfill bereits gereifter Alt-Records — analog
                    # entry_past_return_5d-Präzedenz).
                    kvs = f"{k0}_vs_spy"
                    spy_c0 = _spy_close_at(entry_dt, 0)
                    spy_cN = _spy_close_at(entry_dt, win)
                    if spy_c0 is not None and spy_c0 > 0 and spy_cN is not None:
                        spy_ret = (spy_cN / spy_c0 - 1) * 100
                        e[kvs] = round(e[k0] - spy_ret, 2)
                        log.info("  %s [%s] T+0 %dd-Return vs. SPY: %+.2f%% "
                                 "(SPY %+.2f%%)",
                                 e["ticker"], e.get("date"), win, e[kvs], spy_ret)
            k1 = f"return_{win}d_t1"
            if (e.get(k1) is None and close_t1 is not None and close_t1 > 0):
                c = _close_at(1 + win, k1)
                if c is not None:
                    e[k1] = round((c / close_t1 - 1) * 100, 2)
                    n_filled += 1
                    log.info("  %s [%s] T+1 %dd-Return: %+.2f%%",
                             e["ticker"], e.get("date"), win, e[k1])

    if deferred:
        print(f"Backtest-Returns: {len(deferred)} Felder zurückgestellt bis "
              f"endgültig (Close bis {final_cut.isoformat()} endgültig)",
              flush=True)
    if n_filled > 0:
        path.write_text(json.dumps(entries, indent=2, ensure_ascii=False),
                        encoding="utf-8")
        print(f"Backtest-Returns aktualisiert: {n_filled} Felder gefüllt",
              flush=True)


def update_exit_shadow_forwards(now_utc: datetime | None = None) -> None:
    """Füllt ``forward_3d/5d/10d`` in ``exit_shadow_log.jsonl``, sobald der
    jeweilige Horizont (Signal-Datum + N Handelstage) erreicht ist. SEPARATE
    Funktion + SEPARATES File — KEIN gemeinsamer State mit
    ``update_backtest_returns``. Read-only auf den Markt (eigener
    ``yf.download``), schreibt NUR das Shadow-Log.

    ★ KONVENTION: ``forward_Nd < 0`` = Kurs FIEL nach dem Exit-Signal = GUTES
    Signal (siehe exit_shadow.py). Settled re-fetchte Closes (auto_adjust=True,
    derselbe Download für Signal-Basis UND Forward) → vintage-/split-immun;
    der geloggte ``signal_price`` wird NICHT als Basis genutzt.

    ⚠ SKALIERUNGS-GARANTIE: nur Records mit unvollständigem ``forward_10d``
    UND fälligem Horizont werden angefasst (``_needs_es_update``); fertige
    Records werden NIE wieder geladen-geprüft. Signal älter als das 90d-Fenster
    ohne gefüllten Horizont → bleibt dauerhaft None (kann nicht mehr gefüllt
    werden) — akzeptiert (nur bei ki_agent-Ausfall > ~80 Handelstage).
    """
    path = Path(exit_shadow.EXIT_SHADOW_LOG)
    if not path.exists():
        return
    records = exit_shadow._load_jsonl(str(path))
    if not records:
        return
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    today = now.astimezone(timezone.utc).date()
    # NUR ENDGÜLTIGE SCHLUSSKURSE (Fix 03.11.2026, verschärft 12.11.2026,
    # gleiche Regel wie update_backtest_returns): eine Tageszeile zählt erst,
    # wenn ihr Datum <= last_settled_close_date(jetzt) ist; sonst bleibt der Horizont leer und
    # der nächste Lauf versucht es erneut (gefüllte Werte werden nie
    # überschrieben — deshalb darf kein Intraday-Kurs hineinrutschen).
    # Fix 12.11.2026: ENDGÜLTIGER Schlusskurs (Folgetag ab 07:00 ET,
    # trading_date.last_settled_close_date) statt 16:20 ET am Zieltag.
    final_cut = trading_date.last_settled_close_date(now)

    def _needs_es_update(r: dict) -> bool:
        if exit_shadow.is_record_complete(r):
            return False
        elapsed = _trading_days_elapsed(r.get("date", ""), today)
        return elapsed >= exit_shadow._FORWARD_HORIZONS[0]

    pending = [r for r in records if _needs_es_update(r)]
    tickers = sorted({r["ticker"] for r in pending if r.get("ticker")})
    if not tickers:
        return
    log.info("Exit-Shadow-Forwards: %d Records mit fälligem Horizont", len(pending))
    try:
        hist = yf.download(tickers, period="90d", auto_adjust=True,
                           progress=False, threads=True, group_by="ticker")
    except Exception as exc:
        log.warning("Exit-Shadow-Forwards yf.download failed: %s", exc)
        return

    def _closes_for(ticker: str):
        try:
            df = hist if len(tickers) == 1 else hist[ticker]
            return df["Close"].dropna() if "Close" in df else None
        except (KeyError, ValueError, AttributeError):
            return None

    n_filled = 0
    n_deferred = 0
    for r in pending:
        closes = _closes_for(r["ticker"])
        if closes is None or len(closes) == 0:
            continue
        try:
            sig_dt = datetime.strptime(r.get("date", ""), "%d.%m.%Y").date()
        except (ValueError, TypeError):
            continue
        idx_dates = [ts.date() for ts in closes.index]
        sig_idx = next((i for i, d in enumerate(idx_dates) if d == sig_dt), -1)
        # Anzahl finaler Zeilen (Index aufsteigend): alles ab der ersten
        # nicht-finalen Zeile gilt als „noch nicht da".
        n_final = next((i for i, d in enumerate(idx_dates) if d > final_cut), len(idx_dates))
        if sig_idx >= n_final:
            continue
        to_fill = exit_shadow.forward_fields_to_fill(r, sig_idx, n_final)
        # Zurückgestellt: Horizont-Zeile schon da, aber noch nicht endgültig.
        n_deferred += len(exit_shadow.forward_fields_to_fill(r, sig_idx, len(idx_dates))) - len(to_fill)
        if not to_fill:
            continue
        sig_close = float(closes.iloc[sig_idx])
        for field, fwd_idx in to_fill.items():
            val = exit_shadow.compute_forward_return(
                sig_close, float(closes.iloc[fwd_idx]))
            if val is not None:
                r[field] = val
                n_filled += 1

    if n_deferred:
        print(f"Exit-Shadow-Forwards: {n_deferred} Felder zurückgestellt bis "
              f"endgültig (Close bis {final_cut.isoformat()} endgültig)",
              flush=True)
    if n_filled > 0:
        try:
            with open(path, "w", encoding="utf-8") as fh:
                for rec in records:
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            print(f"Exit-Shadow-Forwards aktualisiert: {n_filled} Felder gefüllt",
                  flush=True)
        except OSError as exc:
            log.warning("Exit-Shadow-Forwards Schreibfehler: %s", exc)


# ── Datenquelle 1: yfinance ───────────────────────────────────────────────────

def fetch_yfinance(tickers: list[str]) -> dict[str, dict]:
    """Batch-Download für alle Ticker. Gibt Dict ticker→Daten zurück.

    Schritt 1: 1-Monats-Tagesbalken (~21 Trading-Tage) für zwei parallele
               RVOL-Berechnungen:
                 - rvol_4d  = today_vol / Mittel(4 Vortage)
                   misst kurzfristigen Trend-Bruch; alle Anomaly-Schwellen
                   in ki_agent (TRIGGER_RVOL_*, RVOL_HIGH/EXTREME, ANOMALY_RVOL_*,
                   COMBO_RVOL_MIN) sind hierauf kalibriert.
                 - rvol_20d = today_vol / Mittel(~20 Vortage)
                   misst Langzeit-Baseline-Anomalie; additiv geloggt für
                   Vergleich mit generate_report.py:_hist_stats (gleiche
                   Definition) und für Score-Inflation-Empirik (PR-α/β/γ).
               Plus letzter regulärer Close und Intraday-Spanne.
    Schritt 2 (wenn USE_PREPOST_DATA): 1-Minuten-Bars mit prepost=True für
               aktuellen Kurs auch in Pre-Market / After-Hours.
               chg_pct wird gegen den letzten regulären Close berechnet.

    Hinweis: Beide RVOL-Größen sind bewusst beibehalten. Vereinheitlichung
    auf eine einzige Formel würde Information vernichten (siehe
    CLAUDE.md-Sektion „RVOL-Definitionen", 16.05.2026).
    """
    if not tickers:
        return {}
    results: dict[str, dict] = {}

    # ── Schritt 1: Tagesbalken (reguläre Session, 1 Monat ≈ 21 Tage) ───────
    try:
        hist  = yf.download(
            tickers, period="1mo", auto_adjust=True,
            threads=True, progress=False,
            group_by="ticker",
        )
        multi = len(tickers) > 1
        for t in tickers:
            try:
                df = hist[t] if multi else hist
                if df is None or df.empty or len(df) < 2:
                    continue
                df = df.dropna(subset=["Close", "Volume"])
                cur_vol        = float(df["Volume"].iloc[-1])
                prior_vols     = df["Volume"].iloc[:-1]
                # 4d-Mittel (Anomaly-Trigger-Basis, kalibriert)
                last4          = prior_vols.iloc[-4:] if len(prior_vols) >= 4 else prior_vols
                avg_vol_4d     = float(last4.mean()) if not last4.empty else 0.0
                rvol_4d        = round(cur_vol / avg_vol_4d, 2) if avg_vol_4d > 0 else 0.0
                # 20d-Mittel (additiv, ≥15 prior days für Aussagekraft)
                if len(prior_vols) >= 15:
                    avg_vol_20d = float(prior_vols.mean())
                    rvol_20d    = round(cur_vol / avg_vol_20d, 2) if avg_vol_20d > 0 else None
                else:
                    rvol_20d    = None
                last_reg_close = float(df["Close"].iloc[-1])
                prev_close     = float(df["Close"].iloc[-2])
                high_          = float(df["High"].iloc[-1])
                low_           = float(df["Low"].iloc[-1])
                open_          = float(df["Open"].iloc[-1])
                intraday       = round((high_ - low_) / open_ * 100, 2) if open_ > 0 else 0.0
                chg_pct        = (
                    round((last_reg_close - prev_close) / prev_close * 100, 2)
                    if prev_close > 0 else 0.0
                )
                results[t] = {
                    "price":          round(last_reg_close, 2),
                    "last_reg_close": round(last_reg_close, 2),
                    "chg_pct":        chg_pct,
                    "rvol_4d":        rvol_4d,
                    "rvol_20d":       rvol_20d,
                    "intraday":       intraday,
                }
            except Exception as exc:
                log.debug("yfinance daily slice %s: %s", t, exc)
    except Exception as exc:
        log.warning("yfinance Tagesbalken Fehler: %s", exc)

    # ── Schritt 2: fast_info.last_price → aktueller Kurs inkl. Pre/Post-Market ─
    # Zuverlässiger als 1m-Bars: liefert den letzten verfügbaren Kurs auch
    # außerhalb der regulären Handelszeiten (After-Hours / Pre-Market).
    # Nach Börsenschluss kann last_price None/0 sein → Fallback auf
    # regularMarketChangePercent aus fast_info, sonst stiller 0.0%-Fallback.
    if USE_PREPOST_DATA:
        for t in tickers:
            try:
                fi = yf.Ticker(t).fast_info
            except Exception as exc:
                log.debug("fast_info %s: %s", t, exc)
                continue
            try:
                current_price = fi.last_price
            except Exception:
                current_price = None
            if current_price and current_price > 0:
                base = results.get(t, {}).get("last_reg_close")
                if base and base > 0:
                    chg_pct = round((current_price - base) / base * 100, 2)
                else:
                    chg_pct = results.get(t, {}).get("chg_pct", 0.0)
                if t in results:
                    results[t]["price"]   = round(current_price, 2)
                    results[t]["chg_pct"] = chg_pct
                else:
                    results[t] = {
                        "price":          round(current_price, 2),
                        "last_reg_close": round(current_price, 2),
                        "chg_pct":        chg_pct,
                        "rvol_4d":        0.0,
                        "rvol_20d":       None,
                        "intraday":       0.0,
                    }
                log.debug("fast_info %s: last_price=%.2f chg=%.1f%%",
                          t, current_price, chg_pct)
                continue
            # Kein Live-Kurs → Fallback auf regularMarketChangePercent.
            reg_chg = None
            for attr in ("regular_market_change_percent",
                         "regularMarketChangePercent"):
                try:
                    v = getattr(fi, attr, None)
                    if v is not None:
                        reg_chg = float(v)
                        break
                except Exception:
                    continue
            if t not in results:
                results[t] = {
                    "price":          0.0,
                    "last_reg_close": 0.0,
                    "chg_pct":        round(reg_chg, 2) if reg_chg is not None else 0.0,
                    "rvol_4d":        0.0,
                    "rvol_20d":       None,
                    "intraday":       0.0,
                }
            elif reg_chg is not None and not results[t].get("chg_pct"):
                results[t]["chg_pct"] = round(reg_chg, 2)

    return results


# ── Datenquelle 2: Yahoo Finance News RSS ─────────────────────────────────────

def fetch_yahoo_news(ticker: str) -> list[str]:
    """Gibt bis zu 5 Schlagzeilen aus dem Yahoo Finance RSS-Feed zurück."""
    url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}"
    try:
        resp = requests.get(url, headers=HTTP_HEADERS, timeout=10)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        titles = []
        for item in root.iter("item"):
            title = item.findtext("title") or ""
            if title:
                titles.append(title)
            if len(titles) >= 5:
                break
        return titles
    except Exception as exc:
        log.debug("Yahoo RSS %s: %s", ticker, exc)
        return []


# ── Datenquelle 3: Reddit öffentliche JSON-API ────────────────────────────────

def fetch_reddit_mentions(ticker: str) -> dict:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=REDDIT_LOOKBACK_H)
    total_posts  = 0
    pos_score    = 0
    neg_score    = 0
    # Coverage-Watchdog (21.10.2026): reiner Side-Effect-Flag — zählt NUR
    # EINMAL pro Ticker-Aufruf als "fehler" (nicht pro Subreddit), auch wenn
    # mehrere Subs fehlschlagen. Der 403-Block-Pfad (echter Provider-
    # Outage-Hinweis) zählt ebenfalls als Fehler, NICHT als legitim-leer.
    _reddit_fail_exc: BaseException | None = None

    for sub in REDDIT_SUBS:
        url = (
            f"https://old.reddit.com/r/{sub}/search.json"
            f"?q={ticker}&sort=new&restrict_sr=1&limit=25&t=day"
        )
        try:
            resp = requests.get(url, headers=REDDIT_HEADERS, timeout=12)
            if resp.status_code == 403:
                log.info("Reddit: geblockt — Score 0.")
                _coverage_record_error("reddit_mentions", RuntimeError("blocked_403"))
                return {"count": 0, "sentiment": 0.0, "blocked": True}
            resp.raise_for_status()
            posts = resp.json().get("data", {}).get("children", [])
            for post in posts:
                d = post.get("data", {})
                created = d.get("created_utc", 0)
                if datetime.fromtimestamp(created, tz=timezone.utc) < cutoff:
                    continue
                text = (
                    (d.get("title") or "") + " " + (d.get("selftext") or "")
                ).lower()
                if ticker.lower() not in text and ticker.split(".")[0].lower() not in text:
                    continue
                total_posts += 1
                words = re.findall(r"\w+", text)
                pos_score += sum(1 for w in words if w in REDDIT_POSITIVE)
                neg_score += sum(1 for w in words if w in REDDIT_NEGATIVE)
            time.sleep(0.5)
        except Exception as exc:
            if _reddit_fail_exc is None:
                _reddit_fail_exc = exc

    if _reddit_fail_exc is not None:
        _coverage_record_error("reddit_mentions", _reddit_fail_exc)

    sentiment = 0.0
    if total_posts > 0:
        total_kw = pos_score + neg_score
        sentiment = round((pos_score - neg_score) / total_kw, 3) if total_kw > 0 else 0.0

    return {"count": total_posts, "sentiment": sentiment}


# ── Datenquelle 4: SEC EDGAR RSS ─────────────────────────────────────────────

def fetch_sec_8k(ticker: str) -> tuple[bool, str, datetime | None] | None:
    """Returns (has_recent_8k, title_of_8k, filing_dt) ODER None bei
    echtem Provider-Fehler bzw. unbekannter CIK („unbekannt“, Grund im
    Provider-Akkumulator).

    filing_dt ist der UTC-Zeitstempel der Annahme — wird für den
    Earnings-Sofort-Alert (Fix 3) genutzt um die 2h-Aktualität zu prüfen.

    Quelle seit EDGAR Fix (b) (22.11.2026): data.sec.gov/submissions per CIK
    (``_sec_submissions``, ein Abruf je Ticker, geteilt mit Form 4). Auswahl
    und Titel bilden die frühere Atom-Quelle exakt nach (Präfix „8-K“, 24 h
    nach Annahmezeit, Titel „8-K  - Current report“) → identische Punkte in
    ``compute_signal``. Rohdaten des Fensters → sec_meldungen.jsonl (kein
    Score-Leser).

    Return-Semantik (16.05.2026, Tier-3-success_check-Recalibration):
      * (True, title, dt)    — Meldung im 24h-Fenster.
      * (False, "", None)    — Abruf erfolgreich, keine Meldung (LEGITIM).
      * None                 — Provider-Fehler oder keine CIK (unbekannt).
    """
    sub, cik, err = _sec_submissions(ticker)
    if sub is None:
        log.debug("EDGAR 8-K %s: %s", ticker, _sec_note_fail(_EDGAR_8K_ACCT, ticker, err))
        return None
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    try:
        filings = _secm.filings_in_window(sub, prefix="8-K", cutoff_utc=cutoff)
    except Exception as exc:  # noqa: BLE001
        log.debug("EDGAR 8-K %s: %s", ticker, _sec_note_error(_EDGAR_8K_ACCT, ticker, exc=exc))
        return None
    _sec_keep_raw(ticker, cik, filings)
    if filings:
        f = filings[0]
        return True, _secm.title_for(f["form"]), f["_dt"]
    return False, "", None  # legitim: Abruf OK, keine 8-K im Fenster


# ── Datenquellen 5/8/9/10/11: Generischer RSS-Fetcher ────────────────────────

def fetch_rss_news(url: str, ticker: str, max_results: int = 5) -> list[str]:
    """Generisch: lädt RSS-Feed und gibt bis zu max_results Titel zurück.

    `url` darf {ticker} / {TICKER} als Platzhalter enthalten; Template-Parameter
    werden via str.format ersetzt. Bei Fehlern wird eine leere Liste zurückgegeben.
    """
    try:
        resp = requests.get(
            url.format(ticker=ticker, TICKER=ticker.upper()),
            headers=HTTP_HEADERS, timeout=5,
        )
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        return [
            (item.findtext("title") or "")
            for item in list(root.iter("item"))[:max_results]
        ]
    except Exception:
        return []


# ── Datenquelle 6: Earnings-Datum via yfinance ───────────────────────────────

def fetch_earnings_date(ticker: str) -> tuple[int | None, str | None]:
    """Gibt (Tage_bis_Earnings, Datum_String_DE) zurück oder (None, None)."""
    try:
        cal = yf.Ticker(ticker).calendar
        if cal is None:
            return None, None
        # Neuere yfinance: DataFrame mit Dates als Spalten oder als dict
        dates: list = []
        if isinstance(cal, pd.DataFrame) and not cal.empty:
            # Spalten sind Timestamps/Dates — nimm alle als Kandidaten
            dates = list(cal.columns)
        elif isinstance(cal, dict):
            raw = cal.get("Earnings Date") or cal.get("earningsDate") or []
            if not isinstance(raw, list):
                raw = [raw]
            dates = raw
        today = datetime.now(EASTERN).date()
        for d in dates:
            try:
                edate = pd.Timestamp(d).date()
                days = (edate - today).days
                if days >= 0:
                    return days, edate.strftime("%d.%m.%Y")
            except Exception:
                continue
    except Exception as exc:
        log.debug("Earnings-Datum %s: %s", ticker, exc)
    return None, None


# ── Datenquelle 7: FDA Press Release RSS ─────────────────────────────────────

_FDA_RSS      = "https://www.fda.gov/about-fda/contact-fda/stay-informed/rss-feeds/press-releases/rss.xml"
_PDUFA_KW     = {"pdufa", "approv", "nda", "bla"}
_TICKER_PAT   = re.compile(r'\b([A-Z]{2,6})\b')
_SKIP_WORDS   = {
    "FDA", "NDA", "BLA", "IND", "USA", "NEW", "THE", "FOR", "AND",
    "WITH", "DRUG", "NOT", "ITS", "HAS", "ARE", "CAN", "MAY",
}


def fetch_fda_calendar() -> dict[str, str]:
    """Gibt {TICKER: 'YYYY-MM-DD'} aus dem FDA Press Release RSS zurück.

    Sucht nach Einträgen der letzten 30 Tage, die PDUFA/Approval-Keywords
    im Titel enthalten, und extrahiert Ticker-ähnliche Symbole.
    Gibt leeres Dict zurück falls RSS nicht erreichbar.
    """
    from email.utils import parsedate_to_datetime

    try:
        resp = requests.get(_FDA_RSS, headers=HTTP_HEADERS, timeout=15)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        results: dict[str, str] = {}
        today = datetime.now(timezone.utc).date()
        cutoff = today - timedelta(days=30)

        for item in root.iter("item"):
            title = (item.findtext("title") or "").strip()
            pub_date_str = (item.findtext("pubDate") or "").strip()

            if not any(kw in title.lower() for kw in _PDUFA_KW):
                continue

            try:
                pub_date = parsedate_to_datetime(pub_date_str).date()
            except Exception:
                pub_date = today

            if pub_date < cutoff:
                continue

            for m in _TICKER_PAT.finditer(title):
                sym = m.group(1)
                if sym not in _SKIP_WORDS:
                    results[sym] = pub_date.isoformat()

        log.info("FDA Press Release RSS: %d PDUFA-relevante Einträge geparst.", len(results))
        return results
    except Exception as exc:
        _coverage_record_error("fda_calendar", exc)
        log.info("FDA RSS nicht erreichbar: %s", exc)
        pass
        return {}


# ── Datenquelle 8: OpenInsider RSS ───────────────────────────────────────────

def fetch_openinsider(ticker: str) -> dict:
    """Sucht Insider-Käufe via OpenInsider RSS (letzte INSIDER_LOOKBACK_DAYS Tage).

    Returns {'count': int, 'csuite': bool}.
    Nur für US-Ticker sinnvoll.
    """
    from email.utils import parsedate_to_datetime

    base = ticker.split(".")[0]
    url = f"https://openinsider.com/rss?s={base}"
    cutoff = datetime.now(timezone.utc) - timedelta(days=INSIDER_LOOKBACK_DAYS)
    CSUITE_TITLES = {"ceo", "cfo", "coo", "president", "chairman", "chief"}

    try:
        resp = requests.get(url, headers=HTTP_HEADERS, timeout=10)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        count = 0
        csuite = False

        for item in root.iter("item"):
            title = (item.findtext("title") or "").strip().lower()
            desc  = (item.findtext("description") or "").strip().lower()
            combined = title + " " + desc

            # Date check via pubDate
            pub_str = (item.findtext("pubDate") or "").strip()
            if pub_str:
                try:
                    pub_date = parsedate_to_datetime(pub_str)
                    if pub_date.tzinfo is None:
                        pub_date = pub_date.replace(tzinfo=timezone.utc)
                    if pub_date < cutoff:
                        continue
                except Exception:
                    pass

            # Must indicate a purchase; skip pure sales
            is_purchase = "purchase" in combined or " buy " in combined
            is_sale     = "sale" in combined and "purchase" not in combined
            if not is_purchase or is_sale:
                continue

            count += 1
            if any(t in combined for t in CSUITE_TITLES):
                csuite = True

        return {"count": count, "csuite": csuite}
    except Exception as exc:
        _coverage_record_error("openinsider", exc)
        return {"count": 0, "csuite": False}


# ── Datenquelle 9: FINRA Daily Short Sale Volume ─────────────────────────────

_FINRA_SSR_CACHE: dict[str, dict[str, float]] = {}


def _finra_parse_file(url: str, base_symbols: set[str]) -> dict[str, dict[str, int]]:
    """Lädt eine einzelne FINRA-CDN-Datei und parsed sie in {sym: {sv, tv}}.

    Bei HTTP-Fehlern oder nicht-parsebarem Inhalt → leeres Dict (kein Raise).
    Header wird per Substring-Match erkannt (robust gegen Spalten-Umordnung);
    Fallback auf fixe Indizes (1, 2, 4) wenn Header nicht interpretierbar.
    """
    filename = url.rsplit("/", 1)[-1]
    partial: dict[str, dict[str, int]] = {}
    try:
        resp = requests.get(url, headers=HTTP_HEADERS, timeout=15)
        if resp.status_code == 404:
            return partial
        resp.raise_for_status()
    except Exception as exc:  # noqa: BLE001
        log.debug("FINRA %s: %s", filename, exc)
        return partial

    lines = resp.text.splitlines()
    if not lines:
        return partial
    header = [h.strip().lower() for h in lines[0].split("|")]
    try:
        sym_idx = next(i for i, h in enumerate(header)
                       if "symbol" in h or "ticker" in h)
        sv_idx  = next(i for i, h in enumerate(header)
                       if "shortvol" in h.replace(" ", "") and "exempt" not in h)
        tv_idx  = next(i for i, h in enumerate(header)
                       if "totalvol" in h.replace(" ", ""))
    except StopIteration:
        # Fixes CDN column order fallback (Date|Symbol|ShortVol|Exempt|TotalVol|Market)
        sym_idx, sv_idx, tv_idx = 1, 2, 4

    for line in lines[1:]:
        parts = line.split("|")
        if len(parts) <= max(sym_idx, sv_idx, tv_idx):
            continue
        sym = parts[sym_idx].strip().upper()
        if sym not in base_symbols:
            continue
        try:
            sv = int(parts[sv_idx].strip().replace(",", ""))
        except ValueError:
            continue
        try:
            tv = int(parts[tv_idx].strip().replace(",", ""))
        except ValueError:
            tv = 0
        if sv <= 0:
            continue
        entry = partial.setdefault(sym, {"sv": 0, "tv": 0})
        entry["sv"] += sv
        entry["tv"] += tv
    log.info("FINRA %s: %d relevante Rohzeilen geparsed", filename, len(partial))
    return partial


def fetch_finra_ssr(tickers: list[str]) -> dict[str, float]:
    """Lädt FINRA Daily Short Sale Volume aus ALLEN drei CDN-Dateien parallel
    und gibt {SYMBOL: ratio} zurück.

    ratio = Summe(ShortVolume) / Summe(TotalVolume) über CNMS + FNSQ + FNQC.
    Gecacht pro Datum. Hintergrund: einzelne Tier-2/3-Ticker sind oft nur in
    FNSQ bzw. FNQC enthalten, nicht in CNMS — CNMS-only führte zu 0 Matches.
    """
    global _FINRA_SSR_CACHE

    today = datetime.now(timezone.utc).date()
    # Beide Seiten konsequent auf Großbuchstaben normalisieren + Phantom-Ticker
    # („TICKER" aus Template-Resten) entfernen, damit der Abgleich nicht 0
    # relevante Ticker produziert.
    base_symbols = {
        t.strip().upper().split(".")[0]
        for t in tickers
        if t and t.strip().upper() != "TICKER"
    }
    base_symbols.discard("")
    log.info("FINRA SSR: suche %d normalisierte Symbole: %s",
             len(base_symbols), sorted(base_symbols))

    # Try today and up to 4 prior days (weekends / holidays)
    for days_back in range(5):
        date     = today - timedelta(days=days_back)
        date_str = date.strftime("%Y%m%d")

        if date_str in _FINRA_SSR_CACHE:
            log.debug("FINRA SSR Cache-Hit für %s", date_str)
            return _FINRA_SSR_CACHE[date_str]

        urls = [
            f"https://cdn.finra.org/equity/regsho/daily/CNMSshvol{date_str}.txt",
            f"https://cdn.finra.org/equity/regsho/daily/FNSQshvol{date_str}.txt",
            f"https://cdn.finra.org/equity/regsho/daily/FNQCshvol{date_str}.txt",
        ]
        merged: dict[str, dict[str, int]] = {}
        any_ok = False
        with ThreadPoolExecutor(max_workers=3) as ex:
            for partial in ex.map(lambda u: _finra_parse_file(u, base_symbols),
                                  urls):
                if partial:
                    any_ok = True
                for sym, entry in partial.items():
                    m = merged.setdefault(sym, {"sv": 0, "tv": 0})
                    m["sv"] += entry["sv"]
                    m["tv"] += entry["tv"]

        if not any_ok:
            # Alle 3 URLs haben 404 geliefert → Datum existiert noch nicht,
            # einen Tag zurück springen.
            continue

        result: dict[str, float] = {
            sym: round(entry["sv"] / entry["tv"], 4)
            for sym, entry in merged.items()
            if entry["tv"] > 0 and entry["sv"] > 0
        }
        log.info("FINRA SSR Daten geladen (%s, 3 Dateien merged): "
                 "%d relevante Ticker", date_str, len(result))
        _FINRA_SSR_CACHE[date_str] = result
        return result

    log.info("FINRA SSR: keine Daten verfügbar (letzte 5 Tage).")
    empty: dict[str, float] = {}
    _FINRA_SSR_CACHE[today.strftime("%Y%m%d")] = empty
    return empty


# ── Datenquelle 11: StockTwits Sentiment (öffentliche Read-API) ──────────────

def fetch_stocktwits_sentiment(ticker: str) -> dict | None:
    """Stocktwits-Sentiment — DEAKTIVIERT seit 18.05.2026.

    Production-Fail-Streak seit 15.05.2026 (14/14 parallele Calls
    schlagen fehl). Probe 3 (Single-Call) und Probe 11 (5-Call-Burst)
    zeigen widersprüchliches Bild: einzelne Calls returnen HTTP 200,
    aber die Production-Burst von 14 parallelen Calls produziert
    100%-Fail-Rate. Verdacht: Schema-Drift im JSON-Response ODER
    Burst-Rate-Limit ODER beides — ohne weitere Diagnostic-Welle
    nicht klar trennbar.

    Sentiment-Bonus ist nicht zentral für Setup-Scoring (KI-Score-
    Boost-Multiplikator ×1.05-1.15, eine von mehreren Bonus-Quellen).
    Deaktivierung ist günstiger als weitere Diagnose-Welle.

    Re-Aktivierung erst wenn: a) Stocktwits ein stabil-paid-Tier
    anbietet, ODER b) Schema-Drift-Diagnose den genauen Bug findet
    + Fix < 2 h Aufwand, ODER c) Sentiment via anderer Quelle
    (Reddit, Twitter API) bessere Daten liefert.
    """
    return None


def fetch_uoa_signal(ticker: str) -> tuple[int, list[str], dict]:
    """Unusual Options Activity Signal aus yfinance Options-Chain.

    Heuristik (0–30 Pkt) für die nächste Expiration innerhalb
    ``UOA_EXPIRATION_MAX_DAYS`` Tagen:

      • Call-Vol/OI > ``UOA_VOL_OI_STRONG`` im ATM-Bereich
        (±``UOA_ATM_BAND_PCT``) → +``UOA_ATM_STRONG`` Pkt
      • Call-Vol/OI > ``UOA_VOL_OI_WEAK``   im ATM-Bereich
        (±``UOA_ATM_BAND_PCT``) → +``UOA_ATM_WEAK`` Pkt (Vorrang: stark)
      • Gesamt-Call-Vol > ``UOA_CP_RATIO`` × Gesamt-Put-Vol
        → +``UOA_CP_BIAS`` Pkt

    Returns:
        ``(uoa_score, drivers, meta)`` — meta enthält numerische Roh-Ratios
        ``atm_ratio`` und ``cp_ratio`` (Float oder ``None``), die in
        ``agent_signals.json`` persistiert werden für die Anomalie-Detektion.
        ``(0, [], {})`` bei jedem Fehler. Niemals Raise.
    """
    if not UOA_ENABLED or not ticker:
        return 0, [], {}
    try:
        tk = yf.Ticker(ticker)

        # Spot-Preis als ATM-Referenz (fast_info → history-Fallback).
        #
        # NaN-Härtung (16.08.2026): beide Guards prüften vorher nur
        # "spot <= 0" — nan <= 0 ist False, eine NaN aus fast_info ODER aus
        # der history-Zeile würde also fälschlich als "gültiger Spot"
        # durchgehen. Die Kette landete bisher zufällig bei einem
        # harmlosen None (der spätere ATM-Vergleich gegen NaN-Grenzen
        # selektiert nichts, atm_ratio bleibt None statt einer erfundenen
        # Zahl) — das war Glück durch pandas-Vergleichssemantik, keine
        # Absicht. _finite() macht es zur Absicht: eine NaN aus fast_info
        # löst jetzt korrekt den history-Fallback aus (vorher wurde er
        # übersprungen, weil "nan <= 0" den Fallback-Zweig nie betrat),
        # und eine NaN aus der history-Zeile führt zum sauberen, geloggten
        # Abbruch statt zum stillen Weiterrechnen mit unbrauchbaren Grenzen.
        spot = 0.0
        try:
            spot = float(getattr(tk, "fast_info", {}).get("last_price") or 0.0)
        except Exception:
            spot = 0.0
        if not _finite(spot) or spot <= 0:
            try:
                hist = tk.history(period="1d")
                if hist is not None and not hist.empty:
                    spot = float(hist["Close"].iloc[-1])
            except Exception:
                return 0, [], {}
        if not _finite(spot) or spot <= 0:
            log.debug("UOA %s: Spot-Preis nicht endlich/verfügbar (%r) — übersprungen",
                      ticker, spot)
            return 0, [], {}

        # Nächste Expiration innerhalb des Fensters.
        try:
            expirations = tk.options or ()
        except Exception:
            return 0, [], {}
        if not expirations:
            return 0, [], {}
        today = date.today()
        chosen_exp: str | None = None
        for exp in expirations:
            try:
                exp_date = datetime.strptime(exp, "%Y-%m-%d").date()
            except (ValueError, TypeError):
                continue
            days = (exp_date - today).days
            if 0 <= days <= UOA_EXPIRATION_MAX_DAYS:
                chosen_exp = exp
                break
        if not chosen_exp:
            return 0, [], {}

        chain = tk.option_chain(chosen_exp)
        calls = getattr(chain, "calls", None)
        puts  = getattr(chain, "puts",  None)
        if calls is None or puts is None or calls.empty:
            return 0, [], {}

        score = 0
        drivers: list[str] = []
        atm_ratio: float | None = None
        cp_ratio:  float | None = None

        # ATM-Filter ±UOA_ATM_BAND_PCT um Spot.
        lo = spot * (1 - UOA_ATM_BAND_PCT)
        hi = spot * (1 + UOA_ATM_BAND_PCT)
        atm_calls    = calls[(calls["strike"] >= lo) & (calls["strike"] <= hi)]
        atm_call_vol = float(atm_calls["volume"].fillna(0).sum())
        atm_call_oi  = float(atm_calls["openInterest"].fillna(0).sum())
        if atm_call_oi > 0:
            atm_ratio = atm_call_vol / atm_call_oi
            if atm_ratio > UOA_VOL_OI_STRONG:
                score += UOA_ATM_STRONG
                drivers.append(f"UOA Call-Vol/OI {atm_ratio:.1f}× ATM")
            elif atm_ratio > UOA_VOL_OI_WEAK:
                score += UOA_ATM_WEAK
                drivers.append(f"UOA Call-Vol/OI {atm_ratio:.1f}× ATM")

        # Gesamt-Call/Put-Volumen-Bias über alle Strikes.
        total_call_vol = float(calls["volume"].fillna(0).sum())
        total_put_vol  = float(puts["volume"].fillna(0).sum()) if puts is not None and not puts.empty else 0.0
        if total_put_vol > 0:
            cp_ratio = total_call_vol / total_put_vol
            if total_call_vol > UOA_CP_RATIO * total_put_vol:
                score += UOA_CP_BIAS
                drivers.append(f"UOA Call/Put {cp_ratio:.1f}×")

        return score, drivers, {"atm_ratio": atm_ratio, "cp_ratio": cp_ratio}
    except Exception as exc:
        log.debug("UOA fetch failed for %s: %s", ticker, exc)
        return 0, [], {}


def _stocktwits_pts(st: dict | None) -> int:
    """Score-Beitrag aus StockTwits-Sentiment-Dict — gemeinsame Logik für
    compute_signal() und für die agent_signals.json-Persistenz (Frontend)."""
    if not st or st.get("n_total", 0) < 3:
        return 0
    bull = st.get("bull_ratio")
    if bull is None:
        return 0
    msgh = st.get("msg_per_h", 0)
    if bull > 0.70 and msgh > 10:
        return STOCKTWITS_BULL_STRONG
    if bull > 0.60:
        return STOCKTWITS_BULL_WEAK
    if (1 - bull) > 0.70:
        return -STOCKTWITS_BEAR_MALUS
    return 0


# ── Datenquelle 10: SEC Form 4 ────────────────────────────────────────────────

def fetch_sec_form4(ticker: str) -> tuple[bool, str] | None:
    """Sucht SEC Form 4 (Insider-Transaktionen) in den letzten FORM4_LOOKBACK_DAYS Tagen.

    Returns (has_recent_form4, title) ODER None bei Provider-Fehler bzw.
    unbekannter CIK.

    Quelle seit EDGAR Fix (b) (22.11.2026): derselbe submissions-Abruf wie
    fetch_sec_8k. Der frühere Filter ``type=4`` war eine PRÄFIX-Suche (zählte
    z. B. Form 425 mit, Beleg 4× in 100 Läufen) — exakt so nachgebildet
    (``form.startswith("4")``), damit die Punkte im Freeze gleich bleiben.
    Befund „Kauf-Bonus greift nie“: open_item ki-score-titel-boni-tot.

    Return-Semantik (16.05.2026):
      * (True, title)  — Meldung im Fenster.
      * (False, "")    — Abruf OK, keine Meldung (LEGITIM).
      * None           — Provider-Fehler oder keine CIK (unbekannt).
    """
    sub, cik, err = _sec_submissions(ticker)
    if sub is None:
        log.debug("EDGAR Form4 %s: %s", ticker, _sec_note_fail(_EDGAR_FORM4_ACCT, ticker, err))
        return None
    cutoff = datetime.now(timezone.utc) - timedelta(days=FORM4_LOOKBACK_DAYS)
    try:
        filings = _secm.filings_in_window(sub, prefix="4", cutoff_utc=cutoff)
    except Exception as exc:  # noqa: BLE001
        log.debug("EDGAR Form4 %s: %s", ticker, _sec_note_error(_EDGAR_FORM4_ACCT, ticker, exc=exc))
        return None
    _sec_keep_raw(ticker, cik, filings)
    if filings:
        return True, _secm.title_for(filings[0]["form"])
    return False, ""


# ── KI-Sentiment via Claude Haiku (Fallback: Keyword-Zählung) ────────────────

def claude_sentiment_score(ticker: str, news: list[str]) -> tuple[int | None, str]:
    """Bewertet die letzten KI_SENTIMENT_HEADLINES Schlagzeilen via Claude Haiku.

    Rückgabe:
      (score, reason)  — score ist 0..KI_SENTIMENT_MAX_SCORE, reason ein Satz
      (None, "")       — API-Key fehlt oder Aufruf schlug fehl → Keyword-Fallback

    Billiger Call: Haiku 4.5, max_tokens=50, ~0.001 USD pro Ticker.
    Alle Fehler (Timeout, JSON-Parse, HTTP ≠ 200) führen zu None → Fallback.

    Fehlerart-Sichtbarkeit (KI-Score-Coverage-Fix, 11.10.2026): jeder
    Fehlerfall wird zusätzlich in ``_KI_SENTIMENT_ERROR_COUNTS`` gezählt
    und (außer den zwei erwartbaren Nicht-Fehler-Fällen „kein API-Key"/
    „keine Headlines") mit ``log.warning`` statt bisher nur ``log.debug``
    geloggt — Diagnose 10.10.2026 fand den niedrigen LLM-Anteil (16,7 %)
    praktisch unsichtbar, weil alle Fehlerarten ununterscheidbar auf
    ``log.debug`` liefen. Ändert NICHTS am Rückgabewert/Fallback-Verhalten.
    """
    _ov = getattr(_KI_SENT_TLS, "override", _KI_SENT_KEIN_OVERRIDE)
    if _ov is not _KI_SENT_KEIN_OVERRIDE:
        # KI-Schatten v2: nur im frischen Postclose-Pfad gesetzt (siehe oben).
        return _ov
    if not KI_SENTIMENT_ENABLED:
        return None, ""
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        _KI_SENTIMENT_ERROR_COUNTS["no_api_key"] += 1
        return None, ""
    headlines = [h for h in (news or []) if h][:KI_SENTIMENT_HEADLINES]
    if not headlines:
        _KI_SENTIMENT_ERROR_COUNTS["no_headlines"] += 1
        return None, ""
    _KI_SENTIMENT_CALLS["versuche"] += 1
    roh = ""   # nur Modell-Text (nie Header/Schlüssel), für das Fehler-Log
    try:
        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key":          api_key,
                "anthropic-version":  "2023-06-01",
                "content-type":       "application/json",
            },
            json={
                "model":      KI_SENTIMENT_MODEL,
                "max_tokens": KI_SENTIMENT_MAX_TOKENS,
                "system":     ("Bewerte diese Schlagzeilen für einen "
                               f"Short-Squeeze-Kandidaten. Antworte NUR mit "
                               f"JSON: {{\"score\": 0-{KI_SENTIMENT_MAX_SCORE}, "
                               "\"reason\": \"ein Satz\"}}"),
                "messages": [{
                    "role":    "user",
                    "content": f"Ticker {ticker}\n" + "\n".join(
                        f"- {h}" for h in headlines),
                }],
            },
            timeout=8,
        )
        if resp.status_code != 200:
            if resp.status_code == 429:
                _KI_SENTIMENT_ERROR_COUNTS["rate_limit"] += 1
                log.warning("%s Haiku-Call Rate-Limit (HTTP 429): %s",
                            ticker, resp.text[:200])
            else:
                _KI_SENTIMENT_ERROR_COUNTS["http_other"] += 1
                log.warning("%s Haiku-Call HTTP %d: %s", ticker,
                            resp.status_code, resp.text[:200])
            return None, ""
        data = resp.json()
        # Content ist eine Liste von Blöcken; wir nehmen den ersten text-Block.
        blocks = data.get("content") or []
        text   = next((b.get("text", "") for b in blocks
                       if b.get("type") == "text"), "")
        roh    = text if isinstance(text, str) else ""
        # Robust parsen: JSON könnte mit ```json```-Fence kommen
        text   = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(),
                        flags=re.MULTILINE)
        parsed = json.loads(text)
        score  = int(parsed.get("score", 0))
        reason = str(parsed.get("reason", ""))[:120]
        score  = max(0, min(score, KI_SENTIMENT_MAX_SCORE))
        _KI_SENTIMENT_CALLS["erfolg"] += 1
        return score, reason
    except requests.Timeout as exc:
        _KI_SENTIMENT_ERROR_COUNTS["timeout"] += 1
        log.warning("%s Haiku-Call Timeout: %s", ticker, exc)
        return None, ""
    except requests.RequestException as exc:
        _KI_SENTIMENT_ERROR_COUNTS["request_error"] += 1
        log.warning("%s Haiku-Call Netzwerkfehler: %s", ticker, exc)
        return None, ""
    except (json.JSONDecodeError, ValueError, TypeError, KeyError) as exc:
        _KI_SENTIMENT_ERROR_COUNTS["parse_error"] += 1
        log.warning("%s Haiku-Call Parse-Fehler: %s", ticker, exc)
        if not _KI_SENTIMENT_CALLS["rohantwort_geloggt"]:
            _KI_SENTIMENT_CALLS["rohantwort_geloggt"] = True
            log.warning("%s Haiku-Rohantwort (Anfang, erster Parse-Fehler dieses "
                        "Laufs, %d von %d Zeichen): %r", ticker,
                        min(len(roh), KI_SENTIMENT_ROH_LOG_CHARS), len(roh),
                        roh[:KI_SENTIMENT_ROH_LOG_CHARS])
        return None, ""


_KI_V2_SCORE_RE = re.compile(r'"score"\s*:\s*(-?\d+)')


def claude_sentiment_score_v2(ticker: str, news: list[str]) -> dict:
    """KI-Schatten v2 (Variante 0): derselbe Haiku-Aufruf wie
    ``claude_sentiment_score`` (gleiches Modell, gleicher Prompt, gleiche
    ``max_tokens``), aber die Score-Zahl wird auch aus einer abgeschnittenen
    Antwort gelesen (Befund 11.12.2026: alle Parse-Fehler brechen erst nach
    der Score-Zeile ab). NUR für den frischen Postclose-Pfad; kein Score-,
    Boost-, Auswahl-, Anzeige- oder Push-Leser.

    Rückgabe ``{"score": int|None, "reason": str, "quelle": str|None,
    "grund": str|None}``: quelle ``haiku_json`` (ganze Antwort lesbar) oder
    ``haiku_teilantwort`` (nur die Score-Zeile lesbar); bei ``score=None``
    nennt ``grund`` die Ursache (kein_api_key, keine_headlines, aus,
    http_<code>, timeout, netzwerk, nicht_lesbar, fehler_<Typ>). Wirft nie.
    Der Schlüssel wird nie geloggt oder zurückgegeben.
    """
    leer = {"score": None, "reason": "", "quelle": None, "grund": None}
    if not KI_SENTIMENT_ENABLED:
        return {**leer, "grund": "aus"}
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        return {**leer, "grund": "kein_api_key"}
    headlines = [h for h in (news or []) if h][:KI_SENTIMENT_HEADLINES]
    if not headlines:
        return {**leer, "grund": "keine_headlines"}
    try:
        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key":          api_key,
                "anthropic-version":  "2023-06-01",
                "content-type":       "application/json",
            },
            json={
                "model":      KI_SENTIMENT_MODEL,
                "max_tokens": KI_SENTIMENT_MAX_TOKENS,
                "system":     ("Bewerte diese Schlagzeilen für einen "
                               f"Short-Squeeze-Kandidaten. Antworte NUR mit "
                               f"JSON: {{\"score\": 0-{KI_SENTIMENT_MAX_SCORE}, "
                               "\"reason\": \"ein Satz\"}}"),
                "messages": [{
                    "role":    "user",
                    "content": f"Ticker {ticker}\n" + "\n".join(
                        f"- {h}" for h in headlines),
                }],
            },
            timeout=8,
        )
        if resp.status_code != 200:
            return {**leer, "grund": f"http_{resp.status_code}"}
        data = resp.json()
        blocks = data.get("content") or []
        text = next((b.get("text", "") for b in blocks
                     if b.get("type") == "text"), "")
        text = text if isinstance(text, str) else ""
        clean = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(),
                       flags=re.MULTILINE)
        try:
            parsed = json.loads(clean)
            score = int(parsed.get("score", 0))
            reason = str(parsed.get("reason", ""))[:120]
            quelle = "haiku_json"
        except (json.JSONDecodeError, ValueError, TypeError, AttributeError):
            m = _KI_V2_SCORE_RE.search(clean)
            if not m:
                return {**leer, "grund": "nicht_lesbar"}
            score = int(m.group(1))
            reason = ""
            quelle = "haiku_teilantwort"
        score = max(0, min(score, KI_SENTIMENT_MAX_SCORE))
        return {"score": score, "reason": reason, "quelle": quelle,
                "grund": None}
    except requests.Timeout:
        return {**leer, "grund": "timeout"}
    except requests.RequestException:
        return {**leer, "grund": "netzwerk"}
    except Exception as exc:   # nie werfen — v2 ist ein stilles Feld
        return {**leer, "grund": f"fehler_{type(exc).__name__}"}


def _with_sentiment_override(value, fn, *args, **kwargs):
    """Ruft ``fn`` mit gesetztem thread-lokalem Override für
    ``claude_sentiment_score`` auf und setzt ihn danach immer zurück."""
    prev = getattr(_KI_SENT_TLS, "override", _KI_SENT_KEIN_OVERRIDE)
    _KI_SENT_TLS.override = value
    try:
        return fn(*args, **kwargs)
    finally:
        if prev is _KI_SENT_KEIN_OVERRIDE:
            try:
                del _KI_SENT_TLS.override
            except AttributeError:
                pass
        else:
            _KI_SENT_TLS.override = prev


def _form4_ohne_425(has_form4: bool, form4_title: str) -> bool:
    """Form-425-Korrektur für v2 (open_item ki-score-schwaechen (d)): die
    Präfix-Suche type=4 zählt Form 425 (Fusions-Prospekt) als Form 4."""
    return bool(has_form4) and not str(form4_title or "").lstrip().startswith("425")


def _ki_sentiment_provider_kwargs() -> dict | None:
    """Argumente der provider_health-Zeile „ki_sentiment“ für diesen Lauf
    (None ohne Haiku-Versuch). http_status 200, sobald die API erreicht wurde
    (Erfolg oder Parse-Fehler) — Parse-Fehler lösen keinen Provider-Alarm aus,
    sie stehen im Fehlertext (``parse_error X/N``) und im Digest."""
    ks = _KI_SENTIMENT_CALLS
    if ks["versuche"] <= 0:
        return None
    kc = _KI_SENTIMENT_ERROR_COUNTS
    erreicht = ks["erfolg"] + kc["parse_error"]
    fehl = {k: kc[k] for k in ("parse_error", "rate_limit", "http_other",
                               "timeout", "request_error") if kc[k]}
    return {
        "provider": "ki_sentiment",
        "tier": HEALTH_CHECK_PROVIDER_TIER.get("ki_sentiment", 3),
        "latency_ms": 0,
        "http_status": 200 if erreicht > 0 else None,
        "item_count": ks["erfolg"],
        "error": (None if not fehl else
                  "; ".join(f"{k} {v}/{ks['versuche']}" for k, v in fehl.items())),
        "run_phase": "ki_agent_tick",
    }


# ── Signal-Score berechnen ────────────────────────────────────────────────────

def compute_signal(
    ticker: str,
    yf_data: dict,
    news: list[str],
    reddit: dict,
    has_8k: bool,
    sec_title: str,
    earnings_days: int | None,
    fda_days: int | None,
    insider: dict | None = None,
    finra_ssr_ratio: float = 0.0,
    has_form4: bool = False,
    form4_title: str = "",
    stocktwits: dict | None = None,
    prev_rvol_4d: float = 0.0,
    uoa_score: int = 0,
    uoa_drivers: list[str] | None = None,
) -> tuple[int, list[str], int]:
    score   = 0
    drivers = []

    # ── Per-Komponenten-Tracking für Diagnose-Print ──────────────────────────
    kurs_pts    = 0
    vol_pts     = 0
    news_pts    = 0
    earn_pts    = 0
    insider_pts = 0
    ssr_pts     = 0
    sec_pts     = 0

    # ── 6 Signalkategorien für Konfidenz-Berechnung ──────────────────────────
    sig_kurs    = False  # 1. Kursbewegung
    sig_vol     = False  # 2. Volumen
    sig_spanne  = False  # 3. Intraday-Spanne
    sig_reddit  = False  # 4. Reddit
    sig_news    = False  # 5. News / SEC 8-K
    sig_insider = False  # 6. Insider / Termine (SEC Form4, Earnings, FDA, FINRA-SSR)

    chg     = yf_data.get("chg_pct", 0.0)
    # 4-Tage-RVOL als Trigger-Basis (Schwellen seit langem hierauf kalibriert)
    rvol_4d = yf_data.get("rvol_4d", 0.0)
    intr    = yf_data.get("intraday", 0.0)

    if chg >= TRIGGER_PRICE_UP_7:
        kurs_pts = SCORE_PRICE_UP_7
        score += kurs_pts
        drivers.append(f"Kurs +{chg:.1f}%")
        sig_kurs = True
    elif chg >= TRIGGER_PRICE_UP_3:
        kurs_pts = SCORE_PRICE_UP_3
        score += kurs_pts
        drivers.append(f"Kurs +{chg:.1f}%")
        sig_kurs = True

    if rvol_4d >= TRIGGER_RVOL_4X:
        vol_pts = SCORE_RVOL_4X
        score += vol_pts
        drivers.append(f"Volumen {rvol_4d:.1f}×")
        sig_vol = True
    elif rvol_4d >= TRIGGER_RVOL_2X:
        vol_pts = SCORE_RVOL_2X
        score += vol_pts
        drivers.append(f"Volumen {rvol_4d:.1f}×")
        sig_vol = True

    # RVOL High-Alert: extra Bonus bei extremem Volumen (zusätzlich zu den
    # bestehenden 2×/4×-Punkten). 5× hat Vorrang vor 3× — kein Doppelbonus.
    if rvol_4d >= RVOL_EXTREME_THRESHOLD:
        score += RVOL_EXTREME_BONUS
        vol_pts += RVOL_EXTREME_BONUS
        drivers.append(f"🚀 Massives Volumen {rvol_4d:.1f}×+")
        print(f"{ticker} RVOL-Extreme +{RVOL_EXTREME_BONUS} Pkt ({rvol_4d:.1f}×)",
              flush=True)
        sig_vol = True
    elif rvol_4d >= RVOL_HIGH_THRESHOLD:
        score += RVOL_HIGH_BONUS
        vol_pts += RVOL_HIGH_BONUS
        drivers.append(f"⚡ Extremes Volumen {rvol_4d:.1f}×+")
        print(f"{ticker} RVOL-High +{RVOL_HIGH_BONUS} Pkt ({rvol_4d:.1f}×)",
              flush=True)
        sig_vol = True

    # RVOL-Velocity: vergleicht aktuellen RVOL mit dem aus dem vorigen
    # KI-Agent-Run (2 h zurück). Sprung um Faktor ≥ RVOL_VELOCITY_FACTOR
    # signalisiert beschleunigtes Trade-Volumen → klassisches Squeeze-
    # Vorläufer-Pattern. Nur ausgewertet wenn der aktuelle RVOL absolut
    # bereits relevant ist (≥ RVOL_VELOCITY_MIN).
    if (rvol_4d >= RVOL_VELOCITY_MIN and prev_rvol_4d > 0
            and rvol_4d / prev_rvol_4d >= RVOL_VELOCITY_FACTOR):
        score += RVOL_VELOCITY_BONUS
        vol_pts += RVOL_VELOCITY_BONUS
        drivers.append(f"📈 RVOL-Velocity: {prev_rvol_4d:.1f}× → {rvol_4d:.1f}×")
        print(f"{ticker} RVOL-Velocity +{RVOL_VELOCITY_BONUS} Pkt "
              f"({prev_rvol_4d:.1f}× → {rvol_4d:.1f}×, ×{rvol_4d/prev_rvol_4d:.2f})",
              flush=True)
        sig_vol = True

    if intr >= 5:
        score += SCORE_INTRADAY_RANGE
        drivers.append(f"Spanne {intr:.1f}%")
        sig_spanne = True

    rc = reddit.get("count", 0)
    rs = reddit.get("sentiment", 0.0)
    if rc >= 15:
        score += SCORE_REDDIT_15
        drivers.append(f"Reddit +{rc} Erwähnungen")
        sig_reddit = True
    elif rc >= 5:
        score += SCORE_REDDIT_5
        drivers.append(f"Reddit +{rc} Erwähnungen")
        sig_reddit = True
    if rs >= 0.3:
        score += SCORE_REDDIT_SENTIMENT
        drivers.append(f"Reddit-Sentiment {rs:.2f}")
        sig_reddit = True

    if has_8k:
        title_lower = sec_title.lower()
        is_relevant = any(kw in title_lower for kw in SEC_RELEVANT_KEYWORDS)
        pts = SCORE_SEC_8K_RELEVANT if is_relevant else SCORE_SEC_8K
        score    += pts
        news_pts += pts
        drivers.append("SEC 8-K")
        sig_news = True
        print(f"{ticker} SEC 8-K: '{sec_title}' → +{pts} Pkt "
              f"(earnings/FDA-relevant: {'ja' if is_relevant else 'nein'})")

    # Bevorzugt: KI-Sentiment via Claude Haiku; Fallback Keyword-Zählung.
    _ai_score, _ai_reason = claude_sentiment_score(ticker, news)
    # LLM-Fallback-Provenienz (16.07.2026) — Confound-Flag für den ki_signal-
    # Re-Test (Sample-Heterogenität LLM- vs. Keyword-gescorte News, 15.07.):
    #   "llm"     → Claude-Haiku-Call lieferte einen Score (_ai_score not None).
    #   "keyword" → Haiku None (Key fehlt/Timeout/Parse), aber Headlines da →
    #               der Keyword-Zweig unten ist der operative Scorer.
    #   "none"    → keine Headlines → weder LLM noch Keyword hatten Input.
    # Reine Analyse-Persistenz, KEIN Score-Read dieses Flags (Look-Ahead-frei).
    _ki_sentiment_source = (
        "llm" if _ai_score is not None
        else "keyword" if any(h for h in (news or []))
        else "none"
    )
    if _ai_score is not None:
        _ai_capped = min(_ai_score, KI_SENTIMENT_MAX_SCORE)
        score    += _ai_capped
        news_pts += _ai_capped
        if _ai_capped > 0:
            drivers.append(
                f"News-KI {_ai_capped}/{KI_SENTIMENT_MAX_SCORE}"
                + (f": {_ai_reason}" if _ai_reason else "")
            )
            sig_news = True
        print(f"{ticker} KI-Sentiment: {_ai_capped}/{KI_SENTIMENT_MAX_SCORE} "
              f"({_ai_reason[:80]!r})")
    else:
        kw_pts = 0
        kw_hits: list[str] = []
        all_headlines = " ".join(news).lower()
        for kw in NEWS_KEYWORDS:
            if kw in all_headlines and kw_pts < 30:
                kw_pts += SCORE_NEWS_KEYWORD
                kw_hits.append(kw)
        if kw_pts > 0:
            _kw_capped = min(kw_pts, 30)
            score    += _kw_capped
            news_pts += _kw_capped
            drivers.append(f"News: {', '.join(kw_hits)}")
            sig_news = True

    # Earnings-Nähe
    if earnings_days is not None:
        if earnings_days <= EARNINGS_NEAR_DAYS:
            pts = SCORE_EARNINGS_NEAR
        elif earnings_days <= EARNINGS_MID_DAYS:
            pts = SCORE_EARNINGS_MID
        elif earnings_days <= EARNINGS_FAR_DAYS:
            pts = SCORE_EARNINGS_FAR
        else:
            pts = 0
        if pts > 0:
            score     += pts
            earn_pts  += pts
            drivers.append(f"Earnings in {earnings_days}d")
            sig_insider = True
            print(f"{ticker} Earnings in {earnings_days} Tagen → +{pts} Pkt")

    # FDA PDUFA-Nähe
    if fda_days is not None:
        if fda_days <= 7:
            pts = SCORE_PDUFA_NEAR
        elif fda_days <= 30:
            pts = SCORE_PDUFA_MID
        else:
            pts = 0
        if pts > 0:
            score     += pts
            earn_pts  += pts
            drivers.append(f"FDA PDUFA in {fda_days}d")
            sig_insider = True
            print(f"{ticker} FDA PDUFA in {fda_days} Tagen → +{pts} Pkt")

    # OpenInsider — Insider-Käufe
    if insider and insider.get("count", 0) > 0:
        ic      = insider["count"]
        ic_cs   = insider.get("csuite", False)
        pts     = SCORE_INSIDER_CSUITE if ic_cs else SCORE_INSIDER_BUY
        label   = "C-Suite Insider-Kauf" if ic_cs else f"Insider-Kauf ({ic}×)"
        score       += pts
        insider_pts += pts
        drivers.append(label)
        sig_insider = True
        print(f"{ticker} OpenInsider: {ic} Käufe, C-Suite: {ic_cs} → +{pts} Pkt")

    # FINRA Daily Short Sale Volume
    if finra_ssr_ratio >= FINRA_DAILY_SSR_HIGH:
        ssr_pts  = SCORE_FINRA_SSR_HIGH
        score   += ssr_pts
        drivers.append(f"FINRA Short-Vol {finra_ssr_ratio:.0%}")
        sig_insider = True
        print(f"{ticker} FINRA SSR: {finra_ssr_ratio:.1%} → +{ssr_pts} Pkt")
    elif finra_ssr_ratio >= FINRA_DAILY_SSR_MID:
        ssr_pts  = SCORE_FINRA_SSR_MID
        score   += ssr_pts
        drivers.append(f"FINRA Short-Vol {finra_ssr_ratio:.0%}")
        sig_insider = True
        print(f"{ticker} FINRA SSR: {finra_ssr_ratio:.1%} → +{ssr_pts} Pkt")

    # SEC Form 4 — Insider-Transaktionen
    if has_form4:
        form4_lower  = form4_title.lower()
        is_purchase  = "purchase" in form4_lower or "acquisition" in form4_lower
        pts          = SCORE_FORM4_PURCHASE if is_purchase else SCORE_FORM4_ANY
        score   += pts
        sec_pts += pts
        drivers.append("SEC Form 4 (Kauf)" if is_purchase else "SEC Form 4")
        sig_insider = True
        print(f"{ticker} SEC Form 4: '{form4_title}' → +{pts} Pkt "
              f"(Kauf: {'ja' if is_purchase else 'nein'})")

    # ── Unusual Options Activity ─────────────────────────────────────────────
    # uoa_score und uoa_drivers werden in _process_ticker via fetch_uoa_signal
    # vorberechnet und hereingereicht; bei UOA_ENABLED=False oder API-Fehler
    # ist der Score 0 und drivers leer (siehe fetch_uoa_signal). Trägt zu
    # sig_news bei → fließt in die Konfidenz-Berechnung ein.
    if uoa_score > 0:
        score += uoa_score
        if uoa_drivers:
            drivers.extend(uoa_drivers)
        sig_news = True
        print(f"{ticker} UOA: +{uoa_score} Pkt → {', '.join(uoa_drivers or [])}",
              flush=True)

    # ── Konfidenz-Berechnung ─────────────────────────────────────────────────
    n_types   = sum([sig_kurs, sig_vol, sig_spanne, sig_reddit, sig_news, sig_insider])
    base_conf = round(n_types / MAX_SIGNAL_TYPES * 100)
    if n_types <= 1:
        confidence = min(base_conf, CONFIDENCE_CAP_SINGLE)
    elif n_types >= 3:
        confidence = max(base_conf, CONFIDENCE_MIN_MULTI)
    else:
        confidence = base_conf

    # ── StockTwits Sentiment-Beitrag ─────────────────────────────────────────
    st_pts = _stocktwits_pts(stocktwits)
    if st_pts != 0 and stocktwits:
        bull = stocktwits.get("bull_ratio")
        msgh = stocktwits.get("msg_per_h", 0)
        score += st_pts
        sign = "+" if st_pts > 0 else ""
        drivers.append(
            f"StockTwits {round((bull or 0) * 100)}% bull "
            f"({stocktwits.get('n_total', 0)} msgs, {msgh}/h) {sign}{st_pts}"
        )
        if st_pts > 0:
            sig_news = True
        print(f"{ticker} StockTwits: {round((bull or 0) * 100)}% bullish, "
              f"{msgh} Nachrichten/h → {sign}{st_pts} Pkt", flush=True)

    # ── Perfect-Storm Multiplikator: gestaffelter Score-Boost wenn mehrere
    # Trigger gleichzeitig aktiv sind (RVOL/Kurs/News/Earnings) ──────────────
    active_triggers = sum([
        rvol_4d >= COMBO_RVOL_MIN,
        abs(chg) >= COMBO_CHG_MIN,
        news_pts >= COMBO_NEWS_MIN,
        earnings_days is not None and earnings_days <= 7,
    ])
    if active_triggers >= 4:
        combo_mult = COMBO_MULT_4
        score = score * COMBO_MULT_4
        drivers.append(f"⚡ Perfect Storm: {active_triggers}/4 Trigger aktiv")
        print(f"{ticker} Perfect-Storm ×{COMBO_MULT_4}: 4/4 Trigger", flush=True)
    elif active_triggers >= 3:
        combo_mult = COMBO_MULT_3
        score = score * COMBO_MULT_3
        drivers.append(f"{active_triggers}/4 Trigger")
        print(f"{ticker} Combo ×{COMBO_MULT_3}: 3/4 Trigger", flush=True)
    elif active_triggers >= 2:
        combo_mult = COMBO_MULT_2
        score = score * COMBO_MULT_2
        print(f"{ticker} Combo ×{COMBO_MULT_2}: 2/4 Trigger (silent)", flush=True)
    else:
        combo_mult = 1.0

    total = min(int(round(score)), 100)
    print(
        f"{ticker}: Kurs={chg:.1f}% ({kurs_pts}Pkt), RVOL={rvol_4d:.1f}× ({vol_pts}Pkt), "
        f"News={news_pts}Pkt, Earnings={earn_pts}Pkt, OpenInsider={insider_pts}Pkt, "
        f"FINRA_SSR={ssr_pts}Pkt, SEC={sec_pts}Pkt, StockTwits={st_pts}Pkt, "
        f"UOA={uoa_score}Pkt = {total}Pkt",
        flush=True,
    )
    print(f"{ticker} Konfidenz: {confidence}% ({n_types}/{MAX_SIGNAL_TYPES} Signaltypen aktiv)",
          flush=True)

    # meta exposes Komponenten/Multiplikatoren für persistente Logging-
    # Zwecke (backtest_history.json Schema-Erweiterung, Bahn B).
    meta = {"combo_mult": combo_mult, "active_triggers": active_triggers,
            "ki_sentiment_source": _ki_sentiment_source}
    return total, drivers, confidence, meta


# ── E-Mail-Versand ────────────────────────────────────────────────────────────

def send_alert(
    ticker: str,
    score: int,
    drivers: list[str],
    yf_data: dict,
    reddit: dict,
    news: list[str],
    upcoming_event: str | None = None,
    insider: dict | None = None,
    confidence: int = 0,
    n_types: int = 0,
) -> bool:
    mail_to   = os.environ.get("MAIL_TO", "").strip()
    mail_pass = os.environ.get("MAIL_PASSWORD", "").strip()
    mail_from = os.environ.get("MAIL_FROM", mail_to).strip()

    if not mail_to or not mail_pass:
        log.warning("MAIL_TO / MAIL_PASSWORD nicht gesetzt — kein E-Mail für %s.", ticker)
        return False

    uhrzeit   = now_berlin().strftime("%H:%M")
    prefix    = "⚡⚡" if score >= ALERT_THRESHOLD_STRONG else "⚡"
    subject   = f"{prefix} Squeeze-Alert — {ticker} — Score {score}/100 — {uhrzeit}"

    chg     = yf_data.get("chg_pct", 0.0)
    rvol_4d = yf_data.get("rvol_4d", 0.0)
    price   = yf_data.get("price", 0.0)
    sign  = "+" if chg >= 0 else ""
    top_headline = news[0] if news else "—"
    driver_str   = " + ".join(drivers) if drivers else "—"
    sentiment    = reddit.get("sentiment", 0.0)
    rc           = reddit.get("count", 0)

    event_block = (
        f"⚠️  Wichtiger Termin: {upcoming_event} — erhöhtes Squeeze-Potential\n\n"
        if upcoming_event else ""
    )

    insider_block = ""
    if insider and insider.get("count", 0) > 0:
        ic         = insider["count"]
        csuite_str = " (C-Suite)" if insider.get("csuite") else ""
        insider_block = (
            f"🏦 Insider-Käufe:   {ic} in den letzten {INSIDER_LOOKBACK_DAYS} Tagen"
            f"{csuite_str}\n\n"
        )

    conf_line = (
        f"Konfidenz:        {confidence}% ({n_types} von {MAX_SIGNAL_TYPES} Signaltypen aktiv)\n"
        if confidence > 0 else ""
    )

    body = (
        f"{prefix} SQUEEZE-ALERT: {ticker}\n"
        f"{'=' * 55}\n\n"
        f"{event_block}"
        f"{insider_block}"
        f"Score:            {score}/100\n"
        f"{conf_line}"
        f"Treiber:          {driver_str}\n\n"
        f"Kurs:             ${price:.2f}  ({sign}{chg:.1f}% heute)\n"
        f"Rel. Volumen:     {rvol_4d:.1f}×\n"
        f"Reddit:           {rc} Erwähnungen | Sentiment {sentiment:+.2f}\n"
        f"Neueste Meldung:  {top_headline}\n\n"
        f"→ Website: {PWA_URL}\n\n"
        f"---\n"
        f"Cooldown: {ALERT_COOLDOWN_HOURS}h zwischen zwei Alerts je Aktie."
    )

    msg = MIMEMultipart()
    msg["From"]    = mail_from
    msg["To"]      = mail_to
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    try:
        with smtplib.SMTP("smtp.gmail.com", 587) as srv:
            srv.ehlo()
            srv.starttls()
            srv.login(mail_from, mail_pass)
            srv.sendmail(mail_from, [mail_to], msg.as_string())
        log.info("✉ Alert gesendet: %s Score=%d", ticker, score)
        return True
    except Exception as exc:
        log.error("E-Mail Fehler %s: %s", ticker, exc)
        return False


def send_ntfy_alert(ticker: str, ki_score: int, drivers,
                    production_score: float | None = None,
                    monster_score: float | None = None) -> None:
    """ntfy.sh Push-Notification — parallel zur E-Mail. Fail-soft.

    ``ki_score`` ist der KI-Signal-Score aus ``compute_signal``.
    ``production_score`` ist der Setup-Score aus ``score_history.json``.
    ``monster_score`` ist die kombinierte Bewertung (siehe ``_monster_score``).

    Body-Format (reine EREIGNIS-Anzeige, ab 06.08.2026):
      ``{ticker} — anstehendes Earnings-Ereignis, kein Squeeze-Signal · drivers``
    Die Score-Argumente (``ki_score`` / ``production_score`` / ``monster_score``)
    werden **nicht mehr gerendert** — sie haben keine Push-Schwelle (der Auslöser
    ist rein Earnings-Nähe, siehe Aufrufstelle) und wurden als Kaufsignal-Stärke
    fehlgelesen. Signatur bleibt für Aufrufer-Kompatibilität erhalten.

    Topic leer oder ``NTFY_ENABLED=False`` → no-op (graceful skip).

    ``PUSH_EARNINGS_IMMEDIATE_NTFY_ENABLED=False`` (Easy-Entscheid 06.09.2026,
    Push-Gating unvalidierter Trading-Signale) → no-op, KEIN HTTP-Call. Die
    Aufrufstelle (Earnings-Sofort-Pfad in ``main()``) berechnet weiterhin
    Auslöse-Bedingung + ``_record_push``-Audit-Eintrag unverändert — nur der
    Versand selbst entfällt.
    """
    if not PUSH_EARNINGS_IMMEDIATE_NTFY_ENABLED:
        return
    if not NTFY_ENABLED or not NTFY_TOPIC:
        return
    if isinstance(drivers, list):
        drivers_str = " + ".join(drivers) if drivers else "—"
    else:
        drivers_str = str(drivers) if drivers else "—"
    # Reine EREIGNIS-Anzeige: dieser Push meldet ein anstehendes Earnings-Ereignis,
    # KEIN Squeeze-Kaufsignal. Score-Argumente werden bewusst nicht mehr gerendert
    # (keine Push-Schwelle; sie wurden nachts als Signal-Stärke fehlgelesen —
    # IONQ 06.08.2026). Kein Raketen-Emoji (las sich als Kaufsignal).
    body = (f"{ticker} — anstehendes Earnings-Ereignis, kein Squeeze-Signal · "
            f"{drivers_str}")
    try:
        requests.post(
            f"https://ntfy.sh/{NTFY_TOPIC}",
            data=body.encode("utf-8"),
            headers={
                "Title": f"Earnings-Alert: {ticker}",
                "Priority": "high",
                "Tags": "calendar",
            },
            timeout=5,
        )
    except Exception as exc:
        log.warning("ntfy push fehlgeschlagen für %s: %s", ticker, exc)


def _anomaly_is_on_cooldown(key: str, state: dict,
                             hours: float = None) -> bool:
    """Cooldown-Check für Anomalie-Push.

    ``hours`` überschreibt die Default-Dauer ``ANOMALY_COOLDOWN_HOURS`` —
    z. B. nutzt der EDGAR-Trigger ``EDGAR_COOLDOWN_HOURS = 24``. State-
    File geteilt mit anderen Cooldowns; Kollisionen via Key-Prefix
    ``anomaly_<trigger>_<ticker>`` ausgeschlossen.
    """
    if hours is None:
        hours = ANOMALY_COOLDOWN_HOURS
    ts = (state.get("cooldowns") or {}).get(key)
    if not ts:
        return False
    try:
        last = datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return False
    return (now_berlin() - last).total_seconds() < hours * 3600


def _anomaly_set_cooldown(key: str, state: dict) -> None:
    state.setdefault("cooldowns", {})[key] = now_berlin().isoformat()


# ── Phase 2 Exit-Push-Cooldown-Infrastruktur (Stufe 3a/3) ────────────────────
# KEIN Push-Versand in dieser Stufe — nur Cooldown-Verwaltung wird vorbereitet.
# Drei Push-Klassen, ihre Cooldown-Dauern und Key-Schemas sind dokumentiert;
# die Helper sind angelegt aber NIRGENDWO aufgerufen. Aktivierung erfolgt in
# Stufe 3b/3c nach 2-3 Tagen UI-Verifikation der Stufen 1/2a/2b-1/2b-2/2b-3.
#
# Storage in agent_state.json["exit_cooldowns"] (separater Sub-Key, kollisions-
# sicher zu state["cooldowns"] der Anomaly-/Agent-Classic-Pfade — Cleanup über
# Prefix-Filter ohne Vermischung).
#
# Key-Schema:
#   exitp2_escalation_<TICKER>
#       Eskalations-Push bei exit_pressure > 75. Geplant: KEIN zeitbasierter
#       Cooldown — Trigger nur on threshold-cross (once-per-cross via
#       Vergleich mit voriger pressure aus app_data.json).
#   exitp2_warning_<TICKER>
#       Warnungs-Push bei exit_pressure 55..75. Geplant: 12h Cooldown.
#   exitp2_trigger_<TICKER>_<TRIGGER_NAME>
#       Einzelner Crit-Trigger (auch wenn Composite < 55). Geplant: 24h
#       Cooldown pro (Ticker × Trigger). TRIGGER_NAME ∈ score_decay /
#       profit_lock / overheated / setup_erosion / catalyst / trend_break.
#
# Hours-Werte werden als Parameter durchgereicht, NICHT als Modul-Konstanten —
# erst in Stufe 3b verbindlich gesetzt.

def _exit_cooldown_active(state: dict, key: str, hours: float) -> bool:
    """Prüft, ob ``key`` in ``state["exit_cooldowns"]`` jünger als ``hours``
    ist. Fail-soft: bei fehlendem Sub-Dict, fehlendem Key oder unparsebarem
    Timestamp → ``False`` (= Cooldown nicht aktiv). In Stufe 3a aber ohnehin
    nicht aufgerufen — die Funktion existiert für die spätere Push-Logik.
    """
    cd = state.get("exit_cooldowns") or {}
    ts = cd.get(key)
    if not ts:
        return False
    try:
        last = datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return False
    return (now_berlin() - last).total_seconds() < hours * 3600


def _exit_cooldown_set(state: dict, key: str,
                        ts: datetime | None = None) -> None:
    """Setzt Cooldown-Timestamp für ``key``. ``ts`` default = now_berlin().
    ``state["exit_cooldowns"]`` wird via ``setdefault`` lazy initialisiert —
    keine separate Schema-Migration in load_state nötig.
    """
    if ts is None:
        ts = now_berlin()
    state.setdefault("exit_cooldowns", {})[key] = ts.isoformat()


# ── Exit-Push-Dedupe (Flanke + Tages-Cap, 23.07.2026) ────────────────────────
# ERSETZT die zeitbasierten _exit_cooldown_*-Drosseln für Warnung/Trigger. Ziel
# (Easy): „EINMAL pro Ticker gewarnt ist genug gewarnt." Persistiert in
# state["exit_push_dedupe"][ticker] (Sub-Dict in agent_state.json, analog
# state["exit_cooldowns"] — gleicher load_state/save_state-Pfad, gleiche
# Last-Write-Wins-Race-Semantik wie push_history/exit_cooldowns).
#
# Pro-Ticker-Schema:
#   {"last_active":    [sortierte aktive Komponenten: crit-Trigger-Namen
#                       + "__warning__" wenn 55..75],   # Flanken-Vergleich
#    "last_push_date": "YYYY-MM-DD" (ET-ISO Handelstag des letzten Pushes),
#    "esc_alerted":    bool (Eskalation gefeuert, seither nicht < 75 gefallen),
#    "updated":        Berlin-ISO-Timestamp (fürs Pruning)}
#
# FAIL-SAFE (nicht verhandelbar): fehlt/korrupt der State → _exit_dedupe_get
# liefert {} → prev_active leer → jede aktive Komponente ist „frische Flanke" →
# PUSH. Lieber doppelt als verschluckt.

def _exit_dedupe_get(state: dict, ticker: str) -> dict:
    """Pro-Ticker-Dedupe-State, fail-soft. Jede Anomalie (kein Dict, kaputter
    Eintrag) → leeres Dict = „keine Vorgeschichte" → alles ist frische Flanke."""
    try:
        d = state.get("exit_push_dedupe") or {}
        e = d.get(ticker)
        return e if isinstance(e, dict) else {}
    except Exception:
        return {}


def _exit_dedupe_set(state: dict, ticker: str, *, last_active,
                     last_push_date, esc_alerted,
                     ts: datetime | None = None) -> None:
    """Schreibt den Pro-Ticker-Dedupe-State. ``state["exit_push_dedupe"]`` wird
    via setdefault lazy initialisiert (keine load_state-Migration nötig)."""
    if ts is None:
        ts = now_berlin()
    # Container-Coercion: ist state["exit_push_dedupe"] korrupt (kein Dict), neu
    # aufbauen statt zu crashen — der einzelne verlorene Alt-State ist harmlos
    # (nächste Flanke pusht ohnehin), ein Crash würde die ganze Pipeline reißen.
    d = state.get("exit_push_dedupe")
    if not isinstance(d, dict):
        d = {}
        state["exit_push_dedupe"] = d
    d[ticker] = {
        "last_active":    sorted(last_active),
        "last_push_date": last_push_date,
        "esc_alerted":    bool(esc_alerted),
        "updated":        ts.isoformat(),
    }


def _exit_dedupe_prune(state: dict, max_days: int = EXIT_PUSH_DEDUPE_PRUNE_DAYS,
                       now: datetime | None = None) -> None:
    """Entfernt Dedupe-Einträge, die seit > ``max_days`` nicht aktualisiert
    wurden — deckt geschlossene Positionen ab (Ticker verschwindet aus
    app_data["positions"], wird nicht mehr getouched → altert raus). Fail-soft:
    unparsebarer/fehlender ``updated`` → Eintrag wird gedroppt (konservativ:
    lieber State neu aufbauen = frische Flanke = Push, als stale hüten)."""
    d = state.get("exit_push_dedupe")
    if not isinstance(d, dict):
        return
    cutoff = (now or now_berlin()) - timedelta(days=max_days)
    for tk in list(d.keys()):
        e = d.get(tk)
        u = e.get("updated") if isinstance(e, dict) else None
        try:
            if not u or datetime.fromisoformat(u) < cutoff:
                del d[tk]
        except (TypeError, ValueError):
            del d[tk]


def process_exit_signals(app_data: dict, state: dict,
                         now: datetime | None = None) -> None:
    """Phase 2 Exit-Push-Pipeline mit Flanken-/Tages-Cap-Dedupe (23.07.2026).

    Liest ``exit_state`` aus ``app_data["positions"]`` (vom Daily-Run via
    generate_report._build_phase2_positions_payload geschrieben) und sendet —
    pro Ticker, **gebündelt und dedupliziert** — ntfy-Pushes via
    ``_send_exit_p2_push``. Audit-Spur als ``print()`` auf stdout
    (Workflow-Log): ``[exit_p2] SENT|SKIP|FAIL <klasse> <ticker>: …``.

    **Dedupe (Easy 23.07.2026, „EINMAL gewarnt ist genug"):** Der frühere
    Zustand feuerte Warnung alle 12h und jeden Crit-Trigger alle 24h einzeln —
    derselbe anhaltende Trigger produzierte täglich neue Pushes (Flut). Jetzt:

      - **Zwei Kanäle, zwei Drosseln:**
        * **Bundle-Kanal** (Warnung 55..75 + alle Crit-Trigger < 75): max **1
          gebündelter Push pro Ticker pro US-Handelstag**, und nur beim
          **Flanken-Übergang inaktiv→aktiv** (nicht bei anhaltendem Zustand).
          Mehrere gleichzeitig aktive Trigger → EIN Push, der alle nennt. Ein
          weiterer Trigger-Typ am selben Tag → kein neuer Push (Tages-Cap; der
          Zustand steht im Report). Neuer Handelstag + frische Flanke → wieder
          scharf.
        * **Eskalations-Kanal** (pressure > 75): once-per-band-episode. Feuert
          beim Cross ``prev_exit_pressure <= 75 < pressure`` **und** solange die
          Position seit dem letzten Eskalations-Push nicht wieder < 75 gefallen
          ist (``esc_alerted``-Flanke, per Tick persistiert — verhindert den
          Per-Tick-Repeat zwischen Daily-Runs). **Durchbricht bewusst den
          Tages-Cap** (Easy-Entscheid 23.07.): eine echte Eskalation ist selten,
          selbst-limitiert und das dringendste Signal — darf nicht von einer
          milderen Warnung am selben Tag geschluckt werden.

      - **State:** ``state["exit_push_dedupe"][ticker]`` (siehe Helper oben).
        Fail-safe: fehlt/korrupt → jede aktive Komponente = frische Flanke =
        Push. Pruning geschlossener Positionen nach
        ``EXIT_PUSH_DEDUPE_PRUNE_DAYS``.

    Severity steuert ntfy-Priority + Tag (siehe ``_send_exit_p2_push``):
    escalation > trigger > warning.

    Markt-Gate (Fix B, 21.06.2026): Exit-Pushes feuern NUR an US-Handelstagen.
    An Wochenenden UND US-Feiertagen (``config.US_MARKET_HOLIDAYS``) wird die
    GESAMTE Pipeline übersprungen — an einem Nicht-Handelstag ist kein Exit
    handelbar, jeder Push wäre reiner Lärm (Alarm-Müdigkeit). ``now`` ist für
    deterministische Tests injizierbar; Default = aktuelle Zeit. Der Cron läuft
    24/7 (``17 * * * *``) ohne Wochentags-Filter, daher MUSS das Gate hier
    sitzen. Anomaly-/EDGAR-Pushes laufen über ``detect_anomalies`` (separater
    Pfad) und sind von diesem Gate NICHT betroffen. Der Validity-Gate (Fix A):
    nur ``crit=True AND available=True``-Trigger zählen als aktiv.
    """
    _n = now or datetime.now(timezone.utc)
    if _n.tzinfo is None:
        _n = _n.replace(tzinfo=timezone.utc)
    now_et = _n.astimezone(EASTERN)
    today_iso = now_et.date().isoformat()
    if now_et.weekday() >= 5 or today_iso in US_MARKET_HOLIDAYS:
        print(f"[exit_p2] SKIP all: non-trading-day "
              f"({today_iso}, weekday={now_et.weekday()})")
        return
    positions = (app_data or {}).get("positions") or {}
    if not positions:
        return
    # Stale-Prune (geschlossene Positionen altern raus, siehe _exit_dedupe_prune).
    _exit_dedupe_prune(state, now=now_berlin())
    for ticker, p in positions.items():
        if not isinstance(p, dict):
            continue
        # Opt-Out für Halt-Strategien (18.05.2026): positions[ticker].
        # no_exit_alerts=True → alle Phase-2-Exit-Pushes (Eskalation,
        # Warnung, Trigger) komplett unterdrücken. Wert kommt via
        # _build_phase2_positions_payload aus dem Gist-Eintrag in
        # app_data["positions"][ticker]. Default False / fehlend →
        # bestehendes Verhalten.
        if p.get("no_exit_alerts", False):
            print(f"[exit_p2] SKIP all {ticker}: no_exit_alerts=True")
            continue
        exit_state = p.get("exit_state")
        if not isinstance(exit_state, dict):
            continue
        pressure = exit_state.get("exit_pressure")
        try:
            pressure_v = float(pressure) if pressure is not None else None
        except (TypeError, ValueError):
            pressure_v = None
        triggers = exit_state.get("triggers") or {}

        # ── aktive Komponenten ablesen ──────────────────────────────────────
        # Validity-Gate (Fix A, 21.06.2026): nur crit=True AND available=True
        # zählt als aktiver Trigger. ASYMMETRIE-HINWEIS (bewusst, NICHT
        # angleichen): drei Konsumenten von ``available`` haben unterschiedliche
        # Absent-Defaults — (1) dieser Push-Pfad STRIKT (absent → suppress,
        # ``is not True``) gegen Push-Spam aus Altbestand (Juneteenth-Schreiber:
        # trend_break crit=True, available absent, details.price=None);
        # (2) Composite-Pressure (_compute_exit_state, generate_report.py)
        # LIBERAL (``.get(..., True)``); (3) Frontend buildPositionStatus
        # (``=== false``). Beim Refactor je Rolle lassen.
        crit_triggers = sorted(
            tname for tname, t in triggers.items()
            if isinstance(t, dict) and t.get("crit") is True
            and t.get("available") is True
        )
        in_warning = (pressure_v is not None
                      and EXIT_PUSH_WARNING_THRESHOLD_LOW <= pressure_v
                      <= EXIT_PUSH_WARNING_THRESHOLD_HIGH)
        in_esc_band = (pressure_v is not None
                       and pressure_v > EXIT_PUSH_ESCALATION_THRESHOLD)

        # ── Dedupe-State lesen (fail-safe: leer → alles frische Flanke) ──────
        d = _exit_dedupe_get(state, ticker)
        prev_active = set(d.get("last_active") or [])
        last_push_date = d.get("last_push_date")
        esc_alerted_prev = bool(d.get("esc_alerted", False))

        # Bundle-Komponenten (Warnung + Crit-Trigger); "__warning__" ist ein
        # Pseudo-Marker, damit der Flanken-Vergleich Warnung wie einen Trigger
        # behandelt. Bei >75 ist in_warning=False → dort trägt der Eskalations-
        # Kanal; Crit-Trigger < 75 bleiben Bundle-Sache.
        current_active = set(crit_triggers)
        if in_warning:
            current_active.add("__warning__")

        new_last_push_date = last_push_date
        new_esc_alerted = esc_alerted_prev

        # ── Kanal 1: Eskalation (uncapped, once-per-band-episode) ───────────
        # Cross ``prev_exit_pressure <= 75 < pressure`` (prev vom Daily-Run) UND
        # noch nicht in dieser Band-Episode alarmiert (esc_alerted-Flanke, per
        # Tick persistiert → kein Per-Tick-Repeat zwischen Daily-Runs). prev
        # None/über Schwelle → kein Cross (Guard gegen Eskalation auf frisch
        # eröffneter Über-Schwelle-Position). Durchbricht den Tages-Cap.
        esc_fired = False
        if in_esc_band:
            prev_raw = exit_state.get("prev_exit_pressure")
            try:
                prev_v = float(prev_raw) if prev_raw is not None else None
            except (TypeError, ValueError):
                prev_v = None
            esc_cross = (prev_v is not None
                         and prev_v <= EXIT_PUSH_ESCALATION_THRESHOLD)
            if esc_cross and not esc_alerted_prev:
                body = (f"🚨 Exit-Eskalation {ticker}: pressure "
                        f"{prev_v:.0f}→{pressure_v:.0f}/100")
                if crit_triggers:
                    body += f" · Trigger: {', '.join(crit_triggers)}"
                _ok = _send_exit_p2_push(ticker, body, severity="escalation")
                _record_push(state, ticker, kind="exit_p2",
                             severity="escalation",
                             trigger=(",".join(crit_triggers) or None),
                             body=body, success=_ok)
                if _ok:
                    esc_fired = True
                    new_esc_alerted = True
                    new_last_push_date = today_iso
                    print(f"[exit_p2] SENT escalation {ticker}: "
                          f"pressure {prev_v:.0f}→{pressure_v:.0f} "
                          f"triggers={crit_triggers}")
                else:
                    # Fail-soft: kein esc_alerted → nächster Tick retried.
                    print(f"[exit_p2] FAIL escalation {ticker}: send_failed")
            elif esc_cross:
                print(f"[exit_p2] SKIP escalation {ticker}: already_alerted "
                      f"(band-episode, pressure={pressure_v:.0f})")
            else:
                print(f"[exit_p2] SKIP escalation {ticker}: no_cross "
                      f"(prev={exit_state.get('prev_exit_pressure')}, "
                      f"now={pressure_v:.0f})")
        else:
            # Unter 75 → Band verlassen → esc_alerted-Flanke zurücksetzen,
            # damit ein späterer erneuter Cross wieder feuern darf.
            new_esc_alerted = False

        # ── Kanal 2: Bundle (Warnung + Crit-Trigger, Tages-Cap + Flanke) ────
        # Läuft NICHT, wenn die Eskalation diesen Tick bereits alarmiert hat
        # (sie deckt den Ticker ab). Sonst: 1 gebündelter Push pro Ticker pro
        # Handelstag, nur beim Flanken-Übergang inaktiv→aktiv.
        if not esc_fired and current_active:
            fresh_edge = bool(current_active - prev_active)
            pushed_today = (last_push_date == today_iso)
            if pushed_today:
                print(f"[exit_p2] SKIP bundle {ticker}: day_cap "
                      f"(active={sorted(current_active)})")
            elif not fresh_edge:
                print(f"[exit_p2] SKIP bundle {ticker}: sustained "
                      f"(active={sorted(current_active)}, no new edge)")
            else:
                # Severity: Crit-Trigger → "trigger" (höhere ntfy-Prio) vor
                # reiner Warnung. Body bündelt alle aktiven Komponenten.
                if crit_triggers:
                    parts = [f"{', '.join(crit_triggers)} crit"]
                    if in_warning:
                        parts.append(f"Warnung pressure {pressure_v:.0f}/100")
                    body = f"🔻 Exit-Signale {ticker}: " + " · ".join(parts)
                    severity = "trigger"
                    trig_field = ",".join(crit_triggers)
                else:
                    body = f"⚠️ Exit-Warnung {ticker}: pressure {pressure_v:.0f}/100"
                    severity = "warning"
                    trig_field = None
                _ok = _send_exit_p2_push(ticker, body, severity=severity)
                _record_push(state, ticker, kind="exit_p2",
                             severity=severity, trigger=trig_field,
                             body=body, success=_ok)
                if _ok:
                    new_last_push_date = today_iso
                    print(f"[exit_p2] SENT bundle {ticker}: {severity} "
                          f"active={sorted(current_active)}")
                else:
                    # Fail-soft: last_push_date NICHT gesetzt → nächster Tick
                    # sieht dieselbe frische Flanke → Retry. last_active wird
                    # unten trotzdem NICHT auf current_active gehoben (siehe).
                    print(f"[exit_p2] FAIL bundle {ticker}: send_failed")
                    # Bei Send-Fehler die Flanke offen halten: prev_active
                    # unverändert lassen, damit fresh_edge nächsten Tick greift.
                    current_active = prev_active

        # ── State persistieren (immer, für konsistente Flanken-Verfolgung) ──
        _exit_dedupe_set(state, ticker, last_active=current_active,
                         last_push_date=new_last_push_date,
                         esc_alerted=new_esc_alerted)


def _send_anomaly_ntfy(ticker: str, body: str) -> bool:
    """Single-shot ntfy.sh Push für Anomalie-Trigger. Fail-soft.

    ``PUSH_ANOMALY_NTFY_ENABLED=False`` (Easy-Entscheid 06.09.2026, Push-
    Gating unvalidierter Trading-Signale) → no-op, KEIN HTTP-Call — gilt für
    ALLE 7 Anomalie-Trigger inkl. ``conviction_high`` (das ist NICHT das
    separate Conviction-Gating aus ``ANOMALY_CONVICTION_MIN_THRESHOLD``,
    sondern ein zusätzlicher, davor liegender Master-Schalter). Der Aufrufer
    (``detect_anomalies()``-Loop in ``main()``) berechnet Trigger/Cooldown/
    ``_record_push``-Audit unverändert weiter — der Rückgabewert ``False``
    propagiert exakt wie ein Netzwerk-Fehlschlag (kein Cooldown gesetzt,
    Retry beim nächsten Tick), keine separate Code-Verzweigung nötig.
    """
    if not PUSH_ANOMALY_NTFY_ENABLED:
        return False
    if not NTFY_ENABLED or not NTFY_TOPIC:
        return False
    try:
        requests.post(
            f"https://ntfy.sh/{NTFY_TOPIC}",
            data=body.encode("utf-8"),
            headers={
                "Title":    f"Anomaly: {ticker}",
                "Priority": "high",
                "Tags":     "warning",
            },
            timeout=5,
        )
        return True
    except Exception as exc:
        log.warning("ntfy anomaly push fehlgeschlagen für %s: %s", ticker, exc)
        return False


def _send_exit_p2_push(ticker: str, body: str, severity: str = "trigger") -> bool:
    """Single-shot ntfy.sh Push für Phase-2-Exit-Signale (Stufe 3b-2+).

    Spiegelt ``_send_anomaly_ntfy`` strukturell — gleiches NTFY_TOPIC,
    nutzt aber eigenen Title ``Exit-Signal: TICKER`` damit die
    Notification auf dem Handy klar als Exit-Trigger erkennbar ist
    (separates Mental-Model zum Anomaly-Push).

    ``severity`` (Stufe 3b-3b) steuert ntfy-Priority + Tag pro Klasse:
      - ``escalation`` → ``urgent`` + ``rotating_light``
      - ``warning``    → ``high``   + ``warning``
      - ``trigger``    → ``high``   + ``rotating_light`` (default,
                         identisch zum 3b-2-Verhalten)

    Fail-soft: bei NTFY-Disabled oder POST-Fehler returnt False, der
    Aufrufer setzt dann KEINEN Cooldown — nächster Tick versucht erneut.

    ``PUSH_EXIT_P2_NTFY_ENABLED=False`` (Easy-Entscheid 06.09.2026, Push-
    Gating unvalidierter Trading-Signale) → no-op, KEIN HTTP-Call — gilt für
    BEIDE Kanäle (Bundle/Warnung UND Eskalation, beide rufen diese Funktion).
    ``process_exit_signals()`` berechnet ``exit_state``/Dedupe-Flanken/
    ``_record_push``-Audit unverändert weiter; der Rückgabewert ``False``
    propagiert exakt wie ein Netzwerk-Fehlschlag (Flanke bleibt offen,
    kein ``esc_alerted``/``last_push_date``-Fortschritt, Retry beim
    nächsten Tick) — keine separate Code-Verzweigung nötig.
    """
    if not PUSH_EXIT_P2_NTFY_ENABLED:
        return False
    if not NTFY_ENABLED or not NTFY_TOPIC:
        return False
    if severity == "escalation":
        priority, tags = "urgent", "rotating_light"
    elif severity == "warning":
        priority, tags = "high", "warning"
    else:  # "trigger" — Default, behält 3b-2-Verhalten bei.
        priority, tags = "high", "rotating_light"
    try:
        requests.post(
            f"https://ntfy.sh/{NTFY_TOPIC}",
            data=body.encode("utf-8"),
            headers={
                "Title":    f"Exit-Signal: {ticker}",
                "Priority": priority,
                "Tags":     tags,
            },
            timeout=5,
        )
        return True
    except Exception as exc:
        log.warning("ntfy exit-p2 push fehlgeschlagen für %s: %s", ticker, exc)
        return False


def _relative_time(filed_iso: str) -> str:
    """„vor 2h"/„vor 3d"-Format für Filing-Alter im Push-Text. Leere
    Rückgabe bei jedem Parsing-Fehler."""
    try:
        filed_at = datetime.fromisoformat(filed_iso.replace("Z", "+00:00"))
        if filed_at.tzinfo is None:
            filed_at = filed_at.replace(tzinfo=timezone.utc)
        delta = datetime.now(timezone.utc) - filed_at
        h = int(delta.total_seconds() // 3600)
        if h < 1:
            return "<1h"
        if h < 24:
            return f"vor {h}h"
        return f"vor {h // 24}d"
    except (TypeError, ValueError, AttributeError):
        return ""


def fetch_edgar_filings(top10: list[dict]) -> list[dict] | None:
    """SEC EDGAR SC 13D/13G Filings auf die aktuellen Top-10 Ticker.

    Args:
        top10: Liste der aktuellen Top-10 Stock-Dicts mit ``ticker`` und
               ``company_name``. Filings werden nur zurückgegeben, wenn der
               Subject-Company-Name (Substring, case-insensitive) im Atom-
               Entry-Title oder die Ticker-Abkürzung im Title vorkommt.

    Returns (16.05.2026, Tier-3-success_check-Recalibration):
        * Liste ``[{ticker, filing_type, filer, filed_at, url}, ...]``
          — Filings im Lookback-Fenster gefunden.
        * Leere Liste ``[]`` — Fetch erfolgreich, keine 13D/G-Filings
          (LEGITIM, z. B. Wochenende).
        * None — Provider-Fehler: HTTP 4xx/5xx/Timeout/Parse-Error,
          EDGAR_FILINGS_ENABLED=False oder leeres top10. Wrapper
          klassifiziert als fail.

    Niemals raise — Caller darf das Ergebnis direkt prüfen.
    """
    if not EDGAR_FILINGS_ENABLED or not top10:
        # Disabled-Pfad: kein Call gemacht → klassifiziert nicht als fail.
        # Aber: Caller-Pipeline erwartet iterable. Wir geben [] zurück
        # statt None — der instrument_provider_call-Wrapper sieht "kein
        # raise + result=[]", success_check=lambda r: r is not None
        # → success. Damit zählt der ENABLED-Fall NICHT als fail.
        return []

    try:
        # User-Agent zur Laufzeit aus dem GitHub-Secret EDGAR_USER_AGENT lesen
        # (analog zu POSITIONS_JSON / NTFY_TOPIC). Default-Fallback ist
        # generisch — funktioniert für Tests, SEC blockt aber bei produktiven
        # Aufrufen ohne korrekten Kontakt-Header.
        ua = os.environ.get(
            "EDGAR_USER_AGENT",
            "Squeeze Report contact@example.com",
        )
        headers = {
            "User-Agent": ua,
            "Accept":     "application/atom+xml, application/xml",
        }
        resp = requests.get(EDGAR_RSS_URL, headers=headers,
                            timeout=EDGAR_HTTP_TIMEOUT)
        if resp.status_code != 200:
            log.warning("EDGAR fetch HTTP %d (User-Agent? Rate-Limit?)",
                        resp.status_code)
            return None       # echter Fail
    except Exception as exc:
        # Bewusst breit gefasst — fail-soft hat Vorrang vor Diagnose-
        # Granularität. SEC-Probleme dürfen den ki_agent-Run niemals
        # blockieren.
        log.warning("EDGAR fetch failed: %s", exc)
        return None           # echter Fail

    try:
        root = ET.fromstring(resp.content)
    except ET.ParseError as exc:
        log.warning("EDGAR parse failed: %s", exc)
        return None           # echter Fail

    ns = {"a": "http://www.w3.org/2005/Atom"}
    cutoff = datetime.now(timezone.utc) - timedelta(hours=EDGAR_LOOKBACK_HOURS)

    # Ticker-Lookup-Tabelle: Substring des Company-Namens → Ticker. Ergänzt
    # durch Ticker-Abkürzung in spaces (z. B. " INDI ") für Symbol-Mention.
    top10_meta = []
    for s in top10:
        t = (s.get("ticker") or "").strip()
        c = (s.get("company_name") or "").strip().lower()
        if t:
            top10_meta.append((t, c))

    results: list[dict] = []
    for entry in root.findall("a:entry", ns):
        try:
            title_el = entry.find("a:title", ns)
            if title_el is None or not title_el.text:
                continue
            title = title_el.text.strip()
            title_l = title.lower()

            # Filing-Type aus Title oder <category term="...">
            filing_type = ""
            cat_el = entry.find("a:category", ns)
            if cat_el is not None:
                filing_type = (cat_el.get("term") or "").strip()
            if not filing_type:
                m = re.search(r"\bSC\s*13[DG](?:/A)?\b", title, re.I)
                if m:
                    filing_type = m.group(0).upper().replace("  ", " ")
            if not filing_type or "13" not in filing_type or "SC" not in filing_type.upper():
                continue
            filing_type = re.sub(r"\s+", " ", filing_type).upper()

            # Datum
            upd_el = entry.find("a:updated", ns)
            if upd_el is None or not upd_el.text:
                continue
            try:
                filed_at = datetime.fromisoformat(
                    upd_el.text.strip().replace("Z", "+00:00"))
            except (ValueError, TypeError):
                continue
            if filed_at.tzinfo is None:
                filed_at = filed_at.replace(tzinfo=timezone.utc)
            if filed_at < cutoff:
                continue

            # Ticker-Match: Company-Name Substring oder Ticker-Token im Title.
            matched = None
            for tk, comp in top10_meta:
                if comp and comp in title_l:
                    matched = tk
                    break
                # Ticker-Token nur als ganzes Wort
                if tk and re.search(rf"\b{re.escape(tk)}\b", title, re.I):
                    matched = tk
                    break
            if not matched:
                continue

            # Filer-Heuristik: SEC-Atom-Titles schreiben oft
            # "SC 13G - SOMECOMPANY - FILER" oder enthalten den Filer in ()
            filer = ""
            sum_el = entry.find("a:summary", ns)
            sum_txt = (sum_el.text or "") if sum_el is not None else ""
            fm = re.search(r"\(([^)]+)\)\s*$", title)
            if fm:
                filer = fm.group(1).strip()
            if not filer and sum_txt:
                fm2 = re.search(r"Filer:\s*([^\n<]+)", sum_txt, re.I)
                if fm2:
                    filer = fm2.group(1).strip()

            link_el = entry.find("a:link", ns)
            url = link_el.get("href") if link_el is not None else ""

            results.append({
                "ticker":      matched,
                "filing_type": filing_type,
                "filer":       filer,
                "filed_at":    filed_at.isoformat(),
                "url":         url,
            })
        except Exception:
            # Pro-Entry-Fehler nicht den ganzen Fetch killen.
            continue

    log.info("EDGAR: %d Filings auf Top-10 in letzten %dh",
             len(results), EDGAR_LOOKBACK_HOURS)
    return results


def detect_anomalies(ticker: str, signal: dict, prev_signal: dict | None,
                     app_data: dict,
                     edgar_filings: list[dict] | None = None,
                     prev_conviction_scores: dict | None = None) -> list[dict]:
    """Erkennt acht Anomalie-Trigger pro Ticker.

    Argumente:
      • ``signal``      — aktuelles ``new_signals[ticker]``-Dict (dieser Run)
      • ``prev_signal`` — vorheriges Signal aus ``old_sigs.get(ticker)``
                          (vorletzter Run, für RVOL-vs-Vortag-Vergleich)
      • ``edgar_filings`` — optional, einmal pro Run von
                          ``fetch_edgar_filings(top10)`` gefetcht. Pro
                          Anomaly-Eintrag werden ``cooldown_key`` und
                          ``cooldown_hours`` gesetzt (überschreiben Default
                          ``ANOMALY_COOLDOWN_HOURS``).
      • ``app_data``    — kompletter ``app_data.json``-Dict (für
                          ``setup_scores``/``monster_scores``/``score_history``/
                          ``gap_states``/``conviction_scores``)
      • ``prev_conviction_scores`` — Snapshot der ``conviction_scores``-
                          Werte aus dem vorigen Run (aus
                          ``agent_state["prev_conviction_scores"]``). Wird
                          für das Threshold-Crossing der ``conviction_high``-
                          Anomalie benötigt — Sustained-High (prev ≥ Schwelle)
                          feuert NICHT erneut.

    Returns: Liste von ``{trigger, severity, message}``-Dicts. Jeder Eintrag
    löst einen separaten Push mit eigenem Cooldown aus. Mehrere Anomalien
    gleichen Tickers in einem Run sind möglich (z. B. RVOL-Explosion plus
    Score-Sprung).
    """
    out: list[dict] = []
    if not ANOMALY_TRIGGERS_ENABLED:
        return out

    setup_today  = (app_data.get("setup_scores")   or {}).get(ticker)
    # monster_score-Read entfernt (13.07.2026): kein monster_backup-Push mehr.
    gap_meta     = (app_data.get("gap_states")     or {}).get(ticker) or {}
    ki_score     = signal.get("score") or 0
    drivers_str  = signal.get("drivers") or ""

    setup_str = (f"Setup {setup_today:.0f}"
                 if isinstance(setup_today, (int, float)) else "Setup —")

    # a) RVOL-Explosion (4d-Basis — Anomaly-Schwellen sind hierauf kalibriert)
    try:
        rvol_today_4d = float(signal.get("rvol_4d") or 0.0)
    except (TypeError, ValueError):
        rvol_today_4d = 0.0
    try:
        rvol_prev_4d = float((prev_signal or {}).get("rvol_4d") or 0.0)
    except (TypeError, ValueError):
        rvol_prev_4d = 0.0
    if (rvol_today_4d >= ANOMALY_RVOL_TODAY
            and rvol_prev_4d > 0
            and rvol_today_4d / rvol_prev_4d >= ANOMALY_RVOL_VS_YESTERDAY):
        out.append({
            "trigger":  "rvol_explosion",
            "severity": "medium",
            "message":  (f"{ticker} ⚡ RVOL {rvol_today_4d:.1f}× "
                         f"(gestern {rvol_prev_4d:.1f}×) | {setup_str}"),
        })

    # b) UOA-Extreme (ATM Vol/OI)
    atm_ratio = signal.get("uoa_atm_ratio")
    try:
        if atm_ratio is not None and float(atm_ratio) >= ANOMALY_UOA_VOL_OI:
            out.append({
                "trigger":  "uoa_extreme",
                "severity": "medium",
                "message":  (f"{ticker} 🎯 UOA Vol/OI {float(atm_ratio):.1f}× ATM | "
                             f"{setup_str}"),
            })
    except (TypeError, ValueError):
        pass

    # c) Score-Sprung — heute vs. gestern aus score_history (raw)
    if isinstance(setup_today, (int, float)):
        history = (app_data.get("score_history") or {}).get(ticker) or []
        prev_score: float | None = None
        if len(history) >= 2:
            prev_entry = history[-2]
            try:
                if isinstance(prev_entry, list) and len(prev_entry) >= 2:
                    prev_score = float(prev_entry[1])
                elif isinstance(prev_entry, dict):
                    prev_score = float(prev_entry.get("score"))
            except (TypeError, ValueError):
                prev_score = None
        if prev_score is not None and (setup_today - prev_score) >= ANOMALY_SCORE_JUMP:
            drv_short = (drivers_str[:60] + "…") if len(drivers_str) > 60 else drivers_str
            out.append({
                "trigger":  "score_jump",
                "severity": "medium",
                "message":  (f"{ticker} 🚀 Setup {setup_today:.0f} ↑ "
                             f"(gestern {prev_score:.0f}) | {drv_short or '—'}"),
            })

    # d) Gap+Hold + RVOL Combo
    gap_pct   = gap_meta.get("pct")
    gap_state = gap_meta.get("state")
    if (isinstance(gap_pct, (int, float))
            and gap_pct >= ANOMALY_GAP_PCT
            and gap_state == "strong_hold"
            and rvol_today_4d >= ANOMALY_GAP_RVOL):
        out.append({
            "trigger":  "gap_combo",
            "severity": "medium",
            "message":  (f"{ticker} 💥 Gap +{gap_pct:.1f}% Strong Hold + "
                         f"RVOL {rvol_today_4d:.1f}× | {setup_str}"),
        })

    # e) Perfect Storm (KI-Combo-Multiplikator)
    try:
        active_triggers = int(signal.get("active_triggers") or 0)
    except (TypeError, ValueError):
        active_triggers = 0
    if active_triggers >= ANOMALY_PERFECT_STORM_TRIGGERS:
        out.append({
            "trigger":  "perfect_storm",
            "severity": "high",
            "message":  (f"{ticker} 🌪️ Perfect Storm {active_triggers}/4 Trigger | "
                         f"{setup_str}"),
        })

    # f) Monster-Backup ENTFERNT (13.07.2026): monster_score ist unvalidiert
    # (30.06. AUC 0.76→0.51 kollabiert, kein belegter Prädiktor) — er darf kein
    # Aktions-Push mehr auslösen. Berechnung/Persistenz/Anzeige (neutral als
    # heuristisch markiert) bleiben; nur der Push ist raus. Kein Cooldown-/
    # push_history-Konsument betroffen (generischer anomaly_<trigger>-Key).

    # g) Conviction-Hochstufung — Threshold-Crossing
    # Aktions-Signal: conviction_score erreicht ANOMALY_CONVICTION_HIGH_THRESHOLD
    # erstmalig (prev < Schwelle). Pattern „Sustained High" (prev ≥ Schwelle)
    # feuert NICHT erneut — der Vergleich zum vorigen Tick verhindert
    # stündliche Wiederholungs-Pushes, der Standard-Cooldown
    # (ANOMALY_COOLDOWN_HOURS) härtet zusätzlich gegen Spike-Oszillationen
    # knapp um die Schwelle.
    conv = (app_data.get("conviction_scores") or {}).get(ticker) or {}
    cur_conv = conv.get("score")
    try:
        cur_conv_f = float(cur_conv) if cur_conv is not None else None
    except (TypeError, ValueError):
        cur_conv_f = None
    if cur_conv_f is not None and cur_conv_f >= ANOMALY_CONVICTION_HIGH_THRESHOLD:
        prev_conv = (prev_conviction_scores or {}).get(ticker)
        try:
            prev_conv_f = float(prev_conv) if prev_conv is not None else None
        except (TypeError, ValueError):
            prev_conv_f = None
        # Threshold-Cross: prev fehlt (Erstdurchlauf nach Aktivierung) oder
        # lag unter Schwelle. Sustained High → kein erneuter Push.
        is_cross = (prev_conv_f is None
                    or prev_conv_f < ANOMALY_CONVICTION_HIGH_THRESHOLD)
        if is_cross:
            action_text = conv.get("action_text") or ""
            action_short = (action_text[:80] + "…") if len(action_text) > 80 else action_text
            prev_disp = (f" (vorher {prev_conv_f:.0f})"
                         if prev_conv_f is not None else "")
            out.append({
                "trigger":  "conviction_high",
                "severity": "high",
                "message":  (f"{ticker} 🎯 KAUFSIGNAL — Conviction "
                             f"{cur_conv_f:.0f}/100 (high){prev_disp}"
                             + (f" | {action_short}" if action_short else "")),
            })

    # h) SEC EDGAR 13D/13G Filings (Hybrid: 13D immer, 13G nur Aktivisten).
    # ``edgar_filings`` wird einmal pro Run von fetch_edgar_filings(top10)
    # gefüllt und alle Tickern durchgereicht — pro Ticker filtern wir hier
    # die zugehörigen Einträge raus. Custom cooldown 24h via per-Anomaly-
    # Felder ``cooldown_key`` (mit Filing-Type-Suffix → 13D + 13G für
    # selben Ticker können getrennt feuern) und ``cooldown_hours``.
    if EDGAR_FILINGS_ENABLED and edgar_filings:
        activists_lower = [a.lower() for a in EDGAR_ACTIVIST_FILERS]
        for f in edgar_filings:
            if f.get("ticker") != ticker:
                continue
            ftype = (f.get("filing_type") or "").upper()
            is_13d = "13D" in ftype
            is_13g = "13G" in ftype
            if not (is_13d or is_13g):
                continue
            filer = (f.get("filer") or "").strip()
            if is_13g:
                if not filer or not any(a in filer.lower() for a in activists_lower):
                    continue   # 13G non-activist → skip
            rel = _relative_time(f.get("filed_at") or "")
            filer_disp = filer or "unbekannt"
            ftype_safe = ftype.replace(" ", "_").replace("/", "-")
            out.append({
                "trigger":        "edgar_filing",
                "severity":       "medium",
                "message":        (f"{ticker} 📜 {ftype} — {filer_disp}"
                                    + (f" ({rel})" if rel else "")),
                "cooldown_key":   f"anomaly_edgar_filing_{ticker}_{ftype_safe}",
                "cooldown_hours": EDGAR_COOLDOWN_HOURS,
            })

    return out


def _load_app_data_canonical() -> dict:
    """Liest ``app_data.json`` einmal pro Run.

    Single Source of Truth für Alert-Werte: das vom Daily-Report geschriebene
    ``monster_scores``-Feld + ``score_history`` + ``agent_signals.signals``
    enthalten genau die Zahlen, die das Frontend in der Kachel rendert.
    Bei fehlender oder korrupter Datei → leeres Dict (Caller skippt Alerts).
    """
    try:
        path = Path("app_data.json")
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, json.JSONDecodeError):
        return {}


def _monster_score(setup_score, ki_score):
    """Monster-Score-Berechnung — identisch zu Frontend ``apply_monster_score``.

    setup_score = Production-Score aus ``score_history.json``.
    ki_score    = KI-Signal-Score aus ``compute_signal``.

    Returns ``None`` wenn ``setup_score`` ``None`` ist (Ticker noch nicht in
    score_history); ansonsten gewichteter Score (0-100).
    """
    if setup_score is None:
        return None
    if ki_score is None:
        return setup_score
    if ki_score >= 60:
        return min(100, round(setup_score * 1.20))
    if ki_score < 25:
        return round(setup_score * 0.80)
    return setup_score


# ── Tägliche Zusammenfassung ──────────────────────────────────────────────────

def _is_summary_window() -> bool:
    """Gibt True zurück wenn wir im ±DAILY_SUMMARY_WINDOW_MIN Fenster um 16:30 ET sind."""
    now_et = datetime.now(EASTERN)
    target = now_et.replace(
        hour=DAILY_SUMMARY_HOUR_ET,
        minute=DAILY_SUMMARY_MINUTE_ET,
        second=0,
        microsecond=0,
    )
    diff_min = abs((now_et - target).total_seconds()) / 60
    return diff_min <= DAILY_SUMMARY_WINDOW_MIN


def send_daily_summary(
    signals: dict[str, dict],
    tickers: list[str],
    phase: str,
    t_elapsed: float,
    n_alerts: int,
) -> bool:
    """Sendet die tägliche Zusammenfassung aller überwachten Ticker per E-Mail."""
    mail_to   = os.environ.get("MAIL_TO", "").strip()
    mail_pass = os.environ.get("MAIL_PASSWORD", "").strip()
    mail_from = os.environ.get("MAIL_FROM", mail_to).strip()

    if not mail_to or not mail_pass:
        log.warning("MAIL_TO / MAIL_PASSWORD nicht gesetzt — keine Tages-Zusammenfassung.")
        return False

    today_str = now_berlin().strftime("%d.%m.%Y")

    # Top-Ticker nach Score sortieren
    scored = sorted(
        [(t, signals.get(t, {})) for t in tickers],
        key=lambda x: x[1].get("score", 0),
        reverse=True,
    )
    n_active = sum(1 for _, s in scored if s.get("score", 0) >= ALERT_THRESHOLD_REGULAR)
    top_ticker = scored[0][0] if scored else "—"
    top_score  = scored[0][1].get("score", 0) if scored else 0

    subject = (
        f"📊 Tages-Zusammenfassung {today_str} — "
        f"{n_active} Signale — Top: {top_ticker} ({top_score}/100)"
    )

    lines = [
        f"📊 TAGES-ZUSAMMENFASSUNG — {today_str}",
        "=" * 55,
        f"Marktphase: {phase}",
        f"Laufzeit:   {t_elapsed}s | Alerts gesendet: {n_alerts}",
        "",
        f"{'Ticker':<10} {'Score':>5}  {'Konfidenz':>9}  {'Treiber'}",
        "-" * 70,
    ]
    for ticker, sig in scored:
        score      = sig.get("score", 0)
        conf       = sig.get("confidence")
        conf_str   = f"{conf}%" if conf is not None else "—"
        drivers    = sig.get("drivers", "—")
        flag       = " ⚡" if score >= ALERT_THRESHOLD_REGULAR else ""
        lines.append(f"{ticker:<10} {score:>5}/100  {conf_str:>9}  {drivers}{flag}")

    lines += [
        "",
        f"→ Website: {PWA_URL}",
        "",
        "---",
        f"Zusammenfassung automatisch um {DAILY_SUMMARY_HOUR_ET}:{DAILY_SUMMARY_MINUTE_ET:02d} ET generiert.",
    ]

    body = "\n".join(lines)
    msg  = MIMEMultipart()
    msg["From"]    = mail_from
    msg["To"]      = mail_to
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    try:
        with smtplib.SMTP("smtp.gmail.com", 587) as srv:
            srv.ehlo()
            srv.starttls()
            srv.login(mail_from, mail_pass)
            srv.sendmail(mail_from, [mail_to], msg.as_string())
        log.info("✉ Tages-Zusammenfassung gesendet (%d Ticker, Top: %s %d/100)",
                 len(tickers), top_ticker, top_score)
        return True
    except Exception as exc:
        log.error("E-Mail Tages-Zusammenfassung Fehler: %s", exc)
        return False


# ── Hauptlogik ────────────────────────────────────────────────────────────────

def _process_ticker(ticker: str, shared: dict) -> dict:
    """Berechnet Signal + Alert-Daten für einen Ticker.

    Reine Funktion ohne Schreibzugriffe auf shared state. ``shared`` ist ein
    read-only Bündel mit ``yf_batch``, ``fda_calendar``, ``finra_ssr_data``,
    ``today_et``, ``old_sigs``, ``phase``, ``alert_threshold``.

    Wird von der parallelen Ticker-Verarbeitung in ``main()`` aufgerufen.
    Alle Counter-Updates und Alert-Versand passieren post-pool sequenziell.
    """
    yf_batch       = shared["yf_batch"]
    fda_calendar   = shared["fda_calendar"]
    finra_ssr_data = shared["finra_ssr_data"]
    today_et       = shared["today_et"]
    old_sigs       = shared["old_sigs"]

    log.info("Prüfe %s …", ticker)
    yfd = yf_batch.get(ticker, {})
    if not yfd:
        log.debug("  Keine yfinance-Daten für %s", ticker)

    # Health-Check Phase 2 PR 3 — Tier-3 news_rss. 6 RSS-Calls (Yahoo +
    # 5 generische) werden in einen gemeinsamen Akkumulator gepoolt.
    # success_check = "Liste hat ≥1 Item" — die default-Heuristik (len>0)
    # passt hier exakt, expliziter Pass für Klarheit.
    yahoo_news  = health_check.instrument_provider_call(
        _NEWS_RSS_ACCT, fetch_yahoo_news, ticker)
    base        = ticker.split(".")[0]
    # finviz RSS-Feed seit Mai 2026 tot (Probe 18.05.2026), liefert
    # HTML-Page statt Feed. Die 5 anderen RSS-Quellen tragen die
    # News-Versorgung.
    # finviz_news = health_check.instrument_provider_call(
    #     _NEWS_RSS_ACCT, fetch_rss_news,
    #     "https://finviz.com/rss.ashx?t={ticker}", ticker)
    finviz_news: list[dict] = []
    google_news = health_check.instrument_provider_call(
        _NEWS_RSS_ACCT, fetch_rss_news,
        "https://news.google.com/rss/search?q={ticker}+stock&hl=en-US&gl=US&ceid=US:en",
        base)
    uw_news = health_check.instrument_provider_call(
        _NEWS_RSS_ACCT, fetch_rss_news,
        "https://unusualwhales.com/rss/ticker/{ticker}", base)
    mb_news = health_check.instrument_provider_call(
        _NEWS_RSS_ACCT, fetch_rss_news,
        "https://www.marketbeat.com/stocks/NASDAQ/{ticker}/rss/", base)
    sa_news = health_check.instrument_provider_call(
        _NEWS_RSS_ACCT, fetch_rss_news,
        "https://seekingalpha.com/api/sa/combined/{ticker}.xml", base)
    news = yahoo_news + finviz_news + google_news + uw_news + mb_news + sa_news
    print(f"{ticker} Quellen: Yahoo={len(yahoo_news)}, Google={len(google_news)}, "
          f"UnusualWhales={len(uw_news)}, MarketBeat={len(mb_news)}, "
          f"SeekingAlpha={len(sa_news)}", flush=True)

    reddit: dict = {"count": 0, "sentiment": 0.0}
    reddit_ok = True
    reddit_blocked = False
    _COVERAGE_ACCT["reddit_mentions"]["n_erwartet"] += 1
    try:
        reddit = fetch_reddit_mentions(ticker)
        if reddit.get("blocked"):
            reddit_blocked = True
        elif reddit.get("count", 0) > 0:
            _COVERAGE_ACCT["reddit_mentions"]["n_mit_daten"] += 1
    except Exception as exc:
        log.debug("Reddit Fehler %s: %s", ticker, exc)
        reddit_ok = False

    has_8k    = False
    sec_title = ""
    sec_8k_dt: datetime | None = None
    sec_ok    = True
    sec_rel_hit = False
    is_us     = "." not in ticker
    if is_us:
        try:
            # Tier-3 success_check-Recalibration (16.05.2026): Fetcher
            # returnt None bei echtem Provider-Fehler (HTTP 403, 4xx/5xx,
            # Timeout). success_check prüft nur "Call funktioniert",
            # nicht "Daten gefunden" — legitimes "keine 8-K" zählt als
            # success.
            _r = health_check.instrument_provider_call(
                _EDGAR_8K_ACCT, fetch_sec_8k, ticker,
                success_check=lambda r: r is not None)
            if _r is None:
                # EDGAR Fix (a): Provider-Fehler ist NICHT „keine Meldung“ —
                # Zusammenfassung zeigt dann „SEC: fail“ statt „ok“.
                sec_ok = False
            has_8k, sec_title, sec_8k_dt = _unpack_or_default(
                _r, (False, "", None))
            if has_8k:
                title_lower = sec_title.lower()
                if any(kw in title_lower for kw in SEC_RELEVANT_KEYWORDS):
                    sec_rel_hit = True
        except Exception as exc:
            log.debug("SEC Fehler %s: %s", ticker, exc)
            sec_ok = False

    insider: dict = {"count": 0, "csuite": False}
    if is_us:
        _COVERAGE_ACCT["openinsider"]["n_erwartet"] += 1
        try:
            insider = fetch_openinsider(ticker)
            if insider.get("count", 0) > 0:
                _COVERAGE_ACCT["openinsider"]["n_mit_daten"] += 1
        except Exception as exc:
            log.debug("OpenInsider Fehler %s: %s", ticker, exc)

    base_sym        = ticker.split(".")[0].upper()
    finra_ssr_ratio = finra_ssr_data.get(base_sym, 0.0)

    has_form4   = False
    form4_title = ""
    if is_us:
        try:
            # Tier-3 success_check-Recalibration (16.05.2026): Fetcher
            # returnt None bei Provider-Fehler; legitimes "kein Form 4"
            # zählt als success.
            _r = health_check.instrument_provider_call(
                _EDGAR_FORM4_ACCT, fetch_sec_form4, ticker,
                success_check=lambda r: r is not None)
            has_form4, form4_title = _unpack_or_default(_r, (False, ""))
        except Exception as exc:
            log.debug("Form 4 Fehler %s: %s", ticker, exc)

    earnings_days: int | None = None
    earnings_date_str: str | None = None
    try:
        earnings_days, earnings_date_str = fetch_earnings_date(ticker)
    except Exception as exc:
        log.debug("Earnings Fehler %s: %s", ticker, exc)

    fda_days: int | None = None
    fda_date_str: str | None = None
    base_ticker = ticker.split(".")[0].upper()
    if base_ticker in fda_calendar:
        try:
            fda_iso  = fda_calendar[base_ticker]
            fda_date = datetime.strptime(fda_iso, "%Y-%m-%d").date()
            fda_days = (fda_date - today_et).days
            fda_date_str = fda_date.strftime("%d.%m.%Y")
        except Exception as exc:
            log.debug("FDA-Datum Parse %s: %s", ticker, exc)

    # Tier-3 stocktwits — ENABLED-Gate (18.05.2026 deaktiviert).
    # Symmetrisch zum EARNINGSWHISPERS_ENABLED-Gate in generate_report.
    # main(): bei Disabled wird der Wrapper nicht aufgerufen → keine
    # provider_health.jsonl-Zeile → 7d-Stale-Cutoff resettet den
    # Digest-Counter automatisch. Default-Dict identisch zum früheren
    # success-Pfad bei n_total=0.
    if STOCKTWITS_ENABLED:
        _r = health_check.instrument_provider_call(
            _STOCKTWITS_ACCT, fetch_stocktwits_sentiment, ticker,
            success_check=lambda r: r is not None)
        stocktwits_data = _unpack_or_default(_r, {
            "bull_ratio": None, "msg_per_h": 0, "n_total": 0,
            "n_bull": 0, "n_bear": 0,
        })
    else:
        stocktwits_data = {
            "bull_ratio": None, "msg_per_h": 0, "n_total": 0,
            "n_bull": 0, "n_bear": 0,
        }

    # UOA — Unusual Options Activity aus yfinance Options-Chain.
    # Sequenziell wie die anderen Fetches; Parallelität existiert bereits
    # auf Ticker-Ebene über den outer ThreadPool (max_workers=8).
    # Health-Check Phase 2 PR 3 — Tier-3 uoa. Return-Tuple
    # ``(score, drivers, meta)`` — fail-soft = ``(0, [], {})``.
    # Erfolg = drivers nicht leer (signalisiert detected UOA).
    uoa_score, uoa_drivers, uoa_meta = health_check.instrument_provider_call(
        _UOA_ACCT, fetch_uoa_signal, ticker,
        success_check=lambda r: bool(r and len(r) > 1 and r[1]))
    if uoa_score > 0 or uoa_drivers:
        log.info("UOA %s: %d Pkt – %s (atm=%s cp=%s)",
                 ticker, uoa_score, uoa_drivers,
                 uoa_meta.get("atm_ratio"), uoa_meta.get("cp_ratio"))

    _cs_args = (ticker, yfd, news, reddit, has_8k, sec_title,
                earnings_days, fda_days)
    _cs_kwargs = dict(
        insider=insider, finra_ssr_ratio=finra_ssr_ratio,
        has_form4=has_form4, form4_title=form4_title,
        stocktwits=stocktwits_data,
        prev_rvol_4d=float(old_sigs.get(ticker, {}).get("rvol_4d", 0) or 0),
        uoa_score=uoa_score,
        uoa_drivers=uoa_drivers,
    )
    if shared.get("haiku_v1_aus"):
        # KI-Schatten v2 (Weg A, Easy 14.12.2026): im frischen Postclose-Pfad
        # ruft v1 KEIN Haiku auf — Ergebnis wie heute ohne Key (Stichwort-Weg).
        score, drivers, confidence, _meta = _with_sentiment_override(
            (None, ""), compute_signal, *_cs_args, **_cs_kwargs)
    else:
        score, drivers, confidence, _meta = compute_signal(
            *_cs_args, **_cs_kwargs)

    # KI-Schatten v2 (Variante 0): NUR auf Anforderung des frischen
    # Postclose-Pfads. Zweiter Aufruf von compute_signal (unverändert) mit der
    # Haiku-Zahl aus claude_sentiment_score_v2 und der Form-425-Korrektur.
    # Schreibt nichts in signal/score/drivers — nur in den Schlüssel "ki_v2".
    ki_v2 = None
    if shared.get("with_v2"):
        try:
            _h = claude_sentiment_score_v2(ticker, news)
            _ov = ((_h["score"], _h["reason"]) if _h["score"] is not None
                   else (None, ""))
            _kw2 = dict(_cs_kwargs,
                        has_form4=_form4_ohne_425(has_form4, form4_title))
            _s2, _d2, _c2, _m2 = _with_sentiment_override(
                _ov, compute_signal, *_cs_args, **_kw2)
            ki_v2 = {
                "score_v2":  _s2,
                "v2_quelle": (_h["quelle"] if _h["score"] is not None
                              else _m2.get("ki_sentiment_source")),
                "v2_grund":  _h["grund"],
            }
        except Exception as exc:
            log.warning("KI-Schatten v2 %s fehlgeschlagen: %s",
                        ticker, type(exc).__name__)
            ki_v2 = {"score_v2": None, "v2_quelle": None,
                     "v2_grund": f"fehler_{type(exc).__name__}"}
    n_active_types = sum([
        any(d.startswith("Kurs") for d in drivers),
        any(d.startswith("Volumen") for d in drivers),
        any(d.startswith("Spanne") for d in drivers),
        any(d.startswith("Reddit") for d in drivers),
        any(d.startswith(("News", "SEC 8-K")) for d in drivers),
        any(d.startswith(("Earnings", "FDA", "Insider", "C-Suite", "FINRA", "SEC Form")) for d in drivers),
    ])
    log.info("  %s Score=%d Konfidenz=%d%% Treiber=%s",
             ticker, score, confidence, " | ".join(drivers))

    upcoming_event: str | None = None
    if earnings_days is not None and earnings_days <= 7 and earnings_date_str:
        upcoming_event = f"Earnings in {earnings_days} Tagen ({earnings_date_str})"
    elif fda_days is not None and 0 <= fda_days <= 7 and fda_date_str:
        upcoming_event = f"FDA PDUFA in {fda_days} Tagen ({fda_date_str})"

    drivers_with_event = (
        [upcoming_event] + drivers if upcoming_event else drivers
    )

    _st_payload = None
    if stocktwits_data and stocktwits_data.get("n_total", 0) >= 3:
        _st_payload = {
            "bull_ratio": stocktwits_data.get("bull_ratio"),
            "msg_per_h":  stocktwits_data.get("msg_per_h", 0),
            "n_total":    stocktwits_data.get("n_total", 0),
            "pts":        _stocktwits_pts(stocktwits_data),
        }

    signal = {
        "score":          score,
        "confidence":     confidence,
        "drivers":        " + ".join(drivers_with_event) if drivers_with_event else "",
        "price":          yfd.get("price", 0.0),
        "chg_pct":        yfd.get("chg_pct", 0.0),
        # RVOL-Disambiguation (16.05.2026): rvol_4d ist die Trigger-Basis,
        # rvol_20d ist additiv für Vergleich/Empirik (siehe CLAUDE.md).
        "rvol_4d":        yfd.get("rvol_4d", 0.0),
        "rvol_20d":       yfd.get("rvol_20d"),
        "earnings":       (f"in {earnings_days} Tagen ({earnings_date_str})"
                           if earnings_days is not None else None),
        "fda_date":       (f"PDUFA {fda_date_str}"
                           if fda_date_str else None),
        "upcoming_event": upcoming_event,
        "insider_buy":    insider.get("count", 0) > 0,
        "stocktwits":     _st_payload,
        "combo_mult":     _meta.get("combo_mult", 1.0),
        "active_triggers": _meta.get("active_triggers", 0),
        # LLM-Fallback-Provenienz (16.07.2026): "llm"/"keyword"/"none". None nur
        # falls meta es nicht trägt (synthetische Test-Doubles) — reale Signale
        # setzen es immer. Von apply_agent_boost ins Stock-Dict + Backtest gezogen.
        "ki_sentiment_source": _meta.get("ki_sentiment_source"),
        "uoa_score":      uoa_score,
        "uoa_drivers":    uoa_drivers,
        "uoa_atm_ratio":  uoa_meta.get("atm_ratio"),
        "uoa_cp_ratio":   uoa_meta.get("cp_ratio"),
    }

    flags = {
        "reddit_ok":     reddit_ok,
        "reddit_blocked": reddit_blocked,
        "sec_ok":        sec_ok,
        "earnings_hit":  earnings_days is not None and earnings_days <= EARNINGS_FAR_DAYS,
        "fda_hit":       fda_days is not None and 0 <= fda_days <= 30,
        "sec_rel_hit":   sec_rel_hit,
        "insider_hit":   insider.get("count", 0) > 0,
        "finra_ssr_hit": finra_ssr_ratio >= FINRA_DAILY_SSR_MID,
        "form4_hit":     has_form4,
    }

    _ret = {
        "ticker":         ticker,
        "signal":         signal,
        "score":          score,
        "drivers":        drivers,
        "confidence":     confidence,
        "n_active_types": n_active_types,
        "yfd":            yfd,
        "reddit":         reddit,
        "insider":        insider,
        "news":           news,
        "has_8k":         has_8k,
        "sec_title":      sec_title,
        "sec_8k_dt":      sec_8k_dt,
        "earnings_days":  earnings_days,
        "earnings_date_str": earnings_date_str,
        "fda_days":       fda_days,
        "fda_date_str":   fda_date_str,
        "upcoming_event": upcoming_event,
        "flags":          flags,
    }
    if ki_v2 is not None:
        # Nur im frischen Postclose-Pfad vorhanden; der KI-Lauf sieht den
        # Schlüssel nie (agent_signals.json unverändert).
        _ret["ki_v2"] = ki_v2
    return _ret


def _test_process_ticker_isolation() -> None:
    """Selbsttest: zwei Ticker werden parallel verarbeitet ohne Cross-Talk.

    Aufruf::

        python -c 'import ki_agent as k; k._test_process_ticker_isolation()'

    Stubt alle externen Calls per ``unittest.mock.patch`` und führt zwei
    ``_process_ticker``-Aufrufe in einem 2-Worker-Pool gleichzeitig aus.
    """
    from unittest.mock import patch

    shared = {
        "yf_batch":       {"AAA": {"price": 10.0, "chg_pct": 5.0, "rvol_4d": 2.0, "rvol_20d": 2.3},
                            "BBB": {"price": 20.0, "chg_pct": -3.0, "rvol_4d": 1.5, "rvol_20d": 1.6}},
        "fda_calendar":   {},
        "finra_ssr_data": {"AAA": 0.4, "BBB": 0.6},
        "today_et":       datetime.now(EASTERN).date(),
        "old_sigs":       {},
        "phase":          "Trading",
        "alert_threshold": 999,  # niemals Alert in Test
    }

    def _per_ticker_news(t):
        return [f"{t}-news-1", f"{t}-news-2"]
    def _per_ticker_rss(url, t, max_results=5):
        return [f"{t}-rss-{url[:10]}"]
    def _per_ticker_reddit(t):
        return {"count": 1, "sentiment": 0.1, "blocked": False}
    def _per_ticker_sec_8k(t):
        return False, "", None
    def _per_ticker_insider(t):
        return {"count": 0, "csuite": False}
    def _per_ticker_form4(t):
        return False, ""
    def _per_ticker_earnings(t):
        return None, None
    def _per_ticker_stocktwits(t):
        return {"n_total": 0}
    def _per_ticker_signal(t, *args, **kwargs):
        # Score baut auf Ticker auf, damit Cross-Talk erkennbar wäre.
        score = 50 if t == "AAA" else 30
        return score, [f"{t}-driver"], 60, {"combo_mult": 1.0, "active_triggers": 1}

    with patch.object(__import__("ki_agent"), "fetch_yahoo_news", _per_ticker_news), \
         patch.object(__import__("ki_agent"), "fetch_rss_news", _per_ticker_rss), \
         patch.object(__import__("ki_agent"), "fetch_reddit_mentions", _per_ticker_reddit), \
         patch.object(__import__("ki_agent"), "fetch_sec_8k", _per_ticker_sec_8k), \
         patch.object(__import__("ki_agent"), "fetch_openinsider", _per_ticker_insider), \
         patch.object(__import__("ki_agent"), "fetch_sec_form4", _per_ticker_form4), \
         patch.object(__import__("ki_agent"), "fetch_earnings_date", _per_ticker_earnings), \
         patch.object(__import__("ki_agent"), "fetch_stocktwits_sentiment", _per_ticker_stocktwits), \
         patch.object(__import__("ki_agent"), "compute_signal", _per_ticker_signal):
        with ThreadPoolExecutor(max_workers=2) as ex:
            futs = {ex.submit(_process_ticker, t, shared): t for t in ["AAA", "BBB"]}
            results = {}
            for f in as_completed(futs):
                t = futs[f]
                results[t] = f.result()

    assert "AAA" in results and "BBB" in results, "beide Ticker müssen Result haben"
    assert results["AAA"]["ticker"] == "AAA", "Ticker-Identität AAA korrupt"
    assert results["BBB"]["ticker"] == "BBB", "Ticker-Identität BBB korrupt"
    assert results["AAA"]["score"] == 50, f"AAA score erwartet 50, erhalten {results['AAA']['score']}"
    assert results["BBB"]["score"] == 30, f"BBB score erwartet 30, erhalten {results['BBB']['score']}"
    assert results["AAA"]["yfd"]["price"] == 10.0, "AAA yfd-Daten korrupt"
    assert results["BBB"]["yfd"]["price"] == 20.0, "BBB yfd-Daten korrupt"
    print("OK: _process_ticker isoliert pro Ticker, kein Cross-Talk.")


def main() -> None:
    t_start = time.time()
    # Health-Check Phase 2 PR 3 — Tier-3-Aggregatoren zurücksetzen für
    # saubere Test-Wiederholbarkeit und konsistente Per-Run-Werte.
    _reset_tier3_accumulators()
    phase            = get_market_phase()
    alert_threshold  = get_alert_threshold(phase)   # Fix 2
    print(f"Marktphase: {phase} — Alert-Schwelle: {alert_threshold}", flush=True)

    now_str = now_berlin().strftime("%H:%M Uhr")
    log.info("=== KI-Agent Start %s — %s (Schwelle: %d) ===",
             now_berlin().strftime("%Y-%m-%d %H:%M"), phase, alert_threshold)

    # KI-Agent-Coverage Phase 2 (16.05.2026): Pool = Top-10 ∪ Watchlist
    # ∪ Positions. Conviction-Gating in detect_anomalies (Phase 1
    # PR #176) sichert Push-Spam-Schutz für Watchlist-Outsider.
    tickers = parse_monitored_tickers()
    if not tickers:
        log.warning("Keine Ticker gefunden — Abbruch.")
        return

    state      = load_state()
    old_sigs   = load_signals()
    new_signals: dict[str, dict] = {}

    log.info("yfinance Batch-Download für %d Ticker …", len(tickers))
    yf_batch = fetch_yfinance(tickers)

    log.info("FDA Press Release RSS wird abgerufen …")
    _COVERAGE_ACCT["fda_calendar"]["n_erwartet"] += 1
    fda_calendar = fetch_fda_calendar()
    if fda_calendar:
        _COVERAGE_ACCT["fda_calendar"]["n_mit_daten"] += 1
    today_et = datetime.now(EASTERN).date()

    log.info("FINRA Daily Short Volume wird geladen …")
    # Health-Check Phase 2 — Tier-2-Instrumentierung finra. try/finally
    # garantiert Latency-Capture auch bei Exception; Exception bubbelt
    # sauber durch. fetch_finra_ssr ist fail-soft (returnt {} bei
    # 404/Exception), aber defensive Vorsicht für Crashes.
    _finra_t0  = time.perf_counter()
    _finra_err: str | None = None
    _finra_http: int | None = None
    finra_ssr_data: dict = {}
    try:
        finra_ssr_data = fetch_finra_ssr(tickers)
    except Exception as _exc:
        _finra_err = f"{type(_exc).__name__}: {str(_exc)[:120]}"
        _resp = getattr(_exc, "response", None)
        _finra_http = (getattr(_resp, "status_code", None)
                       if isinstance(_exc, requests.HTTPError) else None)
        raise
    finally:
        try:
            health_check.record_provider_call(
                provider="finra",
                tier=HEALTH_CHECK_PROVIDER_TIER.get("finra", 2),
                latency_ms=int((time.perf_counter() - _finra_t0) * 1000),
                http_status=(_finra_http if _finra_http is not None
                             else (200 if (finra_ssr_data and _finra_err is None) else None)),
                item_count=len(finra_ssr_data) if finra_ssr_data else 0,
                error=_finra_err if _finra_err else (
                    None if finra_ssr_data else "empty_result"),
                run_phase="ki_agent_tick",
            )
        except Exception as _hc_exc:
            log.debug("finra provider-record skipped: %s", _hc_exc)

    reddit_ok      = True
    reddit_blocked = False
    sec_ok         = True
    n_alerts     = 0
    n_signals    = 0
    n_earnings   = 0
    n_fda        = 0
    n_sec_rel    = 0
    n_insider    = 0
    n_finra_ssr  = 0
    n_form4      = 0

    shared = {
        "yf_batch":        yf_batch,
        "fda_calendar":    fda_calendar,
        "finra_ssr_data":  finra_ssr_data,
        "today_et":        today_et,
        "old_sigs":        old_sigs,
        "phase":           phase,
        "alert_threshold": alert_threshold,
    }

    _t_pool = time.time()
    results: dict[str, dict] = {}
    # max_workers von 8 auf 10 (16.05.2026, Phase-2-Coverage-Erweiterung):
    # Pool ist um Watchlist-Outsider + Positions gewachsen (10 -> ~15
    # typisch), Parallelitäts-Margin angehoben, damit Tick-Laufzeit
    # nicht spürbar steigt. Per-Worker-IO-Wartezeit dominiert ohnehin
    # (RSS/yfinance/SEC-Sleep), CPU-Limit unkritisch.
    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {executor.submit(_process_ticker, t, shared): t for t in tickers}
        for future in as_completed(futures):
            t = futures[future]
            try:
                results[t] = future.result()
            except Exception as exc:
                log.warning("Ticker %s fehlgeschlagen: %s", t, exc)
    log.info("KI-Agent parallelisiert: %d Ticker in %.1fs (max_workers=8)",
             len(tickers), time.time() - _t_pool)
    # EDGAR Fix (b): Rohdaten der SEC-Meldungen (kein Score-Leser).
    _n_secm = _sec_flush_raw()
    log.info("sec_meldungen: %d neue Meldungen gespeichert", _n_secm)

    # Single Source of Truth: alle drei Zahlen für den Alert (Setup, Monster,
    # KI) kommen aus app_data.json — identisch zu den Werten, die das Frontend
    # in der Kachel rendert. monster_scores wird vom Daily-Report (in
    # _write_app_data_json/apply_monster_score) befüllt; bei fehlendem Eintrag
    # wird der Alert geskippt (kein stale Re-Compute, lieber kein Alert).
    app_data       = _load_app_data_canonical()
    monster_scores = app_data.get("monster_scores") or {}
    setup_scores   = app_data.get("setup_scores") or {}
    _signals_blob  = (app_data.get("agent_signals") or {}).get("signals") or {}
    ki_scores      = {t: ((s or {}).get("score"))
                      for t, s in _signals_blob.items()}
    # Zwei-Run-Architektur (12.05.2026): `run_phase` wird vom Daily-Run
    # in app_data.json gesetzt — premarket (10:00-UTC-Cron) oder
    # postclose (21:00-UTC-Cron). Anomaly-Pushes sind im postclose-Mode
    # ausgeschaltet (abendliches NVAX/GRPN-Rauschen war ein Hauptgrund
    # für Push-Fatigue, siehe Bestandsaufnahme 12.05.). Exit-P2-Trigger
    # laufen weiterhin in beiden Phasen (aktionsrelevant für offene
    # Positionen). Default ``premarket`` für Backward-Compat — alte
    # app_data ohne run_phase verhält sich wie früher.
    # PROTECTED-ZONE-START: push-gate-phase-flag (lint_protected_zones.py,
    # 23.10.2026 — Marker live am origin/main-Stand gelesen, siehe
    # generate_report.py-Pendant-Kommentar für Details).
    run_phase = str(app_data.get("run_phase") or "premarket").lower()
    if run_phase not in ("premarket", "postclose"):
        log.warning("Unbekanntes run_phase=%r in app_data — als premarket behandelt",
                    run_phase)
        run_phase = "premarket"
    anomaly_pushes_enabled = (run_phase == "premarket")
    if not anomaly_pushes_enabled:
        log.info("Anomaly-Pushes deaktiviert (run_phase=%s) — nur Exit-P2 läuft",
                 run_phase)
    # PROTECTED-ZONE-END: push-gate-phase-flag
    # prev_conviction_scores für conviction_high-Threshold-Crossing-Logik.
    # Sustained-High (prev ≥ Schwelle) feuert NICHT erneut — der Snapshot
    # wird am Run-Ende aus dem aktuellen app_data["conviction_scores"] neu
    # geschrieben, sodass beim nächsten Tick der heute-Vergleich greift.
    prev_conviction_scores = state.get("prev_conviction_scores") or {}

    # VIX-Gating für Anomalie-Pushes: einmal pro Run fetchen, in der Modul-
    # Variable für save_signals (→ app_data.json.vix_current) ablegen.
    # Bei Fetch-Fehler bleibt _VIX_CURRENT None und das Gating ist aus
    # (Default: Pushes laufen wie vorher).
    # Health-Check Phase 2 — yfinance_singletons-Zeile (KI-Agent-Seite,
    # deckt VIX ab; SPY+FX werden im Daily-Run als separate Zeile mit
    # demselben provider-Key geschrieben). try/finally garantiert
    # Latency-Capture auch bei unerwartetem Crash; Exception bubbelt
    # sauber durch.
    _vix_t0 = time.perf_counter()
    _vix_err: str | None = None
    _vix_http: int | None = None
    try:
        globals()["_VIX_CURRENT"] = _fetch_vix_current()
    except Exception as _exc:
        _vix_err = f"{type(_exc).__name__}: {str(_exc)[:120]}"
        _resp = getattr(_exc, "response", None)
        _vix_http = (getattr(_resp, "status_code", None)
                     if isinstance(_exc, requests.HTTPError) else None)
        raise
    finally:
        try:
            _vix_ok = (_vix_err is None) and (_VIX_CURRENT is not None)
            health_check.record_provider_call(
                provider="yfinance_singletons",
                tier=HEALTH_CHECK_PROVIDER_TIER.get("yfinance_singletons", 1),
                latency_ms=int((time.perf_counter() - _vix_t0) * 1000),
                http_status=(_vix_http if _vix_http is not None
                             else (200 if _vix_ok else None)),
                item_count=int(_vix_ok),
                coverage_pct=100.0 if _vix_ok else 0.0,
                error=_vix_err if _vix_err else (
                    None if _vix_ok else "vix_fetch_failed"),
                run_phase="ki_agent_tick",
            )
        except Exception as _hc_exc:
            log.debug("yfinance_singletons (VIX) provider-record skipped: %s", _hc_exc)
    # PROTECTED-ZONE-START: push-gate-vix (lint_protected_zones.py, 23.10.2026)
    vix_now = _VIX_CURRENT
    vix_pause = (vix_now is not None and vix_now > ANOMALY_VIX_PAUSE_THRESHOLD)
    vix_warn  = (vix_now is not None and vix_now > ANOMALY_VIX_WARN_THRESHOLD
                 and not vix_pause)
    if vix_pause:
        log.info("Anomaly-Pushes pausiert: VIX %.1f > %.1f (Krise/Panik)",
                 vix_now, ANOMALY_VIX_PAUSE_THRESHOLD)
    elif vix_warn:
        log.info("Anomaly-Pushes mit VIX-Warnung: VIX %.1f > %.1f",
                 vix_now, ANOMALY_VIX_WARN_THRESHOLD)
    vix_warn_prefix = (f"⚠️ VIX {vix_now:.1f} | "
                       if vix_warn else "")
    # PROTECTED-ZONE-END: push-gate-vix

    # SEC EDGAR 13D/13G Filings einmal pro Run abrufen — fuer ALLE monitored
    # Tickers (Top-10 ∪ Watchlist ∪ Positions, Phase-2-Coverage 16.05.2026).
    # Hybrid-Filter (13D immer, 13G nur Aktivisten) läuft pro Anomaly
    # in detect_anomalies(). Fail-soft: leere Liste bei jedem Fehler.
    # Ticker-Lookup-Daten aus den parallel berechneten Worker-Ergebnissen
    # holen: results[t]["yfd"]["company_name"] (oder ticker selbst als Fallback).
    edgar_monitored = []
    for t in tickers:
        r = results.get(t) or {}
        yfd = r.get("yfd") or {}
        edgar_monitored.append({
            "ticker":       t,
            "company_name": yfd.get("company_name", "") or t,
        })
    # Health-Check Phase 2 PR 3 — Tier-3 edgar_13d_g. Single call pro
    # KI-Agent-Tick; Akkumulator-Pattern fuer Konsistenz mit anderen
    # Tier-3-Providern (1 Aufruf → calls=1, success bei nicht-leerer
    # Liste). Default-Heuristik ist hier korrekt.
    # Tier-3 edgar_13d_g (16.05.2026, success_check-Recalibration):
    # Fetcher returnt None bei Provider-Fehler (HTTP non-200, Parse,
    # Connection). Leere Liste bei legitim "keine 13D/G-Filings"
    # (z. B. Wochenende). success_check prüft nur "Call funktioniert".
    _r = health_check.instrument_provider_call(
        _EDGAR_13D_G_ACCT, fetch_edgar_filings, edgar_monitored,
        success_check=lambda r: r is not None)
    edgar_filings_cache = _unpack_or_default(_r, [])

    # Counter und new_signals aus den Worker-Ergebnissen aggregieren.
    # Signal-Zähl-Schwelle: ki_signal_score >= 70 (seit 13.07.2026 — vorher
    # monster_score >= 70). monster_score ist unvalidiert (30.06. AUC
    # 0.76→0.51 kollabiert) und zählt nicht mehr als „aktives Signal".
    # ki_signal_score >= 70 ist konsistent zum grünen Dot (sc>=70) in der
    # KI-Agent-Statusleiste; n_signals bleibt load-bearing für den
    # .slice(0, nSignals)-Ticker-Cut im Frontend intakt.
    for t in tickers:
        r = results.get(t)
        if not r:
            continue
        new_signals[t] = r["signal"]
        flags = r["flags"]
        if not flags["reddit_ok"]:    reddit_ok = False
        if flags["reddit_blocked"]:   reddit_blocked = True
        if not flags["sec_ok"]:       sec_ok = False
        if flags["earnings_hit"]:     n_earnings  += 1
        if flags["fda_hit"]:          n_fda       += 1
        if flags["sec_rel_hit"]:      n_sec_rel   += 1
        if flags["insider_hit"]:      n_insider   += 1
        if flags["finra_ssr_hit"]:    n_finra_ssr += 1
        if flags["form4_hit"]:        n_form4     += 1
        _ki_sig = (r.get("signal") or {}).get("score")
        if isinstance(_ki_sig, (int, float)) and _ki_sig >= 70:
            n_signals += 1

    # Top-10-Set für defensives Conviction-Gating bei Watchlist-Outsidern
    # (Phase 2, 16.05.2026). parse_top_tickers ist idempotent (Regex auf
    # index.html, kein Seiteneffekt) — zweiter Aufruf ist okay. Wird im
    # Anomaly-Gating unten genutzt, um bei _conv_today=None nur Watchlist-
    # Outsider zu unterdrücken (Top-10 ohne Conviction wäre ein Phase-1-
    # Coverage-Defekt; S2-Health-Check sollte das fangen, nicht das
    # Push-Gating).
    _top10_set = set(parse_top_tickers())

    # Alerts sequenziell in Original-Ticker-Reihenfolge versenden — die SMTP-
    # Verbindung pro send_alert() ist isoliert, aber Gmail rate-limit'et
    # parallele Logins; sequenziell ist robuster. set_cooldown mutiert state,
    # dieser Block ist single-threaded.
    for ticker in tickers:
        r = results.get(ticker)
        if not r:
            continue
        score          = r["score"]
        drivers        = r["drivers"]
        confidence     = r["confidence"]
        n_active_types = r["n_active_types"]
        yfd            = r["yfd"]
        reddit         = r["reddit"]
        insider        = r["insider"]
        news           = r["news"]
        has_8k         = r["has_8k"]
        sec_8k_dt      = r["sec_8k_dt"]
        earnings_days  = r["earnings_days"]
        upcoming_event = r["upcoming_event"]
        # Single Source of Truth = app_data.json (geschrieben vom Daily-Report).
        # detect_anomalies() behandelt fehlende Felder graceful pro Trigger;
        # daher kein globaler Skip wenn monster/setup_sc nicht vorhanden sind.
        monster  = monster_scores.get(ticker)
        setup_sc = setup_scores.get(ticker)
        ki_sc    = ki_scores.get(ticker)
        if ki_sc is None:
            ki_sc = score   # Fallback: live berechneter KI dieses Runs

        # Cooldown-Check + Alert + set_cooldown atomar: verhindert Doppel-Alert,
        # falls der Versand jemals parallelisiert wird (zwei Threads sähen
        # sonst is_on_cooldown=False, bevor einer set_cooldown aufruft).
        # Conviction-Score zum Push-Zeitpunkt — wird für push_history-Audit
        # mitgeschrieben und vom Conviction-Gating der Anomaly-Path unten
        # nochmals gelesen. Single-Lookup, kein doppelter Dict-Walk.
        _conv_today = ((app_data.get("conviction_scores") or {})
                       .get(ticker) or {}).get("score")
        # Earnings-Sofort-Alert Per-Event-Dedup: Cooldown-Key trägt das
        # Earnings-Datum, sodass dasselbe Event innerhalb von 24h nur
        # einmal alarmiert wird (vorher: per-ticker 2h-Cooldown via
        # is_on_cooldown(ticker) → 3 Pushes pro Event waren möglich).
        earnings_date_str = r.get("earnings_date_str")
        earnings_event_key = (f"earnings_immediate_{ticker}_{earnings_date_str}"
                              if earnings_date_str else None)
        _event_cooldown_active = bool(
            earnings_event_key
            and _anomaly_is_on_cooldown(
                earnings_event_key, state,
                hours=EARNINGS_IMMEDIATE_COOLDOWN_HOURS))
        with _alert_lock:
            earnings_immediate = False
            if (EARNINGS_IMMEDIATE_ALERT
                    and phase == "After-Hours"
                    and earnings_days is not None
                    and 0 <= earnings_days <= 1
                    and earnings_event_key is not None
                    and not _event_cooldown_active):
                cutoff_fresh = datetime.now(timezone.utc) - timedelta(hours=EARNINGS_IMMEDIATE_HOURS)
                is_8k_fresh  = (
                    has_8k and sec_8k_dt is not None and sec_8k_dt >= cutoff_fresh
                )
                has_earnings_news = any("earnings" in h.lower() for h in news)
                if is_8k_fresh or has_earnings_news:
                    earnings_immediate = True
                    log.info("  %s Earnings-Sofort-Alert (Earnings in %dd, 8K-frisch: %s, News: %s)",
                             ticker, earnings_days, is_8k_fresh, has_earnings_news)
                    # EARNINGS-SOFORT-PFAD — einzige Aufrufstelle von
                    # send_ntfy_alert. Der Push heißt seit 06.08.2026
                    # "Earnings-Alert" (nicht "Squeeze Alert"): der alte Titel war
                    # ein Refactor-Rest des entfernten allgemeinen KI-Score-Pushes
                    # und las sich als Kaufsignal. Dies ist ein reiner Ereignis-
                    # Hinweis (Earnings 0–1d + frisches 8-K/News), KEIN Squeeze-
                    # Signal — Auslöse-Bedingung oben unverändert.
                    send_ntfy_alert(ticker, ki_sc, drivers,
                                    production_score=setup_sc, monster_score=monster)
                    # send_ntfy_alert returnt None — Success-Proxy aus
                    # ntfy-Config (POST-Fehler werden dort nur geloggt,
                    # nicht propagiert; akzeptierter Drift gegenüber den
                    # bool-returnenden Sendern). PUSH_EARNINGS_IMMEDIATE_
                    # NTFY_ENABLED muss hier explizit mit rein, weil
                    # send_ntfy_alert() selbst keinen Erfolgs-Wert
                    # zurückgibt, an dem der Gate sonst automatisch
                    # sichtbar würde (Push-Gating 06.09.2026).
                    _ok = bool(NTFY_ENABLED and NTFY_TOPIC
                              and PUSH_EARNINGS_IMMEDIATE_NTFY_ENABLED)
                    body = (f"{ticker} Earnings-Sofort-Alert "
                            f"(in {earnings_days}d, KI {ki_sc})")
                    _record_push(state, ticker, kind="earnings_immediate",
                                 severity="default", trigger=None,
                                 body=body, success=_ok,
                                 conviction_score=_conv_today)
                    # Per-Event-Cooldown setzen sobald ntfy-Versand
                    # (erfolgreich oder als Fail-Audit gezählt) gelaufen
                    # ist — nicht erst nach send_alert(email), weil das
                    # zuvor zu fehlenden Cooldown-Sets bei E-Mail-Fehlern
                    # geführt hat (Bug: DMRC 3× Push 11.-12.05.).
                    if _ok:
                        _anomaly_set_cooldown(earnings_event_key, state)
                    sent = send_alert(
                        ticker, ki_sc, drivers, yfd, reddit, news,
                        upcoming_event=upcoming_event or f"Earnings in {earnings_days} Tagen — Sofort-Alert",
                        insider=insider,
                        confidence=confidence,
                        n_types=n_active_types,
                    )
                    if sent:
                        # set_cooldown(ticker) bleibt für die E-Mail-
                        # Pipeline (parallelläufer-Schutz innerhalb von
                        # ALERT_COOLDOWN_HOURS). Per-Event-Cooldown oben
                        # ist die kanonische Dedup-Quelle für den Push-
                        # Versand.
                        set_cooldown(ticker, state)
                        n_alerts += 1

            # Anomalie-Trigger ersetzen die alte Monster≥70-Schwelle. Pro
            # Ticker können mehrere Anomalien gleichzeitig feuern (z. B.
            # RVOL-Explosion plus Score-Sprung), jede mit eigenem Cooldown
            # via Key-Prefix anomaly_<trigger>_<ticker>. Earnings-Sofort-
            # Alert hat Vorrang — kein Doppel-Push im selben Run.
            # VIX-Gating: bei vix_pause werden ALLE Anomalien geskippt;
            # bei vix_warn bekommen die Messages einen ⚠️-Präfix.
            # postclose-Mode (run_phase=postclose) skip-t die Anomaly-Pushes
            # komplett — abendliches NVAX/GRPN-Rauschen ist nicht erwünscht
            # (siehe 12.05.-Bestandsaufnahme). Exit-P2-Pushes auf offene
            # Positionen sind davon NICHT betroffen (laufen NACH diesem Loop
            # in process_exit_signals, ohne run_phase-Gate, in beiden Phasen).
            if (not earnings_immediate and not vix_pause
                    and anomaly_pushes_enabled):
                sig      = new_signals.get(ticker) or {}
                prev_sig = old_sigs.get(ticker) or {}
                # Push-Stille-Filter: bei überhitztem Setup (RSI > MAX
                # oder 2-Tages-Move > MAX) werden Anomalien NICHT als
                # Push verschickt — die Bewegung ist gelaufen, ein
                # Einstieg ist statistisch keine Gelegenheit mehr.
                # Anomalie bleibt aber in agent_signals (UI zeigt
                # „📊 Bewegung gelaufen"-Label). EDGAR-Filings und
                # Earnings-Sofort-Alerts (oben separat behandelt) sind
                # AUSGENOMMEN — Sofort-Charakter unabhängig vom Setup.
                # PROTECTED-ZONE-START: push-gate-silence-conviction
                # (lint_protected_zones.py, 23.10.2026) — Silence-Filter +
                # Cooldown-Check + Conviction-Gate + tatsächlicher Push-Send.
                _t10m       = (app_data.get("top10_metrics") or {}).get(ticker) or {}
                _rsi14      = _t10m.get("rsi14")
                _chg2d_pct  = _t10m.get("change_2d")  # in %
                _silence_reasons = []
                # NaN-Härtung (15.08.2026): _finite() statt isinstance() —
                # NaN ist eine float-Instanz und wurde vorher akzeptiert,
                # verlor dann aber JEDEN Vergleich (nan > schwelle = False)
                # → das Silence-Kriterium feuerte NICHT bei kaputten/
                # fehlenden Kurszellen. Richtung des Fehlers: ein Push für
                # eine bereits überhitzte/gelaufene Bewegung wurde
                # FÄLSCHLICH GESENDET statt unterdrückt. Seit dem Wurzel-
                # Fix in get_yfinance_batch (generate_report.py) liefert
                # die Quelle bei einer kaputten Zelle ohnehin None statt
                # NaN — _finite() verhält sich für beide identisch (beide
                # nicht-endlich → False), also auch defensiv gegen
                # künftige Geschwister-Bugs an anderen Quellen.
                if _finite(_rsi14) and _rsi14 > PUSH_RSI_MAX:
                    _silence_reasons.append(f"RSI {_rsi14:.0f}")
                if (_finite(_chg2d_pct)
                        and _chg2d_pct > PUSH_MOVE_2D_MAX * 100):
                    _silence_reasons.append(f"+{_chg2d_pct:.0f}% 2T")
                _silence_active  = bool(_silence_reasons)
                _silence_summary = " · ".join(_silence_reasons) if _silence_reasons else ""

                for anom in detect_anomalies(ticker, sig, prev_sig, app_data,
                                             edgar_filings=edgar_filings_cache,
                                             prev_conviction_scores=prev_conviction_scores):
                    # Per-Anomaly Cooldown-Override: EDGAR setzt eigene
                    # cooldown_key (mit Filing-Type-Suffix) + 24h-Dauer.
                    key   = anom.get("cooldown_key") or \
                            f"anomaly_{anom['trigger']}_{ticker}"
                    hours = anom.get("cooldown_hours")
                    if _anomaly_is_on_cooldown(key, state, hours=hours):
                        log.debug("Anomaly cooldown skip: %s", key)
                        continue
                    # EDGAR-Filings sind explizit von der Stille
                    # ausgenommen — sie haben Sofort-Charakter.
                    if _silence_active and anom.get("trigger") != "edgar_filing":
                        sig["push_silenced"]  = True
                        sig["silenced_reason"] = _silence_summary
                        new_signals[ticker]   = sig   # in-place persist für save_signals
                        log.info("Anomaly silenced (%s/%s) %s: %s",
                                 anom["trigger"], anom["severity"],
                                 ticker, _silence_summary)
                        continue
                    body = vix_warn_prefix + anom["message"]
                    # Conviction-Gating: Anomaly-Pushes (außer
                    # conviction_high selbst) gehen nur an ntfy, wenn
                    # der Ticker mindestens ``ANOMALY_CONVICTION_MIN_
                    # THRESHOLD`` Conviction hat. Ticker ohne
                    # Conviction-Score (None) pushen konservativ
                    # ungefiltert. push_history wird in jedem Fall
                    # geschrieben — bei unterdrücktem Push mit
                    # ``suppressed=True`` für UI-Transparenz.
                    #
                    # Coverage (Stand 12.05.2026): Gating greift auf
                    # ALLE Anomaly-Trigger — einzige Ausnahme ist
                    # ``conviction_high`` selbst, weil das DER Aktions-
                    # Push ist. (Der frühere ``monster_backup``-Trigger,
                    # der hier ebenfalls gegated wurde, ist seit
                    # 13.07.2026 komplett entfernt — monster_score ist
                    # unvalidiert und löst keinen Push mehr aus.)
                    _suppress = False
                    if anom.get("trigger") != "conviction_high":
                        if isinstance(_conv_today, (int, float)) \
                                and _conv_today < ANOMALY_CONVICTION_MIN_THRESHOLD:
                            _suppress = True
                        # Defensive (Phase 2 Coverage, 16.05.2026):
                        # Watchlist-Outsider ohne conviction_scores-Eintrag
                        # (Daten-Lücke trotz Phase-1-Coverage) konservativ
                        # unterdrücken — vermeidet Push-Spam wenn Conviction-
                        # Berechnung im Daily-Run fehlschlug. Top-10 ohne
                        # Conviction NICHT unterdrücken (das wäre ein
                        # Phase-1-Coverage-Defekt → S2-Health-Check fängt das).
                        elif _conv_today is None and ticker not in _top10_set:
                            _suppress = True
                    if _suppress:
                        _record_push(state, ticker, kind="anomaly",
                                     severity=anom.get("severity") or "default",
                                     trigger=anom.get("trigger"),
                                     body=body, success=False,
                                     suppressed=True,
                                     suppress_reason="conviction_below_threshold",
                                     conviction_score=_conv_today)
                        log.info("Anomaly suppressed (conviction<%d) %s/%s: %s",
                                 ANOMALY_CONVICTION_MIN_THRESHOLD,
                                 anom["trigger"], anom["severity"], ticker)
                        continue
                    _ok = _send_anomaly_ntfy(ticker, body)
                    _record_push(state, ticker, kind="anomaly",
                                 severity=anom.get("severity") or "default",
                                 trigger=anom.get("trigger"),
                                 body=body, success=_ok,
                                 conviction_score=_conv_today)
                    if _ok:
                        _anomaly_set_cooldown(key, state)
                        n_alerts += 1
                        log.info("Anomaly push (%s/%s): %s",
                                 anom["trigger"], anom["severity"], body)
    # PROTECTED-ZONE-END: push-gate-silence-conviction

    t_elapsed = round(time.time() - t_start, 1)
    out = {
        "updated": now_berlin().isoformat(),
        "run_info": {
            "tickers_checked": len(tickers),
            "signals_active":  n_signals,
            "alerts_sent":     n_alerts,
            "elapsed_s":       t_elapsed,
            "market_phase":    phase,
        },
        "signals": new_signals,
    }

    save_signals(out)
    log.info("agent_signals.json aktualisiert.")
    # KI-Score-Coverage-Fix (11.10.2026) — Fehlerart-Zusammenfassung dieses
    # Laufs, rein informativ (kein Score-/Push-Effekt). Nur loggen wenn
    # mindestens ein Fall gezählt wurde, um leere Zeilen jeden Tick zu
    # vermeiden.
    if any(_KI_SENTIMENT_ERROR_COUNTS.values()):
        log.info("KI-Sentiment-Fehlerarten diesen Lauf: %s",
                  dict(_KI_SENTIMENT_ERROR_COUNTS))

    # Backtest-Returns nachführen: fälligen return_3d/5d/10d-Feldern den
    # aktuellen Close-Preis zuweisen. Idempotent; kein Einfluss wenn nichts fällig.
    try:
        update_backtest_returns()
    except Exception as exc:
        log.warning("update_backtest_returns Fehler: %s", exc)

    # Exit-Shadow-Forwards nachführen (separate Funktion + separates File,
    # Read-only). Idempotent; fertige Records werden übersprungen.
    try:
        update_exit_shadow_forwards()
    except Exception as exc:
        log.warning("update_exit_shadow_forwards Fehler: %s", exc)

    state["last_run"] = now_berlin().isoformat()

    # ── Tägliche Zusammenfassung um 16:30 ET ────────────────────────────────
    if SEND_DAILY_SUMMARY and _is_summary_window():
        today_iso = now_berlin().date().isoformat()
        last_summary = state.get("last_daily_summary", "")
        if last_summary != today_iso:
            log.info("Tages-Zusammenfassung wird gesendet …")
            sent_summary = send_daily_summary(
                new_signals, tickers, phase, t_elapsed, n_alerts,
            )
            if sent_summary:
                state["last_daily_summary"] = today_iso
        else:
            log.debug("Tages-Zusammenfassung bereits heute gesendet — übersprungen.")

    # Phase 2 Exit-Push-Pipeline (Stufe 3b-3b — alle Klassen scharf).
    # process_exit_signals liest exit_state aus app_data und sendet
    # echte ntfy-Pushes für Eskalation (once-per-cross), Warnung
    # (12h-Cooldown) und Trigger (24h pro Ticker × Trigger-Name).
    # Cooldown-State wird in state["exit_cooldowns"] R/W geführt;
    # save_state(state) am Run-Ende persistiert Warnung/Trigger-
    # Cooldowns. Eskalation setzt KEINEN Cooldown — der Cross gegen
    # prev_exit_pressure ist selbst-limitierend.
    try:
        process_exit_signals(app_data, state)
    except Exception as exc:
        log.warning("process_exit_signals fehlgeschlagen: %s", exc)

    # Snapshot der aktuellen conviction_scores nach state schreiben —
    # nächster Tick vergleicht damit, ob ein Threshold-Crossing
    # vorliegt. Wir speichern nur den Score (Float), nicht das ganze
    # Components-Dict — der Vergleich braucht nur den Skalarwert.
    try:
        _conv_now = app_data.get("conviction_scores") or {}
        state["prev_conviction_scores"] = {
            t: float(v["score"])
            for t, v in _conv_now.items()
            if isinstance(v, dict) and isinstance(v.get("score"), (int, float))
        }
    except (TypeError, ValueError, KeyError) as exc:
        log.debug("prev_conviction_scores-Snapshot fehlgeschlagen: %s", exc)

    save_state(state)

    # Health-Check Phase 2 PR 3 — Tier-3-Provider-Aggregator-Zeilen.
    # Pro Provider eine Zeile, sofern calls > 0 (call_attempted-Gating).
    # Provider, die niemals gefeuert haben (z. B. STOCKTWITS_ENABLED=False
    # → fetch_stocktwits_sentiment returnt sofort default-dict; success_
    # check rates it als failure, calls=N>0), bekommen trotzdem eine Zeile
    # — das ist intentional, damit Drift erkennbar bleibt.
    try:
        for prov_key, acct in (
            ("stocktwits",  _STOCKTWITS_ACCT),
            ("uoa",         _UOA_ACCT),
            ("news_rss",    _NEWS_RSS_ACCT),
            ("edgar_8k",    _EDGAR_8K_ACCT),
            ("edgar_form4", _EDGAR_FORM4_ACCT),
            ("edgar_13d_g", _EDGAR_13D_G_ACCT),
        ):
            if acct["calls"] <= 0:
                continue
            if prov_key.startswith("edgar_") and acct["failures"] > 0:
                # EDGAR Fix (a): einmal je Lauf sichtbar im Workflow-Log.
                log.warning("%s: %d/%d SEC-Abrufe fehlgeschlagen — %s",
                            prov_key, acct["failures"], acct["calls"],
                            acct.get("last_error_repr") or "ohne Fehlertext")
            try:
                health_check.record_provider_call(
                    provider=prov_key,
                    tier=HEALTH_CHECK_PROVIDER_TIER.get(prov_key, 3),
                    latency_ms=acct["latency_ms"],
                    http_status=200 if acct["successes"] > 0 else None,
                    item_count=acct["successes"],
                    error=None if acct["failures"] == 0
                          else (acct.get("last_error_repr")
                                or f"{acct['failures']}/{acct['calls']} calls failed"),
                    run_phase="ki_agent_tick",
                )
            except Exception as _hc_exc:
                log.debug("%s provider-record skipped: %s", prov_key, _hc_exc)
    except Exception as exc:
        log.warning("tier3 provider-aggregator-records failed: %s", exc)

    # Haiku-Sichtbarkeit (22.11.2026, Vorschlag A): eine Zeile je Lauf im
    # bestehenden provider_health-Schema. http_status 200, sobald die API
    # erreicht wurde (Erfolg oder Parse-Fehler) — Parse-Fehler lösen damit
    # KEINEN Provider-Alarm aus, sie stehen im Fehlertext und im Digest.
    try:
        _kw = _ki_sentiment_provider_kwargs()
        if _kw is not None:
            health_check.record_provider_call(**_kw)
    except Exception as exc:
        log.warning("ki_sentiment provider-record übersprungen: %s", exc)

    # Generischer Daten-Abdeckungs-Wächter (21.10.2026): persistiert je
    # Quelle eine Zeile in die gemeinsame coverage_history.jsonl (geteilt
    # mit generate_report.py). "erhalten" = erwartet − echte Fehler
    # (legitime Leer-Ergebnisse zählen NICHT als Fehler). KEIN Score-/
    # Conviction-/Push-Effekt, fail-soft.
    try:
        for _cov_q, _cov_acct in _COVERAGE_ACCT.items():
            try:
                _cov_erw = _cov_acct["n_erwartet"]
                _cov_erh = max(0, _cov_erw - _cov_acct["n_fehler"])
                health_check.persist_coverage_row(
                    _cov_q, _cov_erw, _cov_erh, _cov_acct["error_counts"],
                    n_mit_daten=_cov_acct["n_mit_daten"],
                    report_date_iso=trading_date.us_trading_date_iso(),
                    run_phase="ki_agent_tick")
            except Exception as _cov_exc:
                # log.warning statt log.debug (Befund-B-Fix 22.10.2026) —
                # ein echter Persist-Fehler blieb auf debug-Level
                # unsichtbar und hätte den stillen Idempotenz-Kollaps noch
                # schwerer diagnostizierbar gemacht.
                log.warning("coverage_history (%s) übersprungen: %s", _cov_q, _cov_exc)
    except Exception as exc:
        log.warning("coverage_history-aggregator failed: %s", exc)

    # Health-Check Phase 1 (S2/S3/S6 — agent-tick-relevante Invariants).
    # S1/S4/S5/S7 sind Daily-Run-Outputs (score_history-Schreibe, backtest-
    # Append, score_inflation_log-Persistenz, agent_signals selber) — im
    # ki_agent-Tick redundant bzw. tautologisch. Spec:
    # docs/health_check_spec.md. Fail-soft via run_and_record.
    try:
        _ad = app_data or {}
        health_check.run_and_record(
            run_phase="ki_agent_tick",
            ki_agent_only=True,
            setup_scores=_ad.get("setup_scores") or {},
            monster_scores=_ad.get("monster_scores") or {},
            positions=_ad.get("positions") or {},
        )
    except Exception as exc:
        log.warning("health_check (ki_agent_tick) fehlgeschlagen: %s", exc)

    print(
        f"Agent-Run {now_str}: {len(tickers)} Ticker geprüft, "
        f"{n_signals} Signale, {n_alerts} Alerts gesendet | "
        f"Reddit: {'geblockt' if reddit_blocked else ('ok' if reddit_ok else 'fail')} | "
        f"SEC: {'ok' if sec_ok else 'fail'} | "
        f"Termine: Earnings={n_earnings} Treffer, FDA={n_fda} Treffer, "
        f"SEC-relevant={n_sec_rel} Treffer | "
        f"Insider: {n_insider} Treffer, FINRA-SSR: {n_finra_ssr} Treffer, "
        f"Form4: {n_form4} Treffer | "
        f"Laufzeit: {t_elapsed}s",
        flush=True,
    )


if __name__ == "__main__":
    main()
