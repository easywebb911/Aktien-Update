"""Single-Source-of-Truth für State-Invariant-Persistenz (Phase 1).

Hintergrund: der score_history-Pruning-Bug (PR #119) blieb 11 Tage
unentdeckt, obwohl Symptome im Git-Log sichtbar waren. Der KI-Score-
Drift heute (14.05.2026) — agent_signals.json hatte alte Top-10,
Daily-Run rendert ohne KI-Score — wurde nur durch User-Report bemerkt.
Beide Klassen: Pipeline grün, Artefakt kaputt.

Dieses Modul wertet 7 State-Invariants nach jedem Daily-Run und nach
jedem ki_agent-Tick aus und schreibt eine Append-Only-Zeile pro Run
in ``health_check_log.jsonl``. Phase 1 ist silent Logging — kein Push.
Digest-Workflow (Phase 3) liest die Datei später und aggregiert.

Spec: ``docs/health_check_spec.md``. Schwellen: ``config.py``-
Konstanten ``HEALTH_CHECK_*``.

Modul-Speicherort: Repo-Root (analog ``score_inflation_log.py``,
``push_history.py``), weil zur Laufzeit vom Daily-Run und ki_agent
eingebunden — kein Tool-Skript.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import config  # für getattr-IST-Read im Konsistenz-Wächter (Projekt C)
import trading_date

# S4-Zeit-Gate (#346-Symmetrie): der Vintage-Guard appended einen postclose-
# Backtest-Eintrag erst ab report_date@16:20 ET (backtest_history.py:
# _VINTAGE_EASTERN / _VINTAGE_MKT_CLOSE). S4 spiegelt dieselbe Schwelle, damit
# er den Eintrag nicht VOR dem finalen Schluss erwartet (Vormittags-Fehlalarm).
# Seit 04.11.2026 dieselbe Quelle trading_date.US_CLOSE_FINAL_ET (vorher
# eigene 16:00-Kopie).
_S4_EASTERN   = ZoneInfo("America/New_York")
_S4_MKT_CLOSE = trading_date.US_CLOSE_FINAL_ET
from config import (
    CONSISTENCY_EXPECTED_STATE,
    DIGEST_CONSECUTIVE_THRESHOLD_OVERRIDES,
    HEALTH_CHECK_CUTOFF_DAYS,
    HEALTH_CHECK_S2_MIN_TICKERS,
    HEALTH_CHECK_S5_MIN_INFLATION_LINES,
    HEALTH_CHECK_S6_MIN_MONSTER_NONZERO,
    HEALTH_CHECK_S7_MIN_AGENT_OVERLAP,
    HEALTH_CHECK_S8_MAX_AGE_HOURS,
    HEALTH_CHECK_S14_MAX_AGE_HOURS,
    HEALTH_CHECK_S11_MAX_WORKDAYS_NO_PREMARKET,
    HEALTH_CHECK_S12_MAX_WORKDAYS_NO_POSTCLOSE,
    HEALTH_CHECK_S16_CRIT_ROWS,
    HEALTH_CHECK_S16_UNKNOWN_PCT,
    HEALTH_CHECK_S16_UNKNOWN_STREAK,
    HEALTH_CHECK_S16_MAX_TRADING_DAYS,
    S10_MUSS_FIELDS,
    S10_LAG_FIELDS,
    S10_OBSERVED_FIELDS,
    S10_WINDOW_SIZE,
    S10_MUSS_MIN_N,
    S10_LAG_MIN_AGED_N,
    SETUP_EDGE_FREEZE_DATE,
    SETUP_EDGE_FREEZE_N_TARGET,
    KI_SCORE_FREEZE_DATE,
    KI_SCORE_FREEZE_N_TARGET,
    EVAL_RESULTS_FILE,
    BACKTEST_FILE,
    EARNINGS_FIELDS_DIGEST_KEYS,
    OPTIONS_CHAIN_RAW_FILE,
    OPTIONS_CHAIN_RAW_DIGEST_ATM_RANGE,
    NEWS_COVERAGE_LOG_FILE,
    NEWS_COVERAGE_WARN_WINDOW_HOURS,
    APEWISDOM_ATTENTION_LOG_FILE,
    COVERAGE_LOG_ENABLED,
    COVERAGE_LOG_FILE,
    COVERAGE_QUELLEN,
    COVERAGE_WARN_WINDOW_HOURS,
    COVERAGE_SILENT_EMPTY_WINDOW_HOURS_DENSE,
    COVERAGE_SILENT_EMPTY_WINDOW_HOURS_SPARSE,
    COVERAGE_SILENT_EMPTY_DENSE_QUELLEN,
    COVERAGE_SILENT_EMPTY_SPARSE_QUELLEN,
)

# Digest-State-Datei für S8-Invariant (single source of truth über
# Digest-Push-Health). Lese-only — geschrieben von
# scripts/health_check_digest.py.
DIGEST_STATE_FILE = "health_check_digest_state.json"

# Score-Inflation-Log-Datei für S11/S12-Invarianten (Phasen-Sammel-
# Frequenz). Analog DIGEST_STATE_FILE — Modul-Attribut, damit Tests die
# Datei via ``patch.object(hc, "SCORE_INFLATION_LOG_FILE", ...)`` umlenken
# können. Lese-only — geschrieben von score_inflation_log.py.
SCORE_INFLATION_LOG_FILE = "score_inflation_log.jsonl"

# Gist-Pull-State-Datei für S14-Invariant (Gist-Pull-Liveness). Analog
# DIGEST_STATE_FILE — Modul-Attribut, damit Tests die Datei via
# ``patch.object(hc, "GIST_PULL_STATE_FILE", ...)`` umlenken können.
# Lese-only — geschrieben von scripts/pull_gist_data.py (#310), NUR im
# HTTP-Gist-Erfolgszweig. Schreiblogik NICHT von hier verändern.
GIST_PULL_STATE_FILE = "gist_pull_state.json"

log = logging.getLogger(__name__)

LOG_FILE = "health_check_log.jsonl"
SCHEMA_V = 1

# Phase 2 — Provider-Health-Persistenz (analog state_fails-Logging).
# Eine Zeile pro Provider pro Run. Schema siehe Spec:
# docs/health_check_spec.md Z. 86–101.
LOG_FILE_PROVIDER = "provider_health.jsonl"
SCHEMA_V_PROVIDER = 1


def _today_iso_from_ts(run_ts: datetime) -> str:
    """ISO-Datum (YYYY-MM-DD) im US-Eastern-Slot. Match zur Daily-Run-
    Persistenz in ``score_history.json``, die ebenfalls ET-Datum nutzt."""
    if run_ts.tzinfo is None:
        run_ts = run_ts.replace(tzinfo=timezone.utc)
    # ET-Datum, weil score_history "DD.MM.YYYY"-Strings im ET-Slot schreibt.
    # Hier reicht UTC-Date für die crit-Invariant — der ki_agent-Run um
    # 02:56 UTC ist noch der gestrige ET-Tag, würde S1 fälschlich failen.
    # Lösung: wir konvertieren in ET nur wenn benötigt; hier UTC-iso als
    # Default, der Caller kann today_iso überschreiben.
    return run_ts.astimezone(timezone.utc).strftime("%Y-%m-%d")


def _score_history_has_today(score_history: dict | None,
                             ticker: str,
                             today_iso: str) -> bool:
    """``score_history[ticker]`` letzter Eintrag hat heutiges Datum?

    Akzeptiert beide Formate: 2-Tuple ``[date, score]`` und 3-Tuple
    ``[date, score, drivers]``. Datum kann ISO oder ``DD.MM.YYYY`` sein
    — beide auf ISO normalisieren für den Vergleich.
    """
    if not score_history or not isinstance(score_history, dict):
        return False
    entries = score_history.get(ticker) or []
    if not entries:
        return False
    last = entries[-1]
    if isinstance(last, dict):
        raw = last.get("date") or ""
    elif isinstance(last, (list, tuple)) and last:
        raw = last[0]
    else:
        return False
    if not isinstance(raw, str):
        return False
    iso = _normalize_date(raw)
    return iso == today_iso


def _normalize_date(raw: str) -> str:
    """``DD.MM.YYYY`` oder ``YYYY-MM-DD`` → ISO ``YYYY-MM-DD``."""
    if "-" in raw and len(raw) >= 10:
        return raw[:10]
    if "." in raw:
        try:
            d, m, y = raw.split(".")
            return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"
        except (ValueError, TypeError):
            return raw
    return raw


def _digest_age_hours(now_utc: datetime,
                       state_path: str | None = None) -> float | None:
    """Alter (in Stunden) seit dem letzten erfolgreichen Digest-Workflow-Lauf.

    Liest ``last_successful_run`` (ISO-Timestamp) aus
    ``health_check_digest_state.json`` und gibt das Alter relativ zu
    ``now_utc`` zurück. Returnt ``None`` wenn:
    - Datei fehlt (S8 wird übersprungen, S2/S3 würden vorher schon
      einen frischen Setup-Stand zeigen)
    - Feld fehlt / nicht parsebar / ``None`` (Erstaufsetzen)
    - JSON kaputt

    Damit S8 erst dann warnt, wenn die Pipeline schon mal erfolgreich
    war — keine false positives beim Erstaufsetzen.

    **Referenz-Wechsel 29.05.2026:** vorher las S8 ``last_digest_sent``
    (YYYY-MM-DD) und nahm Mitternacht UTC des Datums als Referenz. Das
    erzeugte bei stabilem Cron-Drift (Digest fährt regulär ~12:00 UTC
    durch statt 08:47 UTC) einen systematischen ~12 h Bias gegenüber
    der echten Push-Zeit. Beleg: am 29.05 um 11:41Z mass S8 35.7 h
    (Mitternacht 28.05 → 29.05 11:41 UTC), obwohl der echte Abstand
    zur 28.05 12:04Z-Push-Zeit nur 23.6 h betrug → täglicher false-
    positive S8-warn um den Vormittag.

    ``last_successful_run`` ist ein **ISO-Timestamp** (Sekunden-Auflösung)
    und gibt die echte Workflow-Lauf-Zeit — keine Mitternacht-
    Konvention. Konsistent mit der Spec (Liveness-Marker für „Digest-
    Workflow lief zuletzt durch"). Geschrieben EXKLUSIV von
    ``scripts/health_check_digest.py:307`` (überprüft per Vorab-Grep),
    daher echter Digest-Liveness-Marker (kein häufig-aktualisierendes
    Fremdsystem hält das Feld künstlich frisch).

    ``_already_sent_today`` (mehrfach-Trigger-Schutz im Digest-Script)
    nutzt weiterhin ``last_digest_sent`` (YYYY-MM-DD) — Zwei-Felder-
    Architektur ist bewusst, beide Felder werden vom selben Workflow-
    Lauf-Block geschrieben.

    ``state_path`` wird zur Aufruf-Zeit aus dem Modul-Attribut gelesen
    (kein Default-Argument-Binding), damit Tests die Datei via
    ``patch.object(hc, "DIGEST_STATE_FILE", ...)`` umlenken können.
    """
    path = state_path if state_path is not None else DIGEST_STATE_FILE
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None
    raw = state.get("last_successful_run")
    if not isinstance(raw, str) or not raw:
        return None
    try:
        # ISO-8601 mit/ohne ``Z``-Suffix. Python 3.11+ akzeptiert ``Z``
        # nativ; defensive auf +00:00 normalisieren für ältere Releases.
        run_dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    # Sicherstellen, dass run_dt timezone-aware ist (kann naiv sein wenn
    # ein Schreibpfad mal ohne Z geschrieben hat).
    if run_dt.tzinfo is None:
        run_dt = run_dt.replace(tzinfo=timezone.utc)
    delta = now_utc - run_dt
    return delta.total_seconds() / 3600.0


def _iso_marker_age_hours(now_utc: datetime, path: str,
                          field: str) -> float | None:
    """Alter (h) seit einem ISO-UTC-Liveness-Marker-Feld in einer State-Datei.

    Kanonische, wiederverwendbare Parsing-Logik — algorithmisch identisch zu
    ``_digest_age_hours`` (S8), aber generisch über ``path`` + ``field``.
    Genutzt von ``_gist_pull_age_hours`` (S14). ``_digest_age_hours`` (S8)
    behält bewusst seine eigene Inline-Kopie, weil ``test_12`` in
    ``mock_test_s8_last_successful_run.py`` die S8-Funktion per Source-
    Inspektion an ``state.get("last_successful_run")`` im eigenen Body bindet
    — eine spätere Vereinheitlichung müsste diesen Test mit-generalisieren.

    Returnt ``None`` (= Invariant SKIP, kein Fail) bei: Datei fehlt, JSON
    kaputt, Feld fehlt/``None``/nicht-str, Timestamp unparsebar. tz-naiver
    Timestamp → defensive als UTC interpretiert. Reine Funktion ohne
    Side-Effects; gleicher Input → gleiches Ergebnis (deterministisch).
    """
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None
    raw = state.get(field)
    if not isinstance(raw, str) or not raw:
        return None
    try:
        # ISO-8601 mit/ohne ``Z``-Suffix (Python 3.11+ akzeptiert ``Z`` nativ;
        # defensive auf +00:00 normalisieren für ältere Releases).
        marker_dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    if marker_dt.tzinfo is None:
        marker_dt = marker_dt.replace(tzinfo=timezone.utc)
    return (now_utc - marker_dt).total_seconds() / 3600.0


def _gist_pull_age_hours(now_utc: datetime,
                         state_path: str | None = None) -> float | None:
    """Alter (h) seit dem letzten erfolgreichen Gist-Pull (S14-Liveness).

    Liest ``last_successful_gist_pull`` (ISO-UTC) aus
    ``gist_pull_state.json`` (geschrieben von ``scripts/pull_gist_data.py``
    NUR im HTTP-Gist-Erfolgszweig, #310). ``None`` → S14 SKIP (Datei fehlt
    vor dem ersten erfolgreichen Pull / Feld null / unparsebar) — keine
    false positives beim Erstaufsetzen, exakt analog S8.

    ``state_path`` wird zur Aufruf-Zeit aus dem Modul-Attribut gelesen,
    damit Tests die Datei via ``patch.object(hc, "GIST_PULL_STATE_FILE",
    ...)`` oder direktes ``state_path``-Argument umlenken können.
    """
    path = state_path if state_path is not None else GIST_PULL_STATE_FILE
    return _iso_marker_age_hours(now_utc, path, "last_successful_gist_pull")


# S12: zulässige Slots eines echten Postclose — abends (tsp postclose) oder
# Nachtlauf vor 09:30 ET (tsp premarket, Variante A, Berichtstag = letzter
# Handelstag). Gedriftete Tagläufe (open/midday/preclose) zählen nicht.
_S12_POSTCLOSE_TSP = ("postclose", "premarket")


def _last_phase_run_age_workdays(
    target_run_phase: str,
    target_tsp: "str | tuple[str, ...]",
    now_utc: datetime,
    log_path: str | None = None,
) -> int | None:
    """Werktage (Mo–Fr) seit dem letzten ECHTEN Phasen-Run im
    ``score_inflation_log.jsonl``.

    Definition „echter Phasen-Run": ``run_phase == target_run_phase``
    UND ``trading_session_phase == target_tsp`` (z. B. ``premarket``+
    ``premarket`` oder ``postclose``+``postclose``). Damit werden
    gedriftete Crons (run_phase=premarket aber tsp=open/midday) korrekt
    NICHT als echter premarket-Run gezählt.

    Werktag-Zählung Mo–Fr ab dem Tag NACH dem letzten Run-Datum bis
    ``now_utc`` (inkl.) — analog ``ki_agent._trading_days_elapsed`` /
    ``_s10_trading_days_elapsed``. Feiertage werden vereinfacht ignoriert;
    durch das absence-of-write-Muster sicher: an Feiertagen/Wochenenden
    feuern Crons strukturell nicht, daher entstehen keine false-positives.

    Returnt ``None`` wenn:
    - Datei fehlt (Erstaufsetzen — analog ``_digest_age_hours``)
    - keine matchende Zeile vorhanden
    - JSON/Datums-Parse-Fehler

    ``target_tsp`` darf ein Tupel sein (mehrere zulässige Slots) — S12
    nutzt das für den Postclose-Nachtlauf (Variante A, seit 14.11.2026):
    ein Postclose zwischen 00:00 und 09:30 ET hat tsp ``premarket``,
    berichtet aber gültig für den letzten Handelstag (Wächter 03.12.2026).

    ``log_path`` wird zur Aufruf-Zeit aus dem Modul-Attribut gelesen
    (kein Default-Argument-Binding), damit Tests die Datei via
    ``patch.object(hc, "SCORE_INFLATION_LOG_FILE", ...)`` umlenken können.
    """
    path = log_path if log_path is not None else SCORE_INFLATION_LOG_FILE
    if not os.path.exists(path):
        return None
    accepted = ((target_tsp,) if isinstance(target_tsp, str)
                else tuple(target_tsp))
    latest_ts: str | None = None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if (row.get("run_phase") == target_run_phase
                        and row.get("trading_session_phase") in accepted):
                    ts = row.get("run_ts")
                    if (isinstance(ts, str)
                            and (latest_ts is None or ts > latest_ts)):
                        latest_ts = ts
    except OSError:
        return None
    if not latest_ts:
        return None
    try:
        last_dt = datetime.fromisoformat(latest_ts.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    last_date = last_dt.date()
    today = now_utc.date()
    if last_date >= today:
        return 0
    n = 0
    d = last_date
    while d < today:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return n


# ── S15 — Postclose des letzten Handelstags fehlt (06.11.2026) ────────────
# Anlass: Postclose 04.11.2026 ausgefallen (GitHub verwarf vermutlich den
# wartenden Lauf beim Cron-Wechsel #656) und 27.08.2026 (Mitternachts-Falle:
# Lauf startete nach 00:00 ET, Berichtsdatum = Folgetag, Vintage-Guard skippte
# pre_open). S12 meldet erst nach > 2 Werktagen. S15 macht EINEN fehlenden Tag
# im nächsten Digest sichtbar — nur warn: Nachholen ist praktisch unmöglich
# (Berichtsdatum = heutiger ET-Tag, sauber nur bis 23:59 ET desselben Tages).


def _last_us_trading_day_before(et_day: date) -> date:
    """Letzter US-Handelstag strikt VOR ``et_day`` (Mo–Fr, ohne
    ``config.US_MARKET_HOLIDAYS`` — dieselbe Kalender-Quelle wie S4)."""
    d = et_day - timedelta(days=1)
    for _ in range(14):
        if d.weekday() < 5 and d.isoformat() not in config.US_MARKET_HOLIDAYS:
            return d
        d -= timedelta(days=1)
    return d


# S15-Zusatz (Variante A, 14.11.2026, open_item s15-vintage-skip-waechter):
# ein Postclose-Lauf, dessen Backtest-Append der Vintage-Guard wegen der
# UHRZEIT verwirft (pre_open / before_close / after_window), ist genau das
# Rückfall-Signal der Berichtsdatum-Falle (27.08./04.11.2026). Holiday-/
# Vortags-Bar-Skips je Eintrag (holiday_or_prior_bar) sind erwartet → kein Fail.
_S15_VINTAGE_TIME_REASONS = ("pre_open", "before_close", "after_window")
_S15_VINTAGE_LOOKBACK_H = 26


_S15_UNFILLABLE_REASON = "zeile_nicht_fuellbar"   # Fix B (14.11.2026)


def _postclose_vintage_time_skips(path: str, now_utc: datetime,
                                  lookback_h: int = _S15_VINTAGE_LOOKBACK_H,
                                  reasons: tuple = _S15_VINTAGE_TIME_REASONS) -> list[dict]:
    """Zeit-bedingte Postclose-Verwürfe aus ``vintage_guard_log.jsonl`` der
    letzten ``lookback_h`` Stunden. Nur lesend, fail-soft (fehlende/kaputte
    Datei oder Zeile → ignoriert). Das Log schreibt nur der Postclose-Append."""
    out: list[dict] = []
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    cutoff = now_utc - timedelta(hours=lookback_h)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            lines = fh.readlines()
    except (OSError, UnicodeDecodeError):
        return out
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict) or rec.get("reason") not in reasons:
            continue
        try:
            ts = datetime.strptime(str(rec.get("ts_utc")), "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        if cutoff <= ts <= now_utc + timedelta(minutes=5):
            out.append(rec)
    return out


def _postclose_missing_last_trading_day(now_utc: datetime,
                                        backtest_path: str) -> str | None:
    """Datum (``DD.MM.YYYY``) des letzten Handelstags VOR dem heutigen ET-Tag,
    wenn ``backtest_path`` für ihn KEINEN Eintrag hat — sonst ``None``.

    Nur lesend. ``None`` (= kein Fail) auch, wenn die Datei fehlt/unlesbar
    ist oder der Tag älter ist als der älteste Nicht-Bootstrap-Eintrag
    (90-Tage-Prune bzw. Tests mit altem Datum → kein Fehlalarm)."""
    try:
        with open(backtest_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(data, list):
        return None
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    ltd = _last_us_trading_day_before(now_utc.astimezone(_S4_EASTERN).date())
    dates: set[date] = set()
    for e in data:
        if not isinstance(e, dict) or e.get("source") == "bootstrap":
            continue
        try:
            dates.add(datetime.strptime(str(e.get("date")), "%d.%m.%Y").date())
        except (TypeError, ValueError):
            continue
    if not dates or ltd < min(dates) or ltd in dates:
        return None
    return ltd.strftime("%d.%m.%Y")


# ── S17 — Rolling-Fenster max_gain_pct/max_drawdown_pct abgeschnitten (13.11.2026)
# Befund (Nachtrag Gipfel-Bericht 12.11.2026, open_item
# max-gain-rolling-fenster-abgeschnitten): das Rolling-Update endete früher nach
# 14 Kalendertagen (UTC-Datum) — bei Feiertagen, fehlenden Postclose-Läufen oder
# Läufen nach Mitternacht UTC blieb das Fenster vor Tag 10 stehen, und der
# append-only-Export fror den Wert ein (12/665 Zeilen im ersten Paper-C-Fenster).
# S17 vergleicht gereifte Export-Zeilen mit der Neuberechnung aus den OHLC-Zeilen
# in ``outcome_path.jsonl`` (Tag 0–10). „Abgeschnitten“ = gespeicherter Wert
# kleiner (max_gain) bzw. weniger negativ (max_drawdown) als das volle Fenster
# um > _S17_TOL_FULL pp UND passt (± _S17_TOL_PREFIX pp) zu einem kürzeren
# Fenster D..Tag k (k < 10). So stören unterschiedliche Kursanpassungen der
# beiden Abrufe nicht. Zusätzlich zählt S17 Export-Zeilen mit
# ``rolling_window_n`` < 11 (neue Regel, Fenster bei Export unvollständig).
# BLIND: Ausgabe nur Zählungen — keine Werte, keine Ticker, keine Treffer-Zählung.
# warn nur für Zeilen mit Einstieg ≥ ROLLING_WINDOW_FIX_FROM (Rückfall nach dem
# Fix); ältere abgeschnittene Zeilen stehen als „Altbestand“ im Detail (bekannt,
# Korrektur ist eine eigene Entscheidung).
_S17_TOL_FULL = 0.5
_S17_TOL_PREFIX = 0.3


def _s17_prefix_metrics(bars: list, k: int):
    """(max_gain, max_drawdown) in % über bars[0..k] — gleiche Formel wie
    backtest_history._compute_max_gain_pct/_compute_max_drawdown (laufendes
    Tief bzw. Hoch ab D). None bei < 2 Zeilen."""
    if k < 1 or len(bars) <= k:
        return None
    lo = hi = None
    mg = dd = None
    for b in bars[:k + 1]:
        h, l = float(b["h"]), float(b["l"])
        lo = l if lo is None else min(lo, l)
        hi = h if hi is None else max(hi, h)
        g = (h / lo - 1.0) * 100.0
        d = (l / hi - 1.0) * 100.0
        mg = g if mg is None else max(mg, g)
        dd = d if dd is None else min(dd, d)
    return mg, dd


def _s17_is_truncated(stored, full, prefixes, sign: int) -> bool:
    """sign=+1 für max_gain (abgeschnitten = kleiner), −1 für max_drawdown
    (abgeschnitten = größer, also weniger negativ)."""
    if not _finite_num(stored) or full is None:
        return False
    if sign * (full - stored) <= _S17_TOL_FULL:
        return False
    return any(p is not None and abs(p - stored) <= _S17_TOL_PREFIX for p in prefixes)


def _finite_num(x) -> bool:
    return (isinstance(x, (int, float)) and not isinstance(x, bool)
            and math.isfinite(float(x)))


def _s17_price_from() -> date | None:
    try:
        return date.fromisoformat(str(config.TRUTH_CHECK_ENTRY_PRICE_FROM))
    except (AttributeError, ValueError, TypeError):
        return None


def _is_us_trading_day_s17(d: date) -> bool:
    """Mo–Fr und kein Eintrag in ``config.US_MARKET_HOLIDAYS`` (wie S4/S15)."""
    if d.weekday() >= 5:
        return False
    hol = getattr(config, "US_MARKET_HOLIDAYS", frozenset())
    return d not in hol and d.isoformat() not in hol


def s17_rolling_window_counts(export_path: str, outcome_path: str,
                              fix_from: date | None = None) -> dict | None:
    """Zählt abgeschnittene Rolling-Fenster. Returnt ``{"geprueft", "neu",
    "alt", "unvollstaendig"}`` oder None, wenn eine Datei fehlt/unlesbar ist.
    Pure Lesepfad; Ausgabe nur Zählungen."""
    fix_from = fix_from or getattr(config, "ROLLING_WINDOW_FIX_FROM", None)
    full_n = int(getattr(config, "ROLLING_WINDOW_TRADING_DAYS", 10)) + 1
    try:
        bars_by = {}
        close_by = {}
        with open(outcome_path, "r", encoding="utf-8") as fh:
            for ln in fh:
                try:
                    r = json.loads(ln)
                except (ValueError, TypeError):
                    continue
                bars = r.get("bars") if isinstance(r, dict) else None
                if (isinstance(bars, list) and len(bars) >= full_n
                        and all(isinstance(b, dict) and _finite_num(b.get("h"))
                                and _finite_num(b.get("l")) and float(b["l"]) > 0
                                for b in bars[:full_n])):
                    bars_by[(r.get("ticker"), r.get("date"))] = bars[:full_n]
                if isinstance(r, dict):
                    cd = r.get("close_d")
                    if _finite_num(cd) and float(cd) > 0:
                        close_by[(r.get("ticker"), r.get("date"))] = (
                            float(cd),
                            bool(r.get("split_im_fenster")) or bool(r.get("dividende_im_fenster")))
        rows = []
        with open(export_path, "r", encoding="utf-8") as fh:
            for ln in fh:
                try:
                    r = json.loads(ln)
                except (ValueError, TypeError):
                    continue
                if isinstance(r, dict):
                    rows.append(r)
    except OSError:
        return None
    seen = set()
    out = {"geprueft": 0, "neu": 0, "alt": 0, "unvollstaendig": 0,
           # Schritt 2 (14.11.2026): Preis- und Datums-Plausibilität.
           "preis_geprueft": 0, "preis_neu": 0, "preis_alt": 0, "preis_aktion": 0,
           "kein_handelstag_neu": 0, "kein_handelstag_alt": 0}
    price_from = _s17_price_from()
    tol_pct = float(getattr(config, "TRUTH_CHECK_ENTRY_PRICE_TOL_PCT", 0.02))
    for r in rows:
        key = (r.get("ticker"), r.get("date"))
        if key in seen:
            continue
        seen.add(key)
        try:
            d = datetime.strptime(str(r.get("date")), "%d.%m.%Y").date()
        except (ValueError, TypeError):
            continue
        is_new = fix_from is not None and d >= fix_from
        p_new = price_from is not None and d >= price_from
        if not _is_us_trading_day_s17(d):
            out["kein_handelstag_neu" if p_new else "kein_handelstag_alt"] += 1
        ep = r.get("entry_price")
        cinfo = close_by.get(key)
        if cinfo is not None and _finite_num(ep) and float(ep) > 0:
            out["preis_geprueft"] += 1
            cd, action = cinfo
            if abs(float(ep) - cd) / cd * 100.0 > tol_pct + 1e-9:
                if action:
                    out["preis_aktion"] += 1
                else:
                    out["preis_neu" if p_new else "preis_alt"] += 1
        n_win = r.get("rolling_window_n")
        if "rolling_window_n" in r and not (isinstance(n_win, int) and n_win >= full_n):
            out["unvollstaendig"] += 1
        bars = bars_by.get(key)
        if bars is None:
            continue
        out["geprueft"] += 1
        full = _s17_prefix_metrics(bars, full_n - 1)
        pref = [_s17_prefix_metrics(bars, k) for k in range(1, full_n - 1)]
        trunc = (_s17_is_truncated(r.get("max_gain_pct"), full[0], [p[0] for p in pref if p], +1)
                 or _s17_is_truncated(r.get("max_drawdown_pct"), full[1], [p[1] for p in pref if p], -1))
        if trunc:
            out["neu" if is_new else "alt"] += 1
    return out


def evaluate_s17_rolling_window(export_path: str, outcome_path: str,
                                fix_from: date | None = None) -> list[dict]:
    """S17 — höchstens EIN warn. Fehlende Dateien → SKIP (kein Fail)."""
    try:
        c = s17_rolling_window_counts(export_path, outcome_path, fix_from)
    except Exception:  # pragma: no cover — fail-soft
        return []
    if not c:
        return []
    fails = []
    if c["neu"] or c["unvollstaendig"]:
        fails.append({"id": "S17", "severity": "warn",
                      "detail": (f"Rolling-Fenster max_gain/max_drawdown vor Tag 10 "
                                 f"eingefroren: {c['neu']} Zeile(n) ab Fix-Naht abgeschnitten, "
                                 f"{c['unvollstaendig']} mit unvollständigem Fenster markiert "
                                 f"(geprüft {c['geprueft']}, Altbestand {c['alt']}) — nur "
                                 f"Zählung, keine Werte")})
    # Schritt 2 (14.11.2026): Preis-/Datums-Plausibilität des Exports. warn nur
    # für Einstiege ab TRUTH_CHECK_ENTRY_PRICE_FROM; ältere stehen als Altbestand.
    if c.get("preis_neu") or c.get("kein_handelstag_neu"):
        fails.append({"id": "S17", "severity": "warn",
                      "detail": (f"Export-Plausibilität: {c['preis_neu']} Zeile(n) mit "
                                 f"entry_price ≠ Schluss D (outcome_path), "
                                 f"{c['kein_handelstag_neu']} mit Datum an einem "
                                 f"Nicht-Handelstag (Preis geprüft {c['preis_geprueft']}, "
                                 f"mit Kapitalmaßnahme {c['preis_aktion']}, Altbestand "
                                 f"Preis {c['preis_alt']} / Datum {c['kein_handelstag_alt']}) "
                                 f"— nur Zählung, keine Werte")})
    return fails


# ── S16 — Wahrheits-Abgleich (08.11.2026) ─────────────────────────────────
# Liest NUR ``truth_check_log.jsonl`` (geschrieben von scripts/truth_check.py,
# eigener Workflow truth_check.yml) — kein Netz. Bewertet den LETZTEN Lauf:
#   warn  ab 1 Abweichungs-Zeile; crit ab HEALTH_CHECK_S16_CRIT_ROWS (3) in
#         einem Lauf ODER dieselbe Abweichung (datei/ticker/date/feld) in zwei
#         Läufen hintereinander (abweichende Zeilen prüft der nächste Lauf erneut).
#   warn  > HEALTH_CHECK_S16_UNKNOWN_PCT (30 %) der Zeilen unbekannt, ODER
#         derselbe Ticker HEALTH_CHECK_S16_UNKNOWN_STREAK (5) geprüfte Läufe in
#         Folge unbekannt.
#   warn  „läuft nicht“: kein Log, oder letzter Lauf älter als
#         HEALTH_CHECK_S16_MAX_TRADING_DAYS (2) US-Handelstage.
# ``neu_adjustiert`` (Dividende/Split im Fenster) ist KEIN Fail, nur Zähler.
# ``bekannt`` (geprüft, Eintrag in truth_check_known.json, 13.11.2026) ist KEIN
# Fail und zählt nicht für „dieselbe Abweichung in 2 Läufen“ — nur Info-Zähler.
_S16_DEFAULT_LOG = getattr(config, "TRUTH_CHECK_LOG_FILE", "truth_check_log.jsonl")


def _read_truth_check_log(path) -> list[dict] | None:
    """Gültige Log-Zeilen (älteste zuerst); ``None`` = Datei fehlt/unlesbar."""
    try:
        out = []
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if isinstance(obj, dict) and obj.get("run_ts"):
                    out.append(obj)
        return out
    except (OSError, UnicodeDecodeError):
        return None


def _s16_trading_days_since(run_ts: str, now_utc: datetime) -> int | None:
    """US-Handelstage im Intervall (ET-Datum des Laufs, heutiges ET-Datum]."""
    dt = _parse_iso_utc(run_ts)
    if dt is None:
        return None
    d0 = dt.astimezone(_S4_EASTERN).date()
    d1 = now_utc.astimezone(_S4_EASTERN).date()
    n, d = 0, d0 + timedelta(days=1)
    while d <= d1:
        if d.weekday() < 5 and d.isoformat() not in config.US_MARKET_HOLIDAYS:
            n += 1
        d += timedelta(days=1)
    return n


def _s16_unknown_total(line: dict) -> int:
    u = line.get("unbekannt") or {}
    return sum(int(v or 0) for v in u.values()) if isinstance(u, dict) else 0


def _s16_score_check_reasons(block) -> list[tuple[str, str]]:
    """Score-Abgleich (Fix B / Wächter, Easy-Entscheid 14.11.2026):
    warn ab 1 Zeile |Δ| ≥ 0,5; crit ab 3 Zeilen in einem Lauf ODER Wechsel
    über/unter 70 MIT |Δ| ≥ 0,5. Wechsel um 70 bei |Δ| < 0,5 nur Info (kein
    Fail). Modell reproduziert gespeicherte Scores nicht → warn (Messung
    kaputt). Pure, fail-soft."""
    if not isinstance(block, dict):
        return []
    if block.get("fehler"):
        return [("warn", f"Score-Abgleich fehlgeschlagen ({block.get('fehler')})")]
    out = []
    n = int(block.get("abw_ab_05") or 0)
    w = int(block.get("wechsel70_mit_abw") or 0)
    ex = ", ".join(f"{d.get('ticker')} {d.get('D')} {d.get('score_alt')}→{d.get('score_neu')}"
                   for d in (block.get("abweichungen") or [])[:3] if isinstance(d, dict))
    if n >= HEALTH_CHECK_S16_CRIT_ROWS or w >= 1:
        out.append(("crit", f"Score-Abgleich: {n} Zeile(n) |Δ| ≥ 0,5, {w} Wechsel um 70 "
                            f"({ex}) — Abend-Score weicht von endgültigen Kursen ab"))
    elif n >= 1:
        out.append(("warn", f"Score-Abgleich: {n} Zeile(n) |Δ| ≥ 0,5 ({ex})"))
    m = int(block.get("modell_nicht_reproduziert") or 0)
    if m:
        out.append(("warn", f"Score-Abgleich: Modell reproduziert {m} gespeicherte Score(s) "
                            f"nicht — Messung prüfen"))
    # Seit 08.12.2026: Guard nicht ladbar → verworfene Läufe werden wieder mit-
    # geprüft (mögliche Fehlalarme). Fehlendes Feld (Alt-Zeilen) wird nicht gewertet.
    if block.get("guard_verfuegbar") is False:
        out.append(("warn", "Score-Abgleich: Vintage-Guard nicht ladbar — verworfene Läufe "
                            "werden mitgeprüft (Abweichungen evtl. Fehlalarm)"))
    return out


def _s16_dev_text(d: dict) -> str:
    """Beispielzeile „TICKER DATUM FELD alt→neu“ für Digest/Health-Check. Für
    Einstiege im Blindfenster (fenster_riegel.anzeige_verdeckt, Easy-Entscheid
    13.12.2026) ohne Werte — die Zählungen bleiben unverändert. Riegel nicht
    ladbar → Werte verdeckt (lieber verdecken als zeigen)."""
    head = f"{d.get('ticker')} {d.get('date')} {d.get('feld')}"
    try:
        import fenster_riegel as _fr
        verdeckt = _fr.anzeige_verdeckt(d.get("date"))
    except Exception:  # noqa: BLE001 — nie den Digest brechen
        verdeckt = True
    if verdeckt:
        return f"{head} (Werte verdeckt bis Stichtag 1)"
    return f"{head} {d.get('alt')}→{d.get('neu')}"


def evaluate_s16_truth_check(path=None, *, now_utc: datetime | None = None) -> list[dict]:
    """S16 — höchstens EIN Fail-Dict (schlimmste Stufe, Gründe verbunden).
    Pure bis auf das Lesen des Logs; fail-soft (nie Exception)."""
    try:
        now = now_utc or datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        lines = _read_truth_check_log(path if path is not None else _S16_DEFAULT_LOG)
        if not lines:
            return [{"id": "S16", "severity": "warn",
                     "detail": "Wahrheits-Abgleich läuft nicht (kein Log)"}]
        last = lines[-1]
        reasons: list[tuple[str, str]] = []
        age = _s16_trading_days_since(last.get("run_ts"), now)
        if age is None or age > HEALTH_CHECK_S16_MAX_TRADING_DAYS:
            reasons.append(("warn", f"Wahrheits-Abgleich läuft nicht (letzter Lauf "
                                    f"{last.get('run_ts')}, {age} Handelstage alt)"))
        n_dev = int(last.get("abweichung") or 0)
        devs = [d for d in (last.get("abweichungen") or [])
                if isinstance(d, dict) and d.get("klasse") == "abweichung"]

        def _k(d):
            return (d.get("datei"), d.get("ticker"), d.get("date"), d.get("feld"))
        repeat = []
        if len(lines) >= 2:
            prev = {_k(d) for d in (lines[-2].get("abweichungen") or [])
                    if isinstance(d, dict) and d.get("klasse") == "abweichung"}
            repeat = [d for d in devs if _k(d) in prev]
        sample = ", ".join(_s16_dev_text(d) for d in devs[:3])
        if repeat:
            r0 = repeat[0]
            reasons.append(("crit", f"dieselbe Abweichung in 2 Läufen hintereinander "
                                    f"({len(repeat)}×, z. B. {_s16_dev_text(r0)})"))
        if n_dev >= HEALTH_CHECK_S16_CRIT_ROWS:
            reasons.append(("crit", f"{n_dev} Zeilen weichen ab ({sample})"))
        elif n_dev >= 1 and not repeat:
            reasons.append(("warn", f"{n_dev} Zeile(n) weichen ab ({sample})"))
        n_rows = int(last.get("n_zeilen") or 0) - int(last.get("nicht_pruefbar") or 0)
        n_unk = _s16_unknown_total(last)
        if n_rows > 0 and n_unk / n_rows * 100.0 > HEALTH_CHECK_S16_UNKNOWN_PCT:
            reasons.append(("warn", f"{n_unk} von {n_rows} Zeilen unbekannt "
                                    f"({n_unk / n_rows * 100.0:.0f} %)"))
        streaks = []
        for t in sorted((last.get("ticker_unbekannt") or {})):
            n = 0
            for ln in reversed(lines):
                tried = set(ln.get("ticker_geprueft") or [])
                if t not in tried:
                    continue
                if t in (ln.get("ticker_unbekannt") or {}):
                    n += 1
                else:
                    break
            if n >= HEALTH_CHECK_S16_UNKNOWN_STREAK:
                streaks.append(f"{t} ({n}×)")
        if streaks:
            reasons.append(("warn", "Ticker in Folge unbekannt: " + ", ".join(streaks)))
        reasons.extend(_s16_score_check_reasons(last.get("score_abgleich")))
        if not reasons:
            return []
        sev = "crit" if any(r[0] == "crit" for r in reasons) else "warn"
        return [{"id": "S16", "severity": sev,
                 "detail": "Wahrheits-Abgleich: " + "; ".join(r[1] for r in reasons)}]
    except Exception:  # pragma: no cover — nie den Lauf brechen
        return []


def truth_check_digest_line(path=None) -> str:
    """Eine Digest-Zeile aus dem LETZTEN Lauf. Fail-soft (nie Exception)."""
    try:
        lines = _read_truth_check_log(path if path is not None else _S16_DEFAULT_LOG)
        if not lines:
            return "🔍 Wahrheits-Abgleich: noch kein Lauf"
        ln = lines[-1]
        u = ln.get("unbekannt") or {}
        u_yahoo = int(u.get("yahoo_fehler") or 0)
        u_leer = int(u.get("ausdruecklich_leer") or 0)
        u_rl = int(u.get("rate_limit") or 0)
        md = ln.get("max_abs_delta")
        md_txt = (f"{float(md):.2f}".replace(".", ",") + " pp") if md is not None else "—"
        rl = f", Rate-Limit {u_rl}" if u_rl else ""
        n_bek = int(ln.get("bekannt") or 0)
        bek = f"{n_bek} bekannt (geprüft) · " if n_bek else ""
        # Einstiegstag fehlt in der Kursreihe (27.12.2026): max-Felder dort nicht
        # nachgerechnet (fehlt der Tag ganz, auch keine Renditen/entry_price --
        # das war schon vorher so) -- sichtbar, aber kein Alarm.
        n_ef = int(ln.get("einstiegstag_fehlt") or 0)
        ef = f"{n_ef} Einstiegstag fehlt (Kursfelder nicht prüfbar) · " if n_ef else ""
        return (f"🔍 Wahrheits-Abgleich: {int(ln.get('n_zeilen') or 0)} Zeilen · "
                f"{int(ln.get('abweichung') or 0)} Abweichung · "
                f"{int(ln.get('neu_adjustiert') or 0)} neu-adjustiert · "
                f"{bek}{ef}"
                f"{u_yahoo + u_leer + u_rl} unbekannt (Yahoo {u_yahoo}, leer {u_leer}{rl}) · "
                f"max |Δ| {md_txt}" + _score_check_digest_suffix(ln.get("score_abgleich")))
    except Exception:  # pragma: no cover — nie den Digest brechen
        return "🔍 Wahrheits-Abgleich: Status nicht ermittelbar"


def _score_check_digest_suffix(block) -> str:
    """Zusatz zur Digest-Zeile: Score-Abgleich (Fix B / Wächter). Leer, wenn
    in diesem Lauf kein Abend geprüft wurde."""
    if not isinstance(block, dict):
        return ""
    if block.get("fehler"):
        return " · Score-Abgleich: Fehler"
    n_ev = len(block.get("abende") or [])
    if not n_ev:
        return ""
    return (f" · Score-Abgleich {n_ev} Abend(e)/{int(block.get('zeilen') or 0)} Zeilen: "
            f"{int(block.get('abw_ab_05') or 0)} mit |Δ| ≥ 0,5, "
            f"Wechsel 70 {int(block.get('wechsel70_mit_abw') or 0)} "
            f"(Info {int(block.get('wechsel70_info') or 0)}), "
            f"Rangwechsel max {int(block.get('rang_wechsel_max') or 0)}")


# ── S10 — Daten-Integritäts-Check (Phase 1, minimal) ──────────────────────


def _s10_trading_days_elapsed(entry_date_str: str,
                               today: date | None = None) -> int:
    """Strikt Mo–Fr nach ``entry_date`` zählen (analog
    ``ki_agent._trading_days_elapsed``). Returnt -1 bei nicht parsebar.

    Wir duplizieren die Funktion bewusst hier, damit ``health_check.py``
    keine Cross-Import-Abhängigkeit zu ``ki_agent.py`` aufbauen muss
    (ki_agent importiert seinerseits health_check).
    """
    try:
        start = datetime.strptime(entry_date_str, "%d.%m.%Y").date()
    except (TypeError, ValueError):
        return -1
    today = today or datetime.now(timezone.utc).date()
    n = 0
    d = start
    while d < today:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return n


def _s10_load_v4_entries(bh_path: str = "backtest_history.json"
                         ) -> list[dict]:
    """Lädt backtest_history.json, filtert auf schema_v=4 + Wochenend-Filter.

    Wochenend-Filter: Einträge mit ``date.weekday() >= 5`` werden
    ausgeklammert. Die 96 Bestands-Leichen aus manuellen Sa/So-Triggern
    würden sonst LAG-Pfad permanent false-positive machen. PR #244 hat
    den Schreibschutz eingebaut, aber Bestandseinträge bleiben.

    Returnt 0 Einträge bei FileNotFound/Parse-Fehler — Caller skipt S10.
    """
    if not os.path.exists(bh_path):
        return []
    try:
        with open(bh_path, "r", encoding="utf-8") as fh:
            bh = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(bh, list):
        return []
    v4: list[dict] = []
    for e in bh:
        if not isinstance(e, dict):
            continue
        if e.get("backtest_schema_version") != 4:
            continue
        d_str = e.get("date", "")
        try:
            d_obj = datetime.strptime(d_str, "%d.%m.%Y").date()
        except (TypeError, ValueError):
            continue
        if d_obj.weekday() >= 5:
            continue  # Wochenend-Filter
        v4.append(e)
    return v4


def _s10_check_muss_field(entries: list[dict], field: str,
                           warn_pct: float, crit_pct: float,
                           window: int, min_n: int) -> dict | None:
    """Letzte ``window`` Einträge: wie viele Prozent haben das Feld auf
    ``None``? ``is None`` (nicht ``not v``) — sonst false-positive bei
    legitim-0-Werten wie ``score_trend_bonus=0.0``.

    Returnt None wenn n < min_n oder pct < warn_pct.
    """
    recent = entries[-window:] if window > 0 else entries
    n = len(recent)
    if n < min_n:
        return None
    n_null = sum(1 for e in recent if e.get(field) is None)
    pct = 100.0 * n_null / n if n > 0 else 0.0
    if pct >= crit_pct:
        sev = "crit"
    elif pct >= warn_pct:
        sev = "warn"
    else:
        return None
    return {
        "severity": sev, "field": field, "n": n, "n_null": n_null,
        "pct": pct,
    }


def _s10_check_lag_field(entries: list[dict], field: str,
                          lag_trading_days: int, warn_pct: float,
                          min_aged_n: int,
                          today: date | None = None) -> dict | None:
    """Einträge älter als ``lag_trading_days`` Trading-Tage: wie viele
    Prozent haben das Feld noch ``None``?

    Returnt None wenn aged_n < min_aged_n oder pct < warn_pct.
    LAG-Felder werden NIE als crit klassifiziert — fehlende Outcomes
    sind ärgerlich, nicht akut (kein Push-Block).
    """
    aged = [
        e for e in entries
        if _s10_trading_days_elapsed(e.get("date", ""), today)
            >= lag_trading_days
    ]
    n = len(aged)
    if n < min_aged_n:
        return None
    n_null = sum(1 for e in aged if e.get(field) is None)
    pct = 100.0 * n_null / n if n > 0 else 0.0
    if pct < warn_pct:
        return None
    return {
        "severity": "warn", "field": field, "n_aged": n, "n_null": n_null,
        "pct": pct, "lag": lag_trading_days,
    }


def _s10_check_unknown_fields(entries: list[dict]) -> set[str]:
    """Auto-Detect-WARN: welche Feld-Keys tauchen in V4-Einträgen auf,
    die weder in MUSS noch LAG noch OBSERVED stehen?

    Schema-Erweiterer wird durch den WARN gezwungen, das Feld zu
    klassifizieren — Premium-Ziel-Prinzip: das System bemerkt, was es
    nicht versteht.
    """
    known = (set(S10_MUSS_FIELDS.keys())
             | set(S10_LAG_FIELDS.keys())
             | set(S10_OBSERVED_FIELDS))
    seen: set[str] = set()
    for e in entries:
        seen |= set(e.keys())
    return seen - known


def evaluate_s10_data_integrity(bh_path: str = "backtest_history.json",
                                 today: date | None = None,
                                 ) -> list[dict]:
    """S10 main entry. Returnt Liste von Fail-Dicts im Standard-Format.

    Pure-Wrapper für leichtere Mock-Tests (Caller kann ``bh_path`` auf
    Test-Fixture umlenken). Wird von ``evaluate_state_invariants`` mit
    Default-Pfad aufgerufen.
    """
    v4 = _s10_load_v4_entries(bh_path)
    if not v4:
        # Kein V4-Eintrag (oder Datei fehlt) → S10 nichts zu sagen.
        # Kein Fail emittieren — S2 hat den Universum-Check eh schon.
        return []
    out: list[dict] = []
    # MUSS-Felder
    for field, cfg in S10_MUSS_FIELDS.items():
        res = _s10_check_muss_field(
            v4, field,
            warn_pct=cfg["warn_pct"], crit_pct=cfg["crit_pct"],
            window=S10_WINDOW_SIZE, min_n=S10_MUSS_MIN_N,
        )
        if res is None:
            continue
        out.append({
            "id":       "S10",
            "severity": res["severity"],
            "detail":   (f"MUSS-Feld {field!r}: {res['n_null']}/{res['n']} "
                         f"null ({res['pct']:.0f}%) in letzten "
                         f"{S10_WINDOW_SIZE} V4-Einträgen — "
                         f"Daten-Pipeline füllt nicht"),
        })
    # LAG-Felder
    for field, cfg in S10_LAG_FIELDS.items():
        res = _s10_check_lag_field(
            v4, field,
            lag_trading_days=cfg["lag_trading_days"],
            warn_pct=cfg["warn_pct"], min_aged_n=S10_LAG_MIN_AGED_N,
            today=today,
        )
        if res is None:
            continue
        out.append({
            "id":       "S10",
            "severity": res["severity"],
            "detail":   (f"LAG-Feld {field!r}: {res['n_null']}/{res['n_aged']} "
                         f"gealterte Einträge (≥ {res['lag']} Trading-Tage) "
                         f"haben kein Outcome ({res['pct']:.0f}%) — "
                         f"Rolling-Update-Pipeline füllt nicht"),
        })
    # Auto-Detect: unbekannte Felder
    unknown = _s10_check_unknown_fields(v4)
    if unknown:
        sample = ", ".join(sorted(unknown)[:5])
        more   = f" und {len(unknown) - 5} weitere" if len(unknown) > 5 else ""
        out.append({
            "id":       "S10",
            "severity": "warn",
            "detail":   (f"Unklassifizierte Felder in V4-backtest_history "
                         f"({len(unknown)}): {sample}{more} — "
                         f"in S10_MUSS_FIELDS / S10_LAG_FIELDS / "
                         f"S10_OBSERVED_FIELDS klassifizieren"),
        })
    return out


# ── S13: Daten-Reife-Gate (30.06.-Auswertungen) ─────────────────────────────


def _drg_count_mature(entries: list[dict]) -> tuple[int, int]:
    """Zählt (reif_return_5d, reif_return_10d) in einer Eintragsliste.

    „reif" = das jeweilige Forward-Label ist nicht ``None`` (Outcome
    gefüllt). Beide Felder werden GETRENNT gezählt — die 30.06.-Auswertung
    ist noch NICHT als Code codifiziert (kein Modul liest backtest_history
    für die Edge-Auswertung), darum melden wir return_5d UND return_10d
    parallel statt eine der beiden Definitionen vorwegzunehmen.
    """
    r5 = sum(1 for e in entries if e.get("return_5d") is not None)
    r10 = sum(1 for e in entries if e.get("return_10d") is not None)
    return r5, r10


def _consistency_checks(expected_state: dict,
                        actual_state: dict | None = None,
                        ) -> tuple[list[str], list[dict]]:
    """Konsistenz-Wächter (Projekt C): Soll vs. Ist je deklarierter
    config-Konstante. Pure.

    ``expected_state``: ``{config_const_name: soll_wert}`` (Single-Source
    ``CONSISTENCY_EXPECTED_STATE``). ``actual_state`` optional für Tests
    (Drift simulieren ohne config-Monkeypatch); ``None`` → IST live via
    ``getattr(config, name)``.

    Returnt ``(status_parts, fails)``: ``status_parts`` = kompakte
    ``name=ist/soll [OK|DRIFT]``-Strings (immer da), ``fails`` = ein
    warn-Fail (id ``S13``) PRO driftendem Wert (gleiche Form wie heute).

    Nur STABILE, getattr-lesbare Konstanten gehören in ``expected_state``
    — keine volatilen Tunables (Conviction-Schwellen), keine Crons/Literale
    (Sonderlogik, anderweitig abgedeckt durch S11/S12 + Provider-Health).
    """
    status_parts: list[str] = []
    fails: list[dict] = []
    for name, soll in expected_state.items():
        ist = (actual_state[name] if actual_state is not None
               else getattr(config, name, None))
        ok = (ist == soll)
        status_parts.append(f"{name}={ist!r}/{soll!r} [{'OK' if ok else 'DRIFT'}]")
        if not ok:
            fails.append({
                "id": "S13", "severity": "warn",
                "detail": (
                    f"Soll-Ist-Drift {name}: Soll={soll!r}, Ist={ist!r} — "
                    f"deklarierter Config-Zustand weicht vom realen ab"),
            })
    return status_parts, fails


def evaluate_data_maturity_gate(
    bh_path: str = "backtest_history.json",
    *,
    expected_state: dict | None = None,
    actual_state: dict | None = None,
) -> dict:
    """Daten-Reife-Gate (S13) + Konsistenz-Wächter (Projekt C). Rein lesend.

    Zählt die Stichproben-Reife in ``backtest_history.json`` (3 Zeilen) UND
    gleicht deklarierte SOLL-config-Zustände gegen den IST ab (4. Zeile +
    Drift-Warns). Ändert NICHTS am Score / an Filtern / an der Auswertung.

    Reife-Definition (kritisch — exakt wie die geplante Auswertung):
      - V2-only = ``backtest_schema_version == 4`` (S10-Loader-Filter,
        Single-Source ``_s10_load_v4_entries``).
      - Setup-Edge-Bucket = ``score >= 70``.
      - „reif" = Forward-Label ``return_5d`` / ``return_10d`` nicht None.
      Da die 30.06.-Auswertungslogik noch NICHT als Code existiert, werden
      return_5d UND return_10d getrennt gemeldet (keine Vorwegnahme).

    Konsistenz-Wächter: ``expected_state`` (Default
    ``CONSISTENCY_EXPECTED_STATE``) — Soll vs. Ist (live via getattr) je
    config-Konstante; ein warn-Fail pro Drift. ``actual_state`` nur für
    Tests (Drift-Injektion ohne config-Monkeypatch).

    Returnt ``{"status_lines": [str, str, str, str], "fails": [<warn>...]}``:
      - ``status_lines`` = 4 immer-vorhandene Report-Zeilen (3 Reife + 1
        Konsistenz), die der Aufrufer „laufend" loggt — auch ohne Warnung.
      - ``fails`` = Standard-Fail-Dicts (id ``S13``), nur bei Soll-Ist-Drift.
    """
    if expected_state is None:
        expected_state = CONSISTENCY_EXPECTED_STATE
    v4 = _s10_load_v4_entries(bh_path)

    # 1) SETUP-EDGE (≥70-Bucket, schema_v==4) — reine Counts (RVOL-Soll-Check
    #    ist in den Konsistenz-Wächter überführt, nicht doppeln).
    ge70 = [e for e in v4 if (e.get("score") or 0) >= 70]
    s_r5, s_r10 = _drg_count_mature(ge70)
    setup_line = (
        f"Setup-Edge (≥70, schema_v4): vorhanden={len(ge70)} "
        f"reif_5d={s_r5} reif_10d={s_r10}"
    )

    # 2) ENTRY-AUC (entry_score, schema_v==4) — Modul-Start 10.06.
    entry = [e for e in v4 if e.get("entry_score") is not None]
    if entry:
        e_r5, e_r10 = _drg_count_mature(entry)
        entry_line = (
            f"Entry-AUC (entry_score): vorhanden={len(entry)} "
            f"reif_5d={e_r5} reif_10d={e_r10}"
        )
    else:
        entry_line = "Entry-AUC (entry_score): Modul ungebaut, n=0"

    # 3) CTB-EDGE (cost_to_borrow, schema_v==4) — Persistenz-PR offen.
    ctb = [e for e in v4 if e.get("cost_to_borrow") is not None]
    if ctb:
        c_r5, c_r10 = _drg_count_mature(ctb)
        ctb_line = (
            f"CTB-Edge (cost_to_borrow): mit_CTB={len(ctb)} "
            f"reif_5d={c_r5} reif_10d={c_r10}"
        )
    else:
        ctb_line = "CTB-Edge (cost_to_borrow): Persistenz ungebaut, n=0"

    # 4) KONSISTENZ-WÄCHTER (Projekt C) — Soll vs. Ist je config-Konstante.
    cons_parts, fails = _consistency_checks(expected_state, actual_state)
    consistency_line = "Konsistenz-Wächter: " + " · ".join(cons_parts)

    return {
        "status_lines": [setup_line, entry_line, ctb_line, consistency_line],
        "fails": fails,
    }


# ── State-Invariants ────────────────────────────────────────────────────────


def evaluate_state_invariants(
    *,
    top10_tickers: list[str] | None = None,
    setup_scores: dict | None = None,
    monster_scores: dict | None = None,
    positions: dict | None = None,
    score_history: dict | None = None,
    today_iso: str | None = None,
    run_phase: str = "premarket",
    n_inflation_lines: int | None = None,
    n_backtest_appended: int | None = None,
    backtest_has_today: bool | None = None,
    agent_signal_keys: set[str] | list[str] | None = None,
    agent_signals_updated: str | None = None,
    prev_daily_run_ts: str | None = None,
    ki_agent_only: bool = False,
    now_utc: datetime | None = None,
    html_path: str | None = None,
    backtest_path: str | None = None,
    truth_check_log_path: str | None = None,
    matured_export_path: str | None = None,
    outcome_path_path: str | None = None,
    vintage_guard_log_path: str | None = None,
) -> list[dict]:
    """Bewertet die State-Invariants S1–S17. Returnt Liste von Fail-Dicts.

    Jeder Fail-Eintrag: ``{"id": "S<n>", "severity": "crit"|"warn",
    "detail": "<string>"}``.

    ``ki_agent_only=True``: nur S2/S3/S6/S8/S14 werden bewertet (S1/S4/S5/S7
    sind ki_agent-Tick irrelevant — agent_signals.json wird vom Tick
    selbst geschrieben, also wäre S7 ein Tautologie-Pass; S1/S4/S5
    sind Daily-Run-Outputs). S8 und S14 laufen in beiden Pfaden, weil die
    Digest-Stale- bzw. Gist-Pull-Liveness-Diagnose nicht von der Phase
    abhängt (S14 sogar mit ~1 h Detektionslatenz im stündlichen Tick).

    Spec: ``docs/health_check_spec.md`` Sektion „State-Invariants".
    """
    fails: list[dict] = []
    tickers = list(top10_tickers or [])

    # === S1 (crit) — score_history hat heutige Einträge für Top-10 =========
    if not ki_agent_only:
        if not tickers:
            fails.append({
                "id": "S1", "severity": "crit",
                "detail": "Top-10-Liste leer — score_history-Check übersprungen",
            })
        elif today_iso:
            missing = [t for t in tickers
                       if not _score_history_has_today(score_history, t, today_iso)]
            if missing:
                fails.append({
                    "id": "S1", "severity": "crit",
                    "detail": (f"score_history ohne heutigen Eintrag für "
                               f"{len(missing)}/{len(tickers)} Top-10-Ticker: "
                               f"{', '.join(missing[:5])}"),
                })

    # === S2 (crit) — setup_scores ≥ HEALTH_CHECK_S2_MIN_TICKERS ============
    sc = setup_scores or {}
    if len(sc) < HEALTH_CHECK_S2_MIN_TICKERS:
        fails.append({
            "id": "S2", "severity": "crit",
            "detail": (f"setup_scores enthält {len(sc)} Tickers, "
                       f"Schwelle ≥ {HEALTH_CHECK_S2_MIN_TICKERS}"),
        })

    # === S3 (crit) — Positionen haben current_price ========================
    pos = positions or {}
    if pos:
        missing_price = []
        for ticker, payload in pos.items():
            if not isinstance(payload, dict):
                continue
            cp = payload.get("current_price")
            if cp is None:
                missing_price.append(ticker)
        if missing_price:
            _shown = ", ".join(missing_price[:5])
            _extra = len(missing_price) - 5
            if _extra > 0:
                _shown += f" +{_extra} weitere"
            fails.append({
                "id": "S3", "severity": "crit",
                "detail": (f"current_price fehlt bei {len(missing_price)} "
                           f"Position(en): {_shown}"),
            })

    # === S4 (warn) — backtest_history-Disziplin (Tages-Invariante) =========
    # premarket: WARN wenn dieser Run fälschlich appended hat (Run-Basis).
    # postclose: WARN nur wenn der HEUTIGE Trading-Tag insgesamt KEINEN
    # Eintrag in backtest_history hat (Tages-Basis). Re-Trigger am selben
    # Tag (n_backtest_appended=0, weil _append_backtest_entries idempotent
    # dedupliziert) sind dann kein False-Positive mehr.
    if not ki_agent_only:
        if (run_phase == "premarket"
                and n_backtest_appended is not None
                and n_backtest_appended > 0):
            fails.append({
                "id": "S4", "severity": "warn",
                "detail": (f"backtest_history wuchs in premarket-Run um "
                           f"{n_backtest_appended} Eintrag/Einträge"),
            })
        elif (run_phase == "postclose"
                and backtest_has_today is False):
            # Wochenend-Gate (30.05.2026): postclose-Cron läuft Mo-Fr
            # (``37 21 * * 1-5``, bis 04.11.2026 ``17 21``). An Sa/So
            # existiert per Design KEIN
            # postclose-Append → S4 würde sonst strukturell für jeden
            # Wochenend-postclose-Run feuern (manueller dispatch, late-
            # cron-Drift mit Berlin-Mitternacht-Übertritt etc.). Gate
            # prüft das DATUM, für das der Eintrag fehlt (today_iso,
            # bewusst NICHT ``datetime.now()`` — sonst greift es bei
            # Fr-22:24Z-Runs mit today_iso=Sa am falschen Tag).
            # Catch-Wert Mo-Fr unverändert.
            # US-Feiertags-Gate (Fix B, 21.06.2026): an US-Börsenfeiertagen
            # existiert per Design KEIN postclose-Append (Vintage-Guard skippt
            # mit ``holiday_or_prior_bar``) → S4 würde sonst an jedem Feiertag
            # fälschlich feuern (z.B. Juneteenth 19.06.2026). Quelle ist die
            # gemeinsame ``config.US_MARKET_HOLIDAYS`` (zweiter Konsument neben
            # ``ki_agent.process_exit_signals``; die frühere „bewusst keine
            # Liste"-Entscheidung von #378 ist mit dem zweiten Konsumenten
            # gekippt). DRIFT-RISIKO: ein falsch gelisteter Tag schaltet S4 an
            # einem echten Handelstag stumm — beim Pflegen der Liste prüfen.
            _skip_weekend = False
            _skip_holiday = today_iso in config.US_MARKET_HOLIDAYS if today_iso else False
            # Zeit-Gate (#346-Symmetrie): vor report_date@16:20 ET ist ein
            # fehlender postclose-Eintrag NORMAL — der Vintage-Guard appended
            # erst ab 16:20 ET (backtest_history.py:_VINTAGE_MKT_CLOSE =
            # trading_date.US_CLOSE_FINAL_ET). Ohne
            # dieses Gate feuerte S4 für jeden Vormittags-postclose-Run (z. B.
            # off-schedule Pre-Open-Run 04:09 UTC = 00:09 ET) fälschlich warn.
            # WICHTIG — NUR ZEIT, NICHT Bar: nach 16:20 ET mit fehlendem
            # Eintrag MUSS S4 weiter feuern, egal ob der Append crashte ODER
            # der Guard wegen Bar-Lag skippte (letzteres GEWOLLT sichtbar,
            # §3-Vintage-Verify). S4 bleibt bewusst guard-UNKENNTNIS (liest
            # NICHT vintage_guard_log) — sonst würde der Bar-Lag-Zahn gemutet.
            _before_close = False
            if today_iso:
                try:
                    _wd = datetime.strptime(today_iso, "%Y-%m-%d").weekday()
                    _skip_weekend = _wd >= 5  # 5=Sa, 6=So
                except (ValueError, TypeError):
                    # Parse-Fehler → defensive: altes Verhalten beibehalten
                    # (lieber Wochenend-Lärm in Edge-Case als stilles Skip
                    # des ganzen Mo-Fr-Catch-Werts).
                    _skip_weekend = False
                try:
                    # today_iso ist US-Eastern (report_date, #304). 16:20 ET
                    # via .replace(tzinfo=...) → zoneinfo löst den Offset
                    # DST-korrekt aus dem Datum (EDT 20:20Z / EST 21:20Z).
                    _now_eval = now_utc or datetime.now(timezone.utc)
                    _rd_close = datetime.strptime(today_iso, "%Y-%m-%d").replace(
                        hour=_S4_MKT_CLOSE.hour, minute=_S4_MKT_CLOSE.minute, second=0,
                        microsecond=0, tzinfo=_S4_EASTERN)
                    _before_close = _now_eval.astimezone(_S4_EASTERN) < _rd_close
                except (ValueError, TypeError):
                    # Unparsebar → defensive: NICHT suppress (Zahn erhalten).
                    _before_close = False
            if not (_skip_weekend or _before_close or _skip_holiday):
                fails.append({
                    "id": "S4", "severity": "warn",
                    "detail": (f"backtest_history ohne Eintrag für "
                               f"{today_iso or 'heute'} (postclose)"),
                })

    # === S5 (warn) — score_inflation_log ≥ N Zeilen pro Run ===============
    if not ki_agent_only and n_inflation_lines is not None:
        if n_inflation_lines < HEALTH_CHECK_S5_MIN_INFLATION_LINES:
            fails.append({
                "id": "S5", "severity": "warn",
                "detail": (f"score_inflation_log: {n_inflation_lines} neue "
                           f"Zeile(n), Schwelle ≥ "
                           f"{HEALTH_CHECK_S5_MIN_INFLATION_LINES}"),
            })

    # === S6 (warn) — monster_scores: ≥ N Tickers > 0 =======================
    ms = monster_scores or {}
    n_nonzero = sum(1 for v in ms.values()
                    if isinstance(v, (int, float)) and v > 0)
    if n_nonzero < HEALTH_CHECK_S6_MIN_MONSTER_NONZERO:
        fails.append({
            "id": "S6", "severity": "warn",
            "detail": (f"monster_scores: {n_nonzero} Tickers > 0, "
                       f"Schwelle ≥ {HEALTH_CHECK_S6_MIN_MONSTER_NONZERO}"),
        })

    # === S7 (warn) — agent_signals ∩ top10 ≥ N =============================
    if not ki_agent_only and tickers:
        ag_keys = set(agent_signal_keys or [])
        overlap = ag_keys & set(tickers)
        if len(overlap) < HEALTH_CHECK_S7_MIN_AGENT_OVERLAP:
            # Race-Gate (23.06.2026): Der Daily-Run wertet S7 aus, BEVOR sein
            # eigener (async, non-blocking) Auto-Trigger-ki_agent-Tick die
            # frische Top-10 abdeckt. Niedrige Überlappung ist daher fast immer
            # die erwartete Top-10-Rotation, kein echter Drift (Diagnose
            # 23.06.: 22/30d Fälle, ALLE selbstgeheilt, 0 echte Treffer).
            # SUPPRESS nur bei POSITIVER Bestätigung, dass seit dem vorigen
            # Daily-Run bereits ein ki_agent-Tick lief (Auto-Trigger-Kette
            # intakt). Fehlt/unparsebar einer der beiden Timestamps →
            # KONSERVATIV feuern (14.05.-Bug-Schutz NIE aushebeln). Echter
            # Drift = Kette gebrochen = kein Tick seit vorigem Run
            # (agent_signals.updated <= prev_daily_run_ts) → feuern.
            # Mehrtages-Ausfall zusätzlich von S8 (26h-Backstop) gefangen.
            _tick_since_prev_run = False
            if agent_signals_updated and prev_daily_run_ts:
                try:
                    _au = datetime.fromisoformat(
                        agent_signals_updated.replace("Z", "+00:00"))
                    _pr = datetime.fromisoformat(
                        prev_daily_run_ts.replace("Z", "+00:00"))
                    _tick_since_prev_run = _au > _pr
                except (ValueError, TypeError, AttributeError):
                    _tick_since_prev_run = False  # unparsebar → konservativ feuern
            if _tick_since_prev_run:
                log.info(
                    "health_check S7 suppress (Rotation-Race): Überlappung "
                    "%d/%d < %d, aber ki_agent-Tick (%s) lief seit vorigem "
                    "Daily-Run (%s) → Auto-Trigger-Kette intakt, kein Drift",
                    len(overlap), len(tickers),
                    HEALTH_CHECK_S7_MIN_AGENT_OVERLAP,
                    agent_signals_updated, prev_daily_run_ts)
            else:
                fails.append({
                    "id": "S7", "severity": "warn",
                    "detail": (f"agent_signals ∩ top10: {len(overlap)} von "
                               f"{len(tickers)} Top-10-Ticker, Schwelle ≥ "
                               f"{HEALTH_CHECK_S7_MIN_AGENT_OVERLAP}. Kein "
                               f"ki_agent-Tick seit vorigem Daily-Run — "
                               f"Auto-Trigger-Kette prüfen (14.05.-Bug-Klasse)"),
                })

    # === S9 (crit/warn) — HTML-Sanity-Check (Frontend-Awareness Phase 1a) ==
    # Liest den gerenderten Content über ``html_path`` (Bootstrap-Shell-Vorbau
    # Phase 0: ``app.html``, byte-identisch zu index.html) und prüft 4 determ.
    # Klassen-Counts (article, card-cockpit, cockpit-price, cockpit-pillar).
    # Fängt stille DOM-Degradation durch Selektor-Mismatch (PR #199/226/235-
    # Bugklasse). Phase 1a: nur Top-Counts; Pro-Card-Assertions kommen in
    # Phase 1b.
    #
    # Fail-soft: jede Exception im Check selbst (Import, File-Read, Parse)
    # wird zu WARN — ein Bug im S9-Check darf NIE den Daily-Run blockieren.
    # Im ki_agent-Tick wird S9 NICHT ausgeführt (KI-Tick rendert kein HTML).
    if not ki_agent_only and html_path:
        try:
            from scripts.check_html_assertions import evaluate_html_assertions
            with open(html_path, "r", encoding="utf-8") as _fh:
                _html = _fh.read()
            _html_fails = evaluate_html_assertions(_html)
            if _html_fails:
                _worst = "crit" if any(f.get("severity") == "crit"
                                       for f in _html_fails) else "warn"
                _first = _html_fails[0].get("detail", "?")
                fails.append({
                    "id":       "S9",
                    "severity": _worst,
                    "detail":   (f"HTML-Sanity: {len(_html_fails)} Fail(s). "
                                 f"Erster: {_first}"),
                })
        except Exception as _s9_exc:
            fails.append({
                "id":       "S9",
                "severity": "warn",
                "detail":   (f"S9-Check selbst fehlgeschlagen: "
                             f"{_s9_exc!r}"),
            })

    # === S10 (warn/crit) — Daten-Integritäts-Check (Phase 1, additiv) ======
    # Erkennt MUSS-Felder die dauerhaft null bleiben (hist_5d-Bug-Klasse —
    # 3 Trend-Felder zu 100 % null seit PR #142, eine Woche unbemerkt) und
    # LAG-Felder die nach ihrem Trading-Tag-Lag immer noch kein Outcome
    # haben (rolling-Update-Bug-Klasse).
    #
    # WARN-Tier, KEIN Push-Block (anders als S9). Daily-Digest aggregiert
    # 3-in-Folge wie bei S1-S7. Fail-soft via try/except — ein Bug im
    # S10-Check selbst darf den Daily-Run NIE blockieren. Im ki_agent-Tick
    # wird S10 NICHT ausgeführt (rendert keine Backtest-Daten neu).
    if not ki_agent_only:
        try:
            _s10_fails = evaluate_s10_data_integrity()
            fails.extend(_s10_fails)
        except Exception as _s10_exc:
            fails.append({
                "id":       "S10",
                "severity": "warn",
                "detail":   (f"S10-Check selbst fehlgeschlagen: "
                             f"{_s10_exc!r}"),
            })

    # === S13 (warn, Status-Reporter) — Daten-Reife-Gate 30.06. =============
    # Meldet „laufend" (log.info) die Reife der drei 30.06.-Stichproben
    # (Setup-Edge ≥70/schema_v4, Entry-AUC, CTB-Edge) PLUS den Konsistenz-
    # Wächter (Projekt C): Soll vs. Ist je config-Konstante aus
    # CONSISTENCY_EXPECTED_STATE. Warnt NUR bei Soll-Ist-Drift (ein warn pro
    # driftendem Wert). Rein lesend, kein Score-/Filter-Touch. Status-Zeilen
    # sind IMMER da (auch ohne Fail). Fail-soft + nur Daily-Run (analog S10).
    if not ki_agent_only:
        try:
            _drg = evaluate_data_maturity_gate()
            for _line in _drg["status_lines"]:
                log.info("[Daten-Reife 30.06.] %s", _line)
            fails.extend(_drg["fails"])
        except Exception as _s13_exc:
            fails.append({
                "id":       "S13",
                "severity": "warn",
                "detail":   (f"S13-Gate selbst fehlgeschlagen: "
                             f"{_s13_exc!r}"),
            })

    # === S8 (warn) — Digest-Push-Pipeline frisch ===========================
    # Erkennt silent Digest-Fails (15.05.2026: ntfy-Send fehlgeschlagen,
    # Workflow lief grün durch, kein Push). Wenn last_digest_sent älter
    # als HEALTH_CHECK_S8_MAX_AGE_HOURS (26 h) ist, wurde mindestens ein
    # geplanter Slot verpasst. None = noch nie erfolgreich → übersprungen
    # (keine false positives beim Erstaufsetzen).
    now_for_s8 = now_utc or datetime.now(timezone.utc)
    age_h = _digest_age_hours(now_for_s8)
    if age_h is not None and age_h > HEALTH_CHECK_S8_MAX_AGE_HOURS:
        fails.append({
            "id": "S8", "severity": "warn",
            "detail": (f"kein erfolgreicher Digest-Push seit "
                       f"{age_h:.1f} h (Schwelle "
                       f"{HEALTH_CHECK_S8_MAX_AGE_HOURS} h) — "
                       f"silent ntfy-Fail oder Cron-Drop"),
        })

    # === S14 (warn) — Gist-Pull-Liveness (Composite) =======================
    # Fängt die Stille-Tod-Klasse vom 02.06.2026: ein toter GIST_TOKEN ließ
    # den Gist-Read über Tage scheitern, der Recovery-Fallback überbrückte
    # still (Geister-Positionen → Geister-Exit-Pushes). Der Marker
    # last_successful_gist_pull (gist_pull_state.json) wird NUR im HTTP-Gist-
    # Erfolgszweig geschrieben (#310) → er altert genau bei anhaltendem
    # Gist-Read-Fehler. COMPOSITE-LIVENESS: S14 altert auch bei mehrtägigem
    # ki_agent-/daily-Cron-Drop (andere Fehlerklasse) — der Detail-Text sagt
    # daher „Gist-Pull seit N h nicht erfolgreich", NICHT „Token tot".
    # None = Datei fehlt (vor erstem Pull) / Feld null/unparsebar → SKIP
    # (kein false-positive beim Erstaufsetzen, exakt analog S8). Läuft in
    # BEIDEN Pfaden (ungated wie S8): im ki_agent-Tick liest der Hook den
    # nicht-aktualisierten alten Working-Tree-Marker → ~1 h Detektionslatenz
    # statt ~1 Tag (daily-only). Body-Korruption (HTTP-200 + kaputtes/leeres/
    # truncated squeeze_data.json) ist seit dem Body-Sanity-Gating in
    # pull_gist_data._extract_data MIT abgedeckt: body_ok=False (positions-
    # Key-Präsenz-Diskriminator) → Marker NICHT gesetzt → S14 altert → fängt
    # es ~1 Tag später. (Recovery-Umleitung bei Korruption = Schadens-
    # Vermeidung statt nur Detektion bleibt eigener Folge-PR.)
    gist_age_h = _gist_pull_age_hours(now_for_s8)
    if gist_age_h is not None and gist_age_h > HEALTH_CHECK_S14_MAX_AGE_HOURS:
        fails.append({
            "id": "S14", "severity": "warn",
            "detail": (f"kein erfolgreicher Gist-Pull seit "
                       f"{gist_age_h:.1f} h (Schwelle "
                       f"{HEALTH_CHECK_S14_MAX_AGE_HOURS} h) — "
                       f"Token-Tod oder mehrtägiger Workflow-Ausfall "
                       f"(Composite-Liveness)"),
        })

    # === S11 (warn) — premarket-Sammel-Frequenz ============================
    # Erkennt stillen Tod der premarket-Sammlung: wenn mehrere Werktage
    # ohne echten premarket-Run vergangen sind. „Echter premarket-Run" =
    # ``run_phase == 'premarket' AND trading_session_phase == 'premarket'``
    # (gedriftete Crons mit tsp=open/midday zählen nicht als premarket).
    # Quelle: score_inflation_log.jsonl. ``date`` in backtest_history ist
    # KEIN Beweis (s. Diagnose 28.05.2026 — Manual-Frühdispatch um 02:53Z).
    # None = Datei/Match fehlt → SKIP (kein false-positive beim Erstaufsetzen,
    # analog S8). Nur im Daily-Run-Pfad sinnvoll (analog S5).
    if not ki_agent_only:
        s11_age_wd = _last_phase_run_age_workdays(
            "premarket", "premarket", now_for_s8)
        if (s11_age_wd is not None
                and s11_age_wd > HEALTH_CHECK_S11_MAX_WORKDAYS_NO_PREMARKET):
            fails.append({
                "id": "S11", "severity": "warn",
                "detail": (f"kein echter premarket-Run "
                           f"(run_phase==tsp=='premarket') seit "
                           f"{s11_age_wd} Werktagen (Schwelle "
                           f"{HEALTH_CHECK_S11_MAX_WORKDAYS_NO_PREMARKET}) — "
                           f"Cron-Drift/-Drop oder Sammlung gestorben"),
            })

    # === S12 (crit, NUR-REPORTING) — postclose-Sammel-Frequenz =============
    # Analog S11 für postclose. ``severity='crit'`` wegen Datenverlust-
    # Risiko: jeder gedroppte postclose = permanent verlorener Backtest-
    # EOD-Snapshot (s. Diagnose 28.05.2026: 27.05.-21:17-Cron-Drop hat
    # einen 27.05.-EOD-Append irreversibel zerstört, kein Backfill-Pfad).
    #
    # EXIT-SCHUTZ — KRITISCH: der einzige blockierende ``sys.exit``-Pfad
    # in ``generate_report.py:16128–16131`` filtert EXPLIZIT auf
    # ``id == "S9"``:
    #   ``any(f.get("id") == "S9" and f.get("severity") == "crit" ...)``
    # S12 mit ``id='S12'`` wird strukturell NICHT in den Block-Pfad
    # aufgenommen — egal mit welcher severity. Diese Architektur ist die
    # kanonische Trennung; S1/S2/S3 (ebenfalls crit) blockieren aus dem
    # gleichen Grund nicht. Beim Refactor des Exit-Pfads das
    # ``id == "S9"``-Filter UNBEDINGT beibehalten oder explizit eine
    # id-Whitelist einführen (z. B. ``id in {"S9"}``) — niemals auf
    # ``severity == "crit"`` allein umstellen, sonst würde S12 plötzlich
    # blockieren und ein fehlender postclose würde künftige Runs anhalten.
    if not ki_agent_only:
        s12_age_wd = _last_phase_run_age_workdays(
            "postclose", _S12_POSTCLOSE_TSP, now_for_s8)
        if (s12_age_wd is not None
                and s12_age_wd > HEALTH_CHECK_S12_MAX_WORKDAYS_NO_POSTCLOSE):
            fails.append({
                "id": "S12", "severity": "crit",
                "detail": (f"kein echter postclose-Run "
                           f"(abends oder Nachtlauf vor 09:30 ET) seit "
                           f"{s12_age_wd} Werktagen (Schwelle "
                           f"{HEALTH_CHECK_S12_MAX_WORKDAYS_NO_POSTCLOSE}) — "
                           f"Backtest-EOD-Append fehlt; jeder gedroppte "
                           f"postclose ist permanenter Datenverlust"),
            })

    # === S15 (warn) — Postclose des letzten Handelstags fehlt ==============
    # Nur Daily-Run-Pfad und nur, wenn der Aufrufer ``backtest_path`` übergibt
    # (Hook in generate_report.py) — ohne Pfad SKIP, damit bestehende Aufrufer/
    # Tests unverändert bleiben. Bewusst warn, nicht crit: der Tag ist zum
    # Zeitpunkt der Meldung nicht mehr sauber nachholbar (S12 bleibt der
    # crit-Alarm für mehrtägige Ausfälle). Detail ohne Werte, nur Datum.
    if not ki_agent_only and backtest_path:
        s15_day = _postclose_missing_last_trading_day(now_for_s8, backtest_path)
        if s15_day:
            fails.append({
                "id": "S15", "severity": "warn",
                "detail": (f"Postclose für {s15_day} fehlt (keine Backtest-"
                           f"Einträge mit diesem Datum) — Datenlücke, "
                           f"Nachholen nicht mehr möglich"),
            })
    if not ki_agent_only and vintage_guard_log_path:
        _vg = _postclose_vintage_time_skips(vintage_guard_log_path, now_for_s8)
        if _vg:
            _last = _vg[-1]
            _et = str(_last.get("now_et") or "")[11:16]
            fails.append({
                "id": "S15", "severity": "warn",
                "detail": (f"Postclose-Append vom Vintage-Guard verworfen "
                           f"({len(_vg)}× in {_S15_VINTAGE_LOOKBACK_H} h, zuletzt "
                           f"{_last.get('reason')}, Berichtsdatum "
                           f"{_last.get('report_date')}, Lauf {_et} ET) — "
                           f"Berichtsdatum-Rückfall prüfen"),
            })
        # Fix B (14.11.2026, Easy-Entscheid 1A): Einträge entfallen, weil die
        # letzte Tageszeile weder vollständig noch aus .info füllbar war.
        _uf = _postclose_vintage_time_skips(vintage_guard_log_path, now_for_s8,
                                            reasons=(_S15_UNFILLABLE_REASON,))
        if _uf:
            _n = sum(int(r.get("ticker_count") or 0) for r in _uf)
            fails.append({
                "id": "S15", "severity": "warn",
                "detail": (f"{_n} Backtest-Einträge entfallen: letzte Tageszeile "
                           f"nicht füllbar (Berichtsdatum "
                           f"{_uf[-1].get('report_date')}) — Kurse vom Vortag, "
                           f"kein Eintrag geschrieben"),
            })

    # === S16 (warn/crit) — Wahrheits-Abgleich (08.11.2026) =================
    # Nur Daily-Run-Pfad und nur mit übergebenem ``truth_check_log_path``
    # (Hook in generate_report.py) — ohne Pfad SKIP, bestehende Aufrufer/Tests
    # unverändert. Liest nur das Log, kein Netz.
    if not ki_agent_only and truth_check_log_path:
        fails.extend(evaluate_s16_truth_check(truth_check_log_path, now_utc=now_for_s8))

    # === S17 (warn) — Rolling-Fenster abgeschnitten (13.11.2026) ============
    # Nur Daily-Run-Pfad und nur mit beiden Pfaden (Hook in generate_report.py);
    # ohne Pfade SKIP. Liest nur Dateien, kein Netz, Ausgabe nur Zählungen.
    if not ki_agent_only and matured_export_path and outcome_path_path:
        fails.extend(evaluate_s17_rolling_window(matured_export_path, outcome_path_path))

    return fails


# ── Persistenz ─────────────────────────────────────────────────────────────


def record_run(state_fails: list[dict],
               run_phase: str,
               run_ts: datetime | None = None,
               path: str = LOG_FILE) -> bool:
    """Append-only-Eintrag in ``health_check_log.jsonl``.

    Schema: ``{run_ts, run_phase, schema_v, state_fails, provider_fails}``.
    ``provider_fails`` ist in Phase 1 immer ``[]`` (Phase 2 füllt das).

    Fail-soft: Schreibfehler werden geloggt, nicht re-raised — der
    Daily-Run darf nie wegen Health-Check-Logging crashen.

    Returnt ``True`` bei erfolgreichem Write, ``False`` bei Fehler.
    """
    if run_ts is None:
        run_ts = datetime.now(timezone.utc)
    entry = {
        "run_ts":         run_ts.astimezone(timezone.utc)
                                .strftime("%Y-%m-%dT%H:%M:%SZ"),
        "run_phase":      run_phase,
        "schema_v":       SCHEMA_V,
        "state_fails":    list(state_fails or []),
        "provider_fails": [],
    }
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        log.info("health_check: %d state-fail(s) für run_phase=%s persistiert",
                 len(entry["state_fails"]), run_phase)
        return True
    except OSError as exc:
        log.warning("health_check: Schreibfehler an %s — übersprungen: %s",
                    path, exc)
        return False


def prune_log(max_days: int = HEALTH_CHECK_CUTOFF_DAYS,
              path: str = LOG_FILE) -> int:
    """Entfernt Einträge älter als ``max_days`` Tage.

    Atomic ``tmp + os.replace``. Kaputte JSONL-Zeilen bleiben erhalten
    (analog ``score_inflation_log.prune_log``) — keine stillen Daten-
    verluste durch Parse-Bugs.

    Returnt Anzahl entfernter Zeilen (0 bei Fehler oder leerer Diff).
    """
    if not os.path.exists(path):
        return 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_days)
    kept: list[str] = []
    n_seen = 0
    n_bad = 0
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.rstrip("\n")
                if not line.strip():
                    continue
                n_seen += 1
                try:
                    obj = json.loads(line)
                    ts_str = obj.get("run_ts", "")
                    if ts_str.endswith("Z"):
                        ts_str = ts_str[:-1] + "+00:00"
                    ts = datetime.fromisoformat(ts_str)
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=timezone.utc)
                except (ValueError, TypeError, json.JSONDecodeError) as exc:
                    n_bad += 1
                    log.warning("health_check: kaputte Zeile übersprungen "
                                "(behält sie bis Manual-Cleanup): %s", exc)
                    kept.append(line)
                    continue
                if ts >= cutoff:
                    kept.append(line)
    except OSError as exc:
        log.warning("health_check: Prune-Read-Fehler — übersprungen: %s", exc)
        return 0

    n_removed = n_seen - (len(kept) - n_bad)
    if n_removed <= 0:
        return 0
    tmp_path = f"{path}.tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as fh:
            for line in kept:
                fh.write(line + "\n")
        os.replace(tmp_path, path)
    except OSError as exc:
        log.warning("health_check: Prune-Write-Fehler — Datei unverändert: %s", exc)
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        return 0
    log.info("health_check: %d Einträge (älter als %d Tage) geprunt",
             n_removed, max_days)
    return n_removed


def read_all(path: str = LOG_FILE) -> list[dict]:
    """Diagnose-Helper: alle Einträge als Liste. Kaputte Zeilen geskippt."""
    if not os.path.exists(path):
        return []
    entries: list[dict] = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return entries


# ── High-Level-Aufrufer (für Hook-Points) ──────────────────────────────────


def run_and_record(*,
                   run_phase: str,
                   ki_agent_only: bool = False,
                   run_ts: datetime | None = None,
                   path: str = LOG_FILE,
                   **invariant_kwargs: Any) -> list[dict]:
    """Convenience-Wrapper für Hook-Points.

    Ruft ``evaluate_state_invariants`` und ``record_run`` in einem
    fail-soft-Block. Try/except umschließt beide Aufrufe — kein
    Daily-Run darf wegen Health-Check crashen. Returnt die Liste der
    state_fails (leer bei Exception).
    """
    try:
        fails = evaluate_state_invariants(
            run_phase=run_phase,
            ki_agent_only=ki_agent_only,
            **invariant_kwargs,
        )
    except Exception as exc:
        log.warning("health_check: evaluate_state_invariants crashte — "
                    "Daily-Run läuft weiter: %s", exc)
        return []
    try:
        prune_log(path=path)
    except Exception as exc:
        log.debug("health_check: prune_log fehlgeschlagen: %s", exc)
    record_run(fails, run_phase=run_phase, run_ts=run_ts, path=path)
    return fails


# ── Provider-Health (Phase 2) ──────────────────────────────────────────────


def record_provider_call(provider: str,
                         tier: int,
                         latency_ms: int,
                         http_status: int | None,
                         item_count: int,
                         error: str | None = None,
                         coverage_pct: float | None = None,
                         nan_pct: float | None = None,
                         run_phase: str = "premarket",
                         run_ts: datetime | None = None,
                         path: str = LOG_FILE_PROVIDER) -> bool:
    """Append-only-Eintrag pro Provider-Call in ``provider_health.jsonl``.

    Schema gemäß Spec ``docs/health_check_spec.md`` Z. 86–101:
    ``{run_ts, run_phase, provider, tier, http_status, latency_ms,
       item_count, coverage_pct, nan_pct, error, schema_v}``.

    Fail-soft: Schreibfehler werden geloggt, nicht re-raised — kein
    Daily-Run/KI-Agent-Crash wegen Health-Check-Logging.

    Returnt ``True`` bei erfolgreichem Write, ``False`` bei Fehler.
    """
    if run_ts is None:
        run_ts = datetime.now(timezone.utc)
    entry = {
        "run_ts":       run_ts.astimezone(timezone.utc)
                              .strftime("%Y-%m-%dT%H:%M:%SZ"),
        "run_phase":    run_phase,
        "provider":     provider,
        "tier":         int(tier),
        "http_status":  http_status,
        "latency_ms":   int(latency_ms) if latency_ms is not None else None,
        "item_count":   int(item_count) if item_count is not None else 0,
        "coverage_pct": coverage_pct,
        "nan_pct":      nan_pct,
        "error":        error,
        "schema_v":     SCHEMA_V_PROVIDER,
    }
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        log.debug("provider_health: %s tier=%d items=%d latency=%dms",
                  provider, tier, entry["item_count"], entry["latency_ms"] or 0)
        return True
    except OSError as exc:
        log.warning("provider_health: Schreibfehler an %s — übersprungen: %s",
                    path, exc)
        return False


def prune_provider_log(max_days: int = HEALTH_CHECK_CUTOFF_DAYS,
                       path: str = LOG_FILE_PROVIDER) -> int:
    """Entfernt Einträge älter als ``max_days`` Tage. Analog ``prune_log``:
    atomic ``tmp + os.replace``, kaputte Zeilen bleiben erhalten.

    Returnt Anzahl entfernter Zeilen (0 bei Fehler oder leerer Diff).
    """
    if not os.path.exists(path):
        return 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_days)
    kept: list[str] = []
    n_seen = 0
    n_bad = 0
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.rstrip("\n")
                if not line.strip():
                    continue
                n_seen += 1
                try:
                    obj = json.loads(line)
                    ts_str = obj.get("run_ts", "")
                    if ts_str.endswith("Z"):
                        ts_str = ts_str[:-1] + "+00:00"
                    ts = datetime.fromisoformat(ts_str)
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=timezone.utc)
                except (ValueError, TypeError, json.JSONDecodeError) as exc:
                    n_bad += 1
                    log.warning("provider_health: kaputte Zeile übersprungen "
                                "(behält sie bis Manual-Cleanup): %s", exc)
                    kept.append(line)
                    continue
                if ts >= cutoff:
                    kept.append(line)
    except OSError as exc:
        log.warning("provider_health: Prune-Read-Fehler — übersprungen: %s", exc)
        return 0

    n_removed = n_seen - (len(kept) - n_bad)
    if n_removed <= 0:
        return 0
    tmp_path = f"{path}.tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as fh:
            for line in kept:
                fh.write(line + "\n")
        os.replace(tmp_path, path)
    except OSError as exc:
        log.warning("provider_health: Prune-Write-Fehler — Datei unverändert: %s",
                    exc)
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        return 0
    log.info("provider_health: %d Einträge (älter als %d Tage) geprunt",
             n_removed, max_days)
    return n_removed


def read_all_provider(path: str = LOG_FILE_PROVIDER) -> list[dict]:
    """Diagnose-Helper: alle Provider-Einträge als Liste. Kaputte Zeilen
    geskippt (kein Crash). Für CLI-Diagnose und Tests."""
    if not os.path.exists(path):
        return []
    entries: list[dict] = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return entries


def _ki_sentiment_counts(err) -> dict:
    """``"parse_error 12/13; rate_limit 1/13"`` → ``{"parse_error": (12, 13), …}``."""
    out: dict = {}
    for part in str(err or "").split(";"):
        m = re.match(r"\s*([a-z_]+)\s+(\d+)/(\d+)\s*$", part)
        if m:
            out[m.group(1)] = (int(m.group(2)), int(m.group(3)))
    return out


def ki_sentiment_digest_line(entries) -> str:
    """Digest-Zeile Haiku (22.11.2026, Vorschlag A, rein beobachtend):
    „🤖 Haiku: X/N Parse-Fehler (letzter Lauf HH:MM UTC) · 24 h: x/n in k
    Läufen“ aus den provider_health-Zeilen ``ki_sentiment`` des Fensters.
    Versuche N = Haiku-Abrufe des Laufs (ohne „kein Key“/„keine Schlagzeilen“).
    Raise nie."""
    try:
        rows = sorted((e for e in (entries or []) if isinstance(e, dict)
                       and e.get("provider") == "ki_sentiment"),
                      key=lambda e: str(e.get("run_ts") or ""))
        if not rows:
            return "🤖 Haiku: kein Lauf mit Zähler im Fenster"

        def _pe_aus_n(e):
            c = _ki_sentiment_counts(e.get("error"))
            n = max([v[1] for v in c.values()] or [int(e.get("item_count") or 0)])
            aus = sum(v[0] for k, v in c.items() if k != "parse_error")
            return c.get("parse_error", (0, n))[0], aus, n
        last = rows[-1]
        pe, aus, n = _pe_aus_n(last)
        ts = str(last.get("run_ts") or "")
        hhmm = ts[11:16] if len(ts) >= 16 else "?"
        tot_pe = tot_aus = tot_n = 0
        for e in rows:
            a, x, b_ = _pe_aus_n(e)
            tot_pe += a
            tot_aus += x
            tot_n += b_
        txt = f"🤖 Haiku: {pe}/{n} Parse-Fehler"
        if aus:
            txt += f", {aus}/{n} Ausfälle (HTTP/Timeout)"
        txt += f" (letzter Lauf {hhmm} UTC) · 24 h: {tot_pe}/{tot_n}"
        if tot_aus:
            txt += f", Ausfälle {tot_aus}"
        return txt + f" in {len(rows)} Läufen"
    except Exception:  # noqa: BLE001
        return "🤖 Haiku: Status nicht ermittelbar"


# ── Per-Call-Akkumulator-Pattern (extrahiert aus PR 2, generalisiert PR 3) ─
#
# Wird von Tier-2/3-Providern genutzt, die N-mal pro Run aufgerufen werden
# (Stockanalysis, StockTwits, UOA, News-RSS, EDGAR-pro-Ticker).
# main() emittiert am Ende eine konsolidierte Zeile pro Provider, sofern
# der Akkumulator ``calls > 0`` zeigt (call_attempted-Gating).


def provider_acct_reset(acct: dict) -> None:
    """Setzt Akkumulator-Felder zurück. Aufruf in main()-Start für
    saubere Test-Wiederholbarkeit."""
    for k in ("latency_ms", "calls", "failures", "successes"):
        if k in acct:
            acct[k] = 0
    # Variante E (19.05.2026): first-fail-wins-Repr für Aggregator-
    # Emit-Sites. Beim Reset auf None setzen damit der nächste Run
    # einen frischen Fail-String sehen kann.
    acct["last_error_repr"] = None


def provider_acct_record(acct: dict, latency_ms: int, success: bool,
                          last_error_repr: str | None = None) -> None:
    """Akkumuliert per-Call-Metriken. Wird aus dem ``finally``-Block
    von ``instrument_provider_call`` aufgerufen.

    ``last_error_repr`` (Variante E, 19.05.2026): optionale Exception-
    Repräsentation des ersten Fails im Akkumulations-Fenster. Wird nur
    gesetzt wenn der bestehende Wert ``None`` ist (first-fail-wins —
    spätere Fails überschreiben nicht, sonst maskieren transient-
    Probleme den Wurzel-Fehler). Emit-Sites verwenden den String als
    informativeren Ersatz für die ``N/M calls failed``-Aggregat-Zeile.
    """
    acct["latency_ms"] += int(latency_ms)
    acct["calls"]      += 1
    if success:
        acct["successes"] += 1
    else:
        acct["failures"] += 1
    if last_error_repr and not acct.get("last_error_repr"):
        acct["last_error_repr"] = last_error_repr


def instrument_provider_call(acct: dict, fn, *args,
                              success_check=None, **kwargs):
    """Wrapper-Helper: misst Latency + Success-Bool, akkumuliert in
    ``acct`` und propagiert Exceptions. Pattern: try/except/raise/finally.

    ``success_check`` ist optional. Erwartet eine Funktion
    ``(result) -> bool``. Bei None wird die Default-Heuristik genutzt:
    Erfolg = nicht raised AND ``result is not None`` AND (für dict/list/
    tuple/set: ``len(result) > 0``; sonst: truthiness von result).

    Für Tier-3-Provider, deren fail-soft-Returns dieselbe Struktur wie
    Erfolgs-Returns haben (z. B. StockTwits-Dict mit allen Werten None,
    UOA-Tuple ``(0, [], {})``, SEC-Tuple ``(False, "", None)``),
    sollte ein expliziter ``success_check`` mitgegeben werden — sonst
    wertet der Wrapper jeden Call als erfolgreich.
    """
    t0 = time.perf_counter()
    result = None
    raised = False
    exc_obj: BaseException | None = None
    try:
        result = fn(*args, **kwargs)
        return result
    except Exception as _exc:
        raised = True
        exc_obj = _exc
        raise
    finally:
        try:
            if raised:
                ok = False
            elif success_check is not None:
                try:
                    ok = bool(success_check(result))
                except Exception:
                    ok = False
            else:
                ok = (result is not None) and (
                    result if not isinstance(result, (dict, list, tuple, set))
                    else len(result) > 0
                )
            # Variante E (19.05.2026): bei Exception einen kompakten Repr
            # für die Aggregator-Emit-Site bauen. Bei requests.HTTPError
            # zusätzlich den HTTP-Status anhängen. Greift NICHT für
            # Fetcher, die Exceptions intern catchen und None returnen —
            # dort sieht der Wrapper kein Exception-Objekt.
            _last_err = None
            if exc_obj is not None:
                _base = f"{type(exc_obj).__name__}: {str(exc_obj)[:120]}"
                _resp = getattr(exc_obj, "response", None)
                _status = (getattr(_resp, "status_code", None)
                           if _resp is not None else None)
                _last_err = (f"{_base} [HTTP {_status}]"
                             if _status is not None else _base)
            provider_acct_record(
                acct,
                int((time.perf_counter() - t0) * 1000),
                success=bool(ok),
                last_error_repr=_last_err,
            )
        except Exception:
            pass   # Accumulator-Fehler bricht Pipeline nicht


# ── Phase 3: Digest-Aggregation (Tool-Helper, kein Laufzeit-Hook) ──────────
#
# Diese Funktionen sind pure und werden vom Digest-Workflow
# (scripts/health_check_digest.py) aufgerufen. Trennen Aggregations-
# Logik (testbar Pythonisch) von I/O + ntfy-Send (Skript-Level).
#
# Konsekutiv-Counter laut User-Klärung 15.05.2026: separate State-
# Datei ``health_check_digest_state.json`` (statt
# ``agent_state.json["provider_health_state"]``), damit ki_agent +
# Daily-Run keinen Race auf den Counter haben.


# Provider-Schwellen für Coverage-basierte Fails (Spec Z. 124).
DIGEST_COVERAGE_THRESHOLD_TIER1 = 80.0   # < 80 % → fail sofort
DIGEST_COVERAGE_THRESHOLD_TIER23 = 50.0  # < 50 % → fail (+ consecutive für T2/T3)
DIGEST_CONSECUTIVE_THRESHOLD = 3         # 3-in-Folge für Tier 2/3
DIGEST_STALE_DAYS = 7                    # Counter-Reset nach 7 d Inaktivität

# ── Diagnose-Prompt im crit-Push (09.08.2026) ────────────────────────────────
# Bei crit hängt der Digest EINEN fertigen, kopierbaren READ-ONLY-Diagnose-
# Prompt an den Push-Body (Easy tippt ihn in die Claude-Code-Instanz). Der
# Prompt ist NIEMALS ein Bau-Prompt — die harte Linie dieser Stufe. Auslöser
# NUR crit (warn bleibt promptlos). Fail-soft: scheitert die Erzeugung ODER
# würde der Body das ntfy-Limit sprengen → der crit-Push geht UNVERÄNDERT raus
# (ein crit ohne Prompt ist okay, ein verschluckter crit nicht).
#
# ntfy.sh message-size-limit = 4096 Bytes. KORREKTUR 17.11.2026: darüber gibt
# es KEIN HTTP 413 — ntfy macht aus dem Body einen Anhang „attachment.txt“, der
# auf ntfy.sh nach 3 h verfällt (ntfy docs/publish.md „Longer messages are
# treated as attachments“, server/config.go DefaultAttachmentExpiryDuration;
# Beleg: Digest 16.11.2026, 6189 Bytes, als verfallener Anhang angekommen).
# Der Push selbst wird seit 17.11.2026 von compose_digest_push auf
# DIGEST_PUSH_MAX_BYTES gedeckelt; dieser ältere Deckel gilt nur noch für den
# Diagnose-Prompt im vollständigen Body:
DIGEST_BODY_SAFE_BYTES = 3800            # crit-Body + Prompt nur bis hierher
_DIAGNOSE_PROMPT_SEP = "--- Diagnose-Prompt zum Kopieren: ---"
_DIAGNOSE_PROMPT_HEADER = (
    "PROJEKT: Squeeze Report — Repo easywebb911/Aktien-Update. Falls du NICHT "
    "in diesem Repo arbeitest: STOPP — nur melden \"falscher Chat\".\n"
    "Absolute Vorsicht, kein Risiko. READ-ONLY DIAGNOSE, nichts bauen, kein PR."
)
_DIAGNOSE_PROMPT_FOOTER = (
    "Nichts ändern, melden statt fixen. Easy entscheidet nach dem Bericht."
)
# Signal-spezifische Kontext-/Frage-Blöcke (READ-ONLY — kein Bau-Verb). ``{d}``
# = der konkrete detail-/reason-Text des Laufs. Pro crit-fähigem Signal genau
# die Fragen, die ein guter Diagnose-Prompt für DIESES Signal stellen würde.
_DIAGNOSE_SIGNAL_BLOCKS = {
    "S1": (
        "[S1] score_history-Persistenz: {d}\n"
        "→ Prüfe: Lief der Daily-Run heute (app_data.last_daily_run_ts / "
        "run_phase)? Schreibt apply_score_smoothing → _save_score_history die "
        "heutigen Einträge? Ist score_history.json lesbar und nicht fälschlich "
        "gepruned? Welche Top-10-Ticker fehlen seit wann?"
    ),
    "S2": (
        "[S2] setup_scores-Coverage: {d}\n"
        "→ Prüfe: Warum stehen zu wenige Tickers in app_data.setup_scores? Lief "
        "der Daily-Run-Enrichment-Pfad durch? Screener-Pool leer / Filter zu "
        "streng? Ist app_data.json frisch (generated_at, last_daily_run_ts)?"
    ),
    "S3": (
        "[S3] Positions-Preis fehlt: {d}\n"
        "→ Prüfe: _fetch_position_market_data — yfinance-Singleton-Fetch je "
        "Position; NaN-Close trotz _finite/dropna-Guard? Ticker delisted/"
        "umbenannt? Lief der Daily-Run (setzt current_price 2×/Werktag)? Ist der "
        "yfinance_singletons-Provider-Record grün?"
    ),
    "S9": (
        "[S9] HTML/DOM-Sanity: {d}\n"
        "→ Prüfe: Welche DOM-Klasse ist gebrochen (article / card-cockpit / "
        "cockpit-price / cockpit-pillar)? Selektor-Mismatch nach Template-"
        "Änderung? Ist der Outer-Page-Golden-Test grün? Welcher Commit hat "
        "generate_html_v1 / templates zuletzt berührt?"
    ),
    "S10": (
        "[S10] Backtest-Daten-Integrität: {d}\n"
        "→ Prüfe: Welches MUSS-Feld füllt nicht, welcher Fetch/Helper speist es, "
        "seit wann null (letzter grüner V4-Eintrag in backtest_history.json)? "
        "Provider tot / Schema-Drift? Betrifft es neue oder alle Einträge?"
    ),
    "S16": (
        "[S16] Wahrheits-Abgleich: {d}\n"
        "→ Prüfe: Welche Zeilen/Felder weichen ab (truth_check_log.jsonl, letzte "
        "zwei Läufe)? Rechnet scripts/truth_check.py hier exakt wie die Produktion "
        "(ki_agent.update_backtest_returns / backtest_history._final_window / "
        "update_exit_shadow_forwards)? Wann und von welchem Pfad wurde der "
        "gespeicherte Wert geschrieben (vor Final-Close-Fix #647/#651, Backfill, "
        "Korrektur #648/#652)? Hat Yahoo eine Dividende/einen Split nachträglich "
        "eingerechnet? Ein Ticker oder viele (Yahoo-Datenänderung)?"
    ),
    "S12": (
        "[S12] postclose-Run-Frequenz: {d}\n"
        "→ Prüfe: Lief der 21:37-UTC-postclose-Cron (GitHub-Actions-Drop/-Drift)? "
        "RUN_PHASE-Resolution korrekt (resolve_run_phase)? Wie viele Werktage "
        "ohne echten postclose — welcher Backtest-EOD-Snapshot ist "
        "unwiederbringlich verloren?"
    ),
}
_DIAGNOSE_PROVIDER_BLOCK = (
    "[Provider] {prov} (Tier {tier}) crit: {d}\n"
    "→ Prüfe: Ist die Datenquelle erreichbar (HTTP-Status / Rate-Limit / "
    "Endpoint-Change)? Coverage-Einbruch — welche Ticker fehlen? Seit wie vielen "
    "Läufen in Folge? Greift die Fallback-Kette (provider_health.jsonl / "
    "_instrument_provider_call)?"
)
# Fallback-Block für ein crit-Signal ohne eigenes Template (z. B. eine später
# ergänzte crit-fähige ID) — nennt Signal + Werte generisch, bleibt READ-ONLY.
_DIAGNOSE_GENERIC_BLOCK = (
    "[{id}] crit: {d}\n"
    "→ Prüfe: Welcher Code-Pfad/Fetch speist dieses Signal, seit wann bricht es, "
    "was war der letzte grüne Stand? Ursache am Code/an den Daten belegen."
)


# Run-TYPEN (nicht Check-Logik): welcher Workflow den health_check_log-Eintrag
# schrieb. Ein Daily-Run wertet ALLE State-Checks aus, ein ki_agent-Tick nur die
# Teilmenge (S2/S3/S6/S8/S14). Für das Recency-Gating unten zählt darum NUR ein
# sauberer DAILY-Run als beweiskräftige Erholung — für JEDEN Check (Superset).
# Rein aus dem ``run_phase``-Feld der Einträge abgeleitet, kein Check-Bezug.
_DIGEST_DAILY_RUN_PHASES = ("premarket", "postclose")


def _parse_iso_utc(raw) -> datetime | None:
    """ISO-UTC (``…Z``) → aware datetime; fail-safe ``None``.

    Fehlender/kaputter Stempel → ``None``. Das Recency-Gating behandelt
    ``None`` bewusst als „nicht als erholt beweisbar" (Fail-safe: lauter).
    """
    if not isinstance(raw, str) or not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def aggregate_state_fails(entries: list[dict]) -> list[dict]:
    """Aggregiert State-Fails über ein Zeitfenster von Einträgen.

    Pro State-Invariant (S1–S7) wird die Maximal-Severity gemeldet,
    plus die Anzahl Vorkommnisse im Fenster (``count``) und das jüngste
    Fail-Vorkommen (``youngest_ts``). Bei mehrfachen Treffern desselben
    Invariants wird der jüngste detail-String genutzt.

    RECENCY-GATING (28.07.2026): ``count`` ist ein OCCURRENCE-Count im
    24-h-Fenster, NICHT „konsekutiv bis jetzt" — ein behobener Vorfall
    schleppte seine Fenster-Vorkommnisse sonst bis zu 24 h als crit weiter
    (Diagnose 28.07.: S3+S8 als Nachhall des 26./27.07.-Vorfalls, obwohl
    seit 27.07. 16:01Z repariert). Darum wird pro Invariant geprüft, ob nach
    dem JÜNGSTEN Fail-Vorkommen ein sauberer **Daily-Run** (Superset aller
    Checks) folgte, in dem der Invariant NICHT fehlschlug:

      - ja  → ``recovered=True`` + ``recovered_since`` (erster sauberer
              Daily-Run nach dem letzten Fail). Der Digest wertet das als
              „war kaputt, ist erholt" → KEIN crit-Alarm, nur Hinweis.
      - nein (oder kein sauberer Daily-Run im Fenster, oder Stempel
              unparsebar) → ``recovered=False`` → der Fail bleibt AKUT
              (Fail-safe: im Zweifel lauter, nie stiller).

    Wichtig: nur ein sauberer **Daily-Run** zählt als Erholung — ein
    ki_agent-Tick wertet nur die Teilmenge, ein „sauber" dort belegt für
    Daily-only-Checks (S1/S4/S5/S7) nichts. Für S3/S8 wäre ein sauberer
    Tick zwar auch Beleg, aber die Daily-only-Regel ist die konservative
    (= lautere) Wahl und gilt einheitlich für ALLE Invarianten.

    Returnt Liste von Fail-Dicts in stabiler Reihenfolge (S1 → S7).
    """
    entries = list(entries or [])
    by_id: dict[str, dict] = {}
    for e in entries:
        e_dt = _parse_iso_utc(e.get("run_ts"))
        for f in (e.get("state_fails") or []):
            fid = f.get("id")
            if not fid:
                continue
            sev = f.get("severity", "warn")
            cur = by_id.get(fid)
            if cur is None:
                by_id[fid] = {
                    "id":       fid,
                    "severity": sev,
                    "detail":   f.get("detail", ""),
                    "count":    1,
                    "_young":   e_dt,
                }
            else:
                # crit überschreibt warn
                if sev == "crit" and cur["severity"] != "crit":
                    cur["severity"] = "crit"
                cur["detail"] = f.get("detail", cur["detail"])  # jüngster
                cur["count"]  += 1
                # jüngstes Fail-Vorkommen mitführen (max run_ts)
                if e_dt is not None and (cur["_young"] is None
                                         or e_dt > cur["_young"]):
                    cur["_young"] = e_dt
    # Recency-Gating: sauberer Daily-Run NACH dem jüngsten Fail → erholt.
    for fid, rec in by_id.items():
        young = rec.pop("_young")
        recovered_since = None
        if young is not None:
            for e in entries:
                if e.get("run_phase") not in _DIGEST_DAILY_RUN_PHASES:
                    continue
                e_dt = _parse_iso_utc(e.get("run_ts"))
                if e_dt is None or e_dt <= young:
                    continue
                # Fehlt fid in diesem sauberen Daily-Run?
                if not any(sf.get("id") == fid
                           for sf in (e.get("state_fails") or [])):
                    if recovered_since is None or e_dt < recovered_since:
                        recovered_since = e_dt
        rec["youngest_ts"] = (young.strftime("%Y-%m-%dT%H:%M:%SZ")
                              if young is not None else None)
        rec["recovered"] = recovered_since is not None
        rec["recovered_since"] = (
            recovered_since.strftime("%Y-%m-%dT%H:%M:%SZ")
            if recovered_since is not None else None)
    # Stabile Reihenfolge S1 → S7
    return sorted(by_id.values(), key=lambda f: f["id"])


def aggregate_provider_fails(entries: list[dict],
                              counters: dict | None = None,
                              tier_map: dict | None = None,
                              now_ts: datetime | None = None,
                              ) -> list[dict]:
    """Aggregiert Provider-Fails + verwaltet Konsekutiv-Counter.

    Pro Provider werden die Einträge des 24-h-Fensters chronologisch
    durchgegangen. ``counters`` ist das Dict aus
    ``health_check_digest_state.json["consecutive_failures"]`` —
    wird in-place mutiert.

    Trigger-Bedingungen pro Tier (Spec Z. 124):
      - Tier 1: ``http_status != 200`` ODER ``coverage_pct < 80``
                → sofort, kein Counter-Increment nötig
      - Tier 2/3: gleiche Bedingung, aber erst ab
                  ``DIGEST_CONSECUTIVE_THRESHOLD`` Konsekutiv-Fails

    Ein erfolgreicher Run (http_status=200 UND coverage≥50/80) reset
    den Counter auf 0. Provider, die im Fenster gar nicht erschienen
    sind, behalten ihren Counter bis ``DIGEST_STALE_DAYS`` Tage —
    danach wird er auf 0 gesetzt (z. B. Provider deaktiviert).

    Returnt Liste von Fail-Dicts in stabiler Reihenfolge (alphabetisch
    nach Provider-Key).
    """
    counters  = counters if counters is not None else {}
    tier_map  = tier_map or {}
    now_ts    = now_ts or datetime.now(timezone.utc)
    consecutive = counters.setdefault("consecutive_failures", {})
    last_seen   = counters.setdefault("last_seen", {})

    # Gruppieren chronologisch pro Provider
    by_provider: dict[str, list[dict]] = {}
    for e in entries or []:
        prov = e.get("provider")
        if not prov:
            continue
        by_provider.setdefault(prov, []).append(e)

    fails: list[dict] = []
    for prov, rows in by_provider.items():
        rows.sort(key=lambda r: r.get("run_ts", ""))
        tier = int(tier_map.get(prov, rows[-1].get("tier", 3)))
        last_seen[prov] = rows[-1].get("run_ts", now_ts.strftime("%Y-%m-%dT%H:%M:%SZ"))
        for row in rows:
            http_ok = row.get("http_status") == 200
            cov     = row.get("coverage_pct")
            cov_threshold = (DIGEST_COVERAGE_THRESHOLD_TIER1 if tier == 1
                             else DIGEST_COVERAGE_THRESHOLD_TIER23)
            cov_fail = (cov is not None) and (cov < cov_threshold)
            row_fail = (not http_ok) or cov_fail
            if row_fail:
                consecutive[prov] = consecutive.get(prov, 0) + 1
            else:
                consecutive[prov] = 0

        n_consec = consecutive.get(prov, 0)
        if n_consec <= 0:
            continue
        last_row = rows[-1]
        reason   = (last_row.get("error")
                    or (f"coverage {last_row.get('coverage_pct')}%"
                        if last_row.get("coverage_pct") is not None
                           and last_row["coverage_pct"] < (
                               DIGEST_COVERAGE_THRESHOLD_TIER1 if tier == 1
                               else DIGEST_COVERAGE_THRESHOLD_TIER23
                           )
                        else f"HTTP {last_row.get('http_status')}"))
        if tier == 1:
            severity = "crit"
            fails.append({
                "provider":    prov,
                "tier":        tier,
                "severity":    severity,
                "reason":      reason,
                "consecutive": n_consec,
            })
        elif n_consec >= DIGEST_CONSECUTIVE_THRESHOLD_OVERRIDES.get(
                prov, DIGEST_CONSECUTIVE_THRESHOLD):
            severity = "warn"
            fails.append({
                "provider":    prov,
                "tier":        tier,
                "severity":    severity,
                "reason":      reason,
                "consecutive": n_consec,
            })

    # Stale-Counter-Reset (Drift-Schutz): Provider, die seit > N Tagen
    # nicht erschienen sind, bekommen Counter auf 0 (z. B. ENABLED=False
    # für stockanalysis dauerhaft → Counter sollte nicht ewig stale bleiben).
    cutoff = now_ts - timedelta(days=DIGEST_STALE_DAYS)
    for prov in list(consecutive.keys()):
        seen = last_seen.get(prov)
        if not seen:
            continue
        try:
            ts_str = seen[:-1] + "+00:00" if seen.endswith("Z") else seen
            ts = datetime.fromisoformat(ts_str)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            continue
        if ts < cutoff:
            consecutive[prov] = 0

    return sorted(fails, key=lambda f: f["provider"])


def _parse_ts(s: str) -> datetime | None:
    """ISO-UTC-String → aware datetime, oder None bei Parse-Fehler."""
    if not s:
        return None
    try:
        ts_str = s[:-1] + "+00:00" if s.endswith("Z") else s
        ts = datetime.fromisoformat(ts_str)
        return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


def provider_liveness(entries: list[dict],
                      tier_map: dict | None = None,
                      config_flags: dict | None = None,
                      now_ts: datetime | None = None) -> dict:
    """Pro Provider-Key: ``"live"`` | ``"stale"`` | ``"disabled"`` — für die
    dynamische Datenquellen-Anzeige (REIN ANZEIGE, kein Score-Effekt).

    Nutzt dieselbe row_fail-/Konsekutiv-/Stale-Logik wie
    ``aggregate_provider_fails`` (DIGEST_CONSECUTIVE_THRESHOLD,
    DIGEST_STALE_DAYS, Coverage-Schwellen) — KEINE neue Diskriminator-Logik:

      - ``disabled``: ``config_flags[key]`` ist explizit ``False`` (ENABLED-
        Flag aus, z. B. stocktwits/earningswhispers — schreiben keine Zeile,
        dürfen NICHT als „tot" gelten). Hat Vorrang vor allem anderen.
      - ``stale``: Provider hat ≥ Schwelle Konsekutiv-Fails (Tier 2/3) bzw.
        einen Fail (Tier 1) im jüngsten Lauf-Lauf, ODER ist seit
        > DIGEST_STALE_DAYS gar nicht mehr erschienen (kein Log, aber Flag
        nicht aus → echtes Verstummen statt bewusst-aus).
      - ``live``: jüngster Lauf erfolgreich (http 200 + coverage ok).

    Provider ohne Telemetrie-Einträge UND ohne disabled-Flag → ``stale``
    (verstummt). Anti-Flacker: ein 1-Lauf-Hiccup hebt den Konsekutiv-Counter
    nicht über die Schwelle → bleibt ``live``.

    ``config_flags``: ``{provider_key: bool}`` (True=an, False=aus). Fehlt ein
    Key → kein Gate (behandelt wie nicht abschaltbar).
    """
    tier_map = tier_map or {}
    config_flags = config_flags or {}
    now_ts = now_ts or datetime.now(timezone.utc)
    cutoff = now_ts - timedelta(days=DIGEST_STALE_DAYS)

    by_provider: dict[str, list[dict]] = {}
    for e in entries or []:
        prov = e.get("provider")
        if not prov:
            continue
        by_provider.setdefault(prov, []).append(e)

    out: dict[str, str] = {}
    # Union aus Telemetrie-Keys + Flag-Keys + Tier-Map-Keys, damit auch
    # nie-geloggte (disabled) Provider einen Status bekommen.
    all_keys = set(by_provider) | set(config_flags) | set(tier_map)
    for prov in all_keys:
        # 1) disabled hat Vorrang — config-Flag explizit False.
        if config_flags.get(prov) is False:
            out[prov] = "disabled"
            continue
        rows = by_provider.get(prov)
        if not rows:
            # Kein Log + nicht disabled → verstummt.
            out[prov] = "stale"
            continue
        rows.sort(key=lambda r: r.get("run_ts", ""))
        tier = int(tier_map.get(prov, rows[-1].get("tier", 3)))
        # Letzter Eintrag zu alt (> Stale-Tage) → verstummt.
        last_ts = _parse_ts(rows[-1].get("run_ts", ""))
        if last_ts is not None and last_ts < cutoff:
            out[prov] = "stale"
            continue
        # Konsekutiv-Fail-Zähler (identische row_fail-Definition wie
        # aggregate_provider_fails) über die jüngsten Läufe.
        cov_threshold = (DIGEST_COVERAGE_THRESHOLD_TIER1 if tier == 1
                         else DIGEST_COVERAGE_THRESHOLD_TIER23)
        n_consec = 0
        for row in rows:
            cov = row.get("coverage_pct")
            cov_fail = (cov is not None) and (cov < cov_threshold)
            row_fail = (row.get("http_status") != 200) or cov_fail
            n_consec = n_consec + 1 if row_fail else 0
        threshold = (1 if tier == 1
                     else DIGEST_CONSECUTIVE_THRESHOLD_OVERRIDES.get(
                         prov, DIGEST_CONSECUTIVE_THRESHOLD))
        out[prov] = "stale" if n_consec >= threshold else "live"
    return out


# ── §4-Re-Test-Zähler für den Digest-Push (fail-soft, BACKEND-only) ─────────
# Macht den Fortschritt der Exit-B.1-Vorabregistrierung (SESSION_HANDOVER §4)
# im täglichen Health-Check-Push sichtbar. Quelle: matured_backtest_export.jsonl
# (append-only, prune-immun). REIN LESEND — KEIN Frontend-/Golden-/Render-Pfad:
# die #501-Guard verbietet den Export nur im Frontend/Golden, ein Backend-Digest-
# Leser ist davon nicht betroffen. „Löschbar ohne Nebenwirkung" bleibt erhalten:
# fehlt/kaputt die Datei → „nicht ermittelbar", der Digest läuft unverändert.
MATURED_EXPORT_FILE = config.MATURED_EXPORT_FILE
_RETEST_SCORE_MIN = 70    # §4: score≥70-Bucket (Zielpopulation)
_RETEST_N_TARGET  = 250   # §4: Auslöser n≥250


def _read_matured_export_rows(export_path) -> tuple[int, list[dict]] | None:
    """``(total_zeilen, valid_dict_rows)`` aus dem Matured-Export, fail-soft.

    Single-Source-of-Truth für das rohe Datei-Einlesen — sowohl der §4-Zähler
    (``_count_matured_retest``) als auch der Setup-Edge-Freeze-Zähler
    (``_count_setup_edge_freeze_population``) lesen über diesen Helper, damit
    die Parse-/Fail-Mechanik nicht zweimal dupliziert wird. ``total_zeilen``
    zählt JEDE nicht-leere physische Zeile (auch unparsebare — eine kaputte
    Zeile ist weiterhin eine Datei-Zeile). ``valid_dict_rows`` enthält nur
    erfolgreich geparste JSON-Objekte (dicts); unparsebare oder Nicht-Dict-
    Zeilen fehlen dort, tauchen aber in ``total_zeilen`` auf — identisch zum
    bisherigen ``_count_matured_retest``-Verhalten vor diesem Refactor.
    ``None`` bei fehlender/unlesbarer Datei (FileNotFoundError oder jede
    andere I/O-/Encoding-Panne) — raise-frei."""
    try:
        total = 0
        rows: list[dict] = []
        with open(export_path, "r", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if not s:
                    continue
                total += 1
                try:
                    obj = json.loads(s)
                except (json.JSONDecodeError, ValueError, TypeError):
                    continue
                if not isinstance(obj, dict):
                    continue
                rows.append(obj)
        return total, rows
    except FileNotFoundError:
        return None
    except Exception:  # pragma: no cover — jede weitere I/O-/Encoding-Panne
        return None


def _is_exit_b1_population_row(obj: dict) -> bool:
    """§4-Exit-B.1-Population (SESSION_HANDOVER.md §4, Freeze 05.08.2026,
    Definition A): ``provenance == "forward"`` UND ``score >= 70`` —
    **KEIN** Datums-Filter (anders als Setup-Edge/KI-Score — Definition A
    ist bewusst rein herkunfts-/score-basiert, nicht entry-datum-basiert,
    siehe Freeze-Begründung „warum Definition A nicht B"). Single-Source-
    of-Truth, geteilt mit ``_count_matured_retest`` (Zähler) UND
    ``freeze_eval.evaluate_exit_b1_family`` (Auswertungs-Population) —
    EINE Stelle für die Bedingung, kein Drift-Risiko zwischen Zähler und
    Auswertung."""
    sc = obj.get("score")
    return (obj.get("provenance") == "forward"
            and isinstance(sc, (int, float))
            and not isinstance(sc, bool)
            and sc >= _RETEST_SCORE_MIN)


def _count_matured_retest(export_path) -> tuple[int, int] | None:
    """``(n_forward_ge70, total_zeilen)`` aus dem Matured-Export, oder ``None``
    bei fehlender/unlesbarer Datei.

    §4-Menge = ``provenance == "forward"`` UND ``score >= 70`` — **beide**
    Bedingungen (weder forward allein noch score≥70 allein). Raise-frei: jede
    Exception → ``None``. Leere-aber-lesbare Datei → ``(0, 0)``; unparsebare Zeile
    zählt in ``total`` (ist eine Datei-Zeile), aber nicht in ``n`` (§4-Kriterien
    nicht prüfbar); ``score`` fehlend/None/bool → nicht in ``n``.

    Liest seit dem Freeze-Zähler-PR (11.10.2026) über den gemeinsamen Helper
    ``_read_matured_export_rows`` (Single Source of Truth für das Datei-
    Einlesen) — die Filter-Logik selbst (§4-Kriterien: forward + score≥70)
    ist seit dem Exit-B.1-Autorun-PR (31.10.2026) in ``_is_exit_b1_population_row``
    ausgelagert (identische Bedingung, keine zweite Kopie); siehe
    ``scripts/mock_test_freeze_zaehler.py`` für den Vorher/Nachher-Beleg,
    dass dieser Refactor den §4-Rückgabewert nicht verändert hat."""
    result = _read_matured_export_rows(export_path)
    if result is None:
        return None
    total, rows = result
    n = sum(1 for obj in rows if _is_exit_b1_population_row(obj))
    return n, total


def retest_counter_value(export_path=None) -> tuple[int, int] | None:
    """Öffentlicher, dünner Wrapper um ``_count_matured_retest`` — Single-
    Source-of-Truth für den ROHEN ``(n, total)``-Zähler, den sowohl
    ``retest_counter_line`` (tägliche Digest-Zeile) als auch
    ``weekly_summary_lines`` (Wochen-Digest-Block, 25.09.2026) brauchen.
    Keine Logik-Duplikation — beide Konsumenten lesen denselben Wert."""
    path = export_path if export_path is not None else MATURED_EXPORT_FILE
    return _count_matured_retest(path)


def retest_counter_line(export_path=None) -> str:
    """Eine Zeile für den Digest-Push — fail-soft (nie Exception, nie leer).
    Datei fehlt/unlesbar → „nicht ermittelbar"."""
    counts = retest_counter_value(export_path)
    if counts is None:
        return "📊 Re-Test-Zähler (§4): nicht ermittelbar"
    n, total = counts
    return (f"📊 Re-Test-Zähler (§4): n = {n}/{_RETEST_N_TARGET} "
            f"· Export {total} Zeilen")


# ── Setup-Edge/Conviction-Freeze-Zähler für den Digest-Push (11.10.2026) ────
# Macht den Fortschritt der Setup-Edge-Re-Test-Freeze-Vorabregistrierung
# (SESSION_HANDOVER.md, "VORABREGISTRIERUNG — Setup-Edge-Re-Test
# (Score-Trennschärfe), eingefroren 10.10.2026", inkl. Conviction-Zusatz-
# nutzen-Erratum) im täglichen Health-Check-Push sichtbar — ANALOG zum
# §4-Zähler oben, aber mit EIGENER Population (siehe Punkt 2 des Freeze:
# provenance=="forward" UND Eintrittsdatum strikt NACH dem Freeze-Datum UND
# return_5d/return_10d gefüllt, ALLE Scores — kein score>=70-Filter wie §4).
# REIN ZÄHLUNG — keine Outcome-Werte (keine Renditen/Trefferquoten/AUC/
# Quantile). DISPLAY-ONLY: kein neuer Alarm, kein neuer S-Check, keine
# Push-Änderung. Fail-soft wie der §4-Zähler: fehlt/kaputt eine Quelle,
# zeigt der jeweilige Teil „n/a", der Digest läuft unverändert weiter.
_FREEZE_DATE_STR = SETUP_EDGE_FREEZE_DATE          # "10.10.2026", DD.MM.YYYY
_FREEZE_N_TARGET = SETUP_EDGE_FREEZE_N_TARGET      # 250, identisch zu §4

# Fenster für die Rate-Anzeige in ``freeze_counter_line`` (Wächter-Befund
# 30.10.2026): war 14 Kalendertage, zu kurz — ein Eintrag reift erst nach
# 10 Handelstagen (~15 Kalendertage, siehe ``return_10d``-Reifelogik in
# ``matured_export.py``), die "(14T)"-Zeile zeigte deshalb praktisch immer
# 0. REIN ANZEIGE: ändert nur das Rate-Zeitfenster für diese eine Digest-
# Zeile — der Freeze-Populationszähler ``n`` (``_count_setup_edge_freeze_
# population``), ``freeze_eval.py`` und alle Reife-/Schwellen-Werte lesen
# diese Konstante NICHT (siehe Grep-Beleg im PR-Text).
_FREEZE_RATE_WINDOW_DAYS = 28


def _parse_dmy_date(s) -> date | None:
    """Parst ``DD.MM.YYYY`` zu einem ``date``-Objekt, oder ``None`` bei
    jedem Format-/Typ-Fehler. Reiner String-/Datums-Vergleich — identisch
    zum Datumsformat in ``matured_backtest_export.jsonl``/
    ``backtest_history.json`` (ET-Handelstag, siehe
    ``generate_report.py:_marktdaten_timestamp``-Docstring)."""
    if not isinstance(s, str):
        return None
    try:
        return datetime.strptime(s, "%d.%m.%Y").date()
    except (ValueError, TypeError):
        return None


def _is_freeze_population_row(obj: dict, freeze_date: date | None) -> bool:
    """True wenn ``obj`` zur bestätigenden Setup-Edge-Freeze-Population
    gehört (Freeze-Punkt 2): ``provenance == "forward"`` UND Eintrittsdatum
    strikt NACH ``freeze_date`` UND ``return_5d``/``return_10d`` beide
    gefüllt (nicht ``None``). Alle Scores — KEIN score>=70-Filter (das ist
    die §4-spezifische Einschränkung, hier bewusst NICHT angewendet)."""
    if freeze_date is None:
        return False
    if obj.get("provenance") != "forward":
        return False
    entry_date = _parse_dmy_date(obj.get("date"))
    if entry_date is None or entry_date <= freeze_date:
        return False
    if obj.get("return_5d") is None or obj.get("return_10d") is None:
        return False
    return True


def _freeze_population_keys(rows: list[dict], freeze_date: date | None,
                            min_date: date | None = None) -> set[tuple]:
    """Dedupe-Set der ``(ticker, date)``-Schlüssel aller Zeilen, die zur
    Setup-Edge-Freeze-Population gehören (siehe ``_is_freeze_population_row``).
    Dubletten (gleicher Ticker, gleiches Datum) zählen EINMAL — Robustheit
    gegen eine theoretisch mögliche doppelte Export-Zeile. Der reguläre
    Schreibpfad (``matured_export.py``, ``seen``-Set beim Append) verhindert
    Dubletten bereits beim Schreiben; dieser Zähler verlässt sich aber nicht
    allein darauf, sondern dedupliziert selbst defensiv.

    ``min_date`` filtert zusätzlich auf Eintrittsdatum ``>= min_date`` (für
    die 14-Tage-Rate; ``None`` = kein zusätzlicher Filter, nur die
    Freeze-Population-Bedingungen selbst)."""
    keys: set[tuple] = set()
    for obj in rows:
        if not _is_freeze_population_row(obj, freeze_date):
            continue
        if min_date is not None:
            entry_date = _parse_dmy_date(obj.get("date"))
            if entry_date is None or entry_date < min_date:
                continue
        keys.add((obj.get("ticker"), obj.get("date")))
    return keys


def _count_setup_edge_freeze_population(export_path) -> tuple[int, int] | None:
    """``(n, total_zeilen)`` der Setup-Edge-Freeze-Population aus dem
    Matured-Export, oder ``None`` bei fehlender/unlesbarer Datei. Liest über
    denselben ``_read_matured_export_rows``-Helper wie der §4-Zähler (Single
    Source of Truth fürs Datei-Einlesen) — die Populations-Filterung selbst
    ist eigenständig (siehe ``_is_freeze_population_row``), weil sie sich von
    der §4-Population unterscheidet (kein score>=70-Filter, dafür
    Datums-Schranke + Returns-Gefüllt-Pflicht). Dubletten (ticker, date)
    zählen einmal (siehe ``_freeze_population_keys``)."""
    result = _read_matured_export_rows(export_path)
    if result is None:
        return None
    total, rows = result
    freeze_date = _parse_dmy_date(_FREEZE_DATE_STR)
    n = len(_freeze_population_keys(rows, freeze_date))
    return n, total


def _freeze_rate_last_14d(export_path, now: datetime | None = None) -> tuple[int, int] | None:
    """``(zeilen, distinct_handelstage)`` der Freeze-Population mit
    Eintrittsdatum in den letzten ``_FREEZE_RATE_WINDOW_DAYS`` Kalendertagen
    (bezogen auf ``now``, UTC falls nicht gesetzt — Grenze inklusive,
    ``entry_date >= heute - _FREEZE_RATE_WINDOW_DAYS Tage``). Funktionsname
    ist aus Aufrufer-/Test-Kompatibilität historisch bei ``_last_14d``
    geblieben (war vor dem Fenster-Fix 30.10.2026 tatsächlich 14 Tage) —
    das Fenster selbst kommt ausschließlich aus der Konstante oben, NICHT
    aus dem Namen. REINE ZÄHLUNG, keine Rate-/Durchschnitts-Berechnung hier
    (das macht der Line-Builder als reine Text-Formatierung). Dubletten
    (ticker, date) zählen einmal, identisch zu
    ``_count_setup_edge_freeze_population``. ``None`` bei fehlender/
    unlesbarer Datei."""
    result = _read_matured_export_rows(export_path)
    if result is None:
        return None
    total, rows = result
    freeze_date = _parse_dmy_date(_FREEZE_DATE_STR)
    if now is None:
        now = datetime.now(timezone.utc)
    cutoff = now.date() - timedelta(days=_FREEZE_RATE_WINDOW_DAYS)
    keys = _freeze_population_keys(rows, freeze_date, min_date=cutoff)
    tage = {d for (_t, d) in keys}
    return len(keys), len(tage)


def _freeze_ki_coverage_last_report_day(backtest_path) -> str:
    """``"X/Y"`` (KI-Signal-Coverage) oder ``"n/a"`` für den letzten Report-
    Tag in ``backtest_history.json``. REINE ZÄHLUNG, kein Outcome-Wert.

    „n/a" wenn KEINER der Einträge dieses Tages das Feld ``ki_signal_ts``
    überhaupt BESITZT (Tag liegt vor der KI-Score-Coverage-Fix-Einführung,
    PR #587, additives Feld) — Unterscheidung über Schlüssel-Präsenz
    (``"ki_signal_ts" in obj``), NICHT über ``.get(...)`` (das würde
    fehlenden Schlüssel und expliziten ``null``-Wert — Fresh-KI-Fetch
    fehlgeschlagen — ununterscheidbar machen). Sobald mindestens ein
    Eintrag des Tages den Schlüssel trägt, wird numerisch gezählt (auch
    wenn andere Einträge desselben Tages den Schlüssel noch nicht tragen —
    das ist dann echte Teil-Coverage, keine Formatfrage).

    Fail-soft: jeder Fehler (Datei fehlt, kaputtes JSON, leere Liste,
    kein parsbares Datum) → ``"n/a"``, nie eine Exception."""
    try:
        with open(backtest_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, list) or not data:
            return "n/a"
        last_date: date | None = None
        for e in data:
            if not isinstance(e, dict):
                continue
            pd = _parse_dmy_date(e.get("date"))
            if pd is not None and (last_date is None or pd > last_date):
                last_date = pd
        if last_date is None:
            return "n/a"
        last_date_str = last_date.strftime("%d.%m.%Y")
        day_entries = [e for e in data
                       if isinstance(e, dict) and e.get("date") == last_date_str]
        if not day_entries:
            return "n/a"
        if not any("ki_signal_ts" in e for e in day_entries):
            return "n/a"
        total = len(day_entries)
        covered = sum(1 for e in day_entries if e.get("ki_signal_ts") is not None)
        return f"{covered}/{total}"
    except Exception:  # pragma: no cover — jede weitere I/O-/Encoding-Panne
        return "n/a"


def freeze_counter_line(export_path=None, backtest_path=None,
                        now: datetime | None = None) -> str:
    """Eine Zeile „🧪 Freeze-Zähler" für den Digest-Push — fail-soft (nie
    Exception, nie leer). Drei Teile, jeder unabhängig fail-soft (ein
    kaputter Teil zeigt „n/a", die anderen Teile bleiben lesbar):

      (i)   Setup/Conviction-Freeze-Population: ``n = X/250``
      (ii)  Rate: Zeilen/Handelstage in den letzten ``_FREEZE_RATE_WINDOW_DAYS``
            Kalendertagen (war 14T, Wächter-Befund 30.10.2026: ein Eintrag
            reift erst nach ~15 Kalendertagen — 14T zeigte praktisch immer 0;
            jetzt 28T)
      (iii) KI-Abdeckung des letzten Report-Tags (``backtest_history.json``)

    Optional (iv) aus dem Auftrag (Export-weite ki_signal_ts-Zeilenzahl)
    ist bewusst NICHT gebaut — als „Optional" markiert, redundant zu (iii)
    für die heutige Beobachtungs-Frage („kommt KI-Score jetzt durch?") und
    hätte einen dritten Datei-Lesevorgang pro Digest-Lauf gekostet. Siehe
    PR-Bericht."""
    try:
        ep = export_path if export_path is not None else MATURED_EXPORT_FILE
        bp = backtest_path if backtest_path is not None else config.BACKTEST_FILE

        pop = _count_setup_edge_freeze_population(ep)
        pop_txt = (f"n = {pop[0]}/{_FREEZE_N_TARGET}" if pop is not None
                   else "nicht ermittelbar")

        rate = _freeze_rate_last_14d(ep, now=now)
        rate_txt = (f"{rate[0]} Zeilen/{rate[1]} Handelstage "
                    f"({_FREEZE_RATE_WINDOW_DAYS}T)"
                    if rate is not None else "n/a")

        ki_txt = _freeze_ki_coverage_last_report_day(bp)

        return (f"🧪 Freeze-Zähler: Setup/Conviction {pop_txt} · "
                f"Rate {rate_txt} · KI-Abdeckung (letzter Report-Tag) {ki_txt}")
    except Exception:  # pragma: no cover — äußerster Fail-Soft-Guard
        return "🧪 Freeze-Zähler: nicht ermittelbar"


# ── KI-Score-Freeze-Populationszähler für den Digest (22.10.2026) ──────────
# Schließt die Lücke, die der KI-Score-Edge-Test-Freeze selbst offen ließ
# (SESSION_HANDOVER.md, "VORABREGISTRIERUNG — KI-Score-Edge-Test", Punkt 11:
# "Dieser PR baut nur die Doku, kein Digest-Code") — bisher gab es nur
# ``_freeze_ki_coverage_last_report_day`` (Coverage NUR des letzten Report-
# Tags, kein Export-weiter Populationszähler). Population EXAKT nach
# Erratum 16.10.2026 "Population — präzisiert": provenance=="forward" UND
# ki_signal_ts SCHLÜSSEL-PRÄSENT UND ki_signal_score numerisch/endlich UND
# Eintrittsdatum >= Freeze-Datum (einschließend — bewusste Abweichung vom
# Setup-Edge-Vorbild, siehe Freeze-Text dort). REIN ZÄHLUNG — keine
# Outcome-Werte, kein Score-/Filter-/Push-Effekt.
_KI_SCORE_FREEZE_DATE_STR = KI_SCORE_FREEZE_DATE        # "12.10.2026"
_KI_SCORE_FREEZE_N_TARGET = KI_SCORE_FREEZE_N_TARGET    # 250


def _is_finite_number(x) -> bool:
    """True nur für echte, endliche Zahlen — schließt ``None``, ``NaN``,
    ``±Inf`` und ``bool`` aus (``bool`` ist ein ``int``-Subtyp in Python;
    ein versehentlicher ``True``/``False``-Wert würde sonst als 1/0
    durchrutschen)."""
    return (isinstance(x, (int, float)) and not isinstance(x, bool)
            and math.isfinite(x))


def _is_ki_score_candidate_row(obj: dict, freeze_date: date | None) -> bool:
    """True wenn ``obj`` zur KI-Score-Freeze-KANDIDATEN-Menge gehört —
    ALLES außer der Score-Verwertbarkeits-Prüfung selbst (Basis für die
    Ausschluss-Quote, Erratum 16.10.2026: "x Zeilen ausgeschlossen, Anteil
    y%"): ``provenance=="forward"`` UND ``ki_signal_ts`` Schlüssel-präsent
    UND Eintrittsdatum ``>= freeze_date`` UND ``return_5d``/``return_10d``
    beide gefüllt. Die Score-Verwertbarkeit selbst prüft
    ``_is_ki_score_population_row`` zusätzlich."""
    if freeze_date is None:
        return False
    if obj.get("provenance") != "forward":
        return False
    if "ki_signal_ts" not in obj:
        return False
    entry_date = _parse_dmy_date(obj.get("date"))
    if entry_date is None or entry_date < freeze_date:
        return False
    if obj.get("return_5d") is None or obj.get("return_10d") is None:
        return False
    return True


def _is_ki_score_population_row(obj: dict, freeze_date: date | None) -> bool:
    """True wenn ``obj`` zur bestätigenden KI-Score-Freeze-Population
    gehört (Erratum 16.10.2026, "Population — präzisiert"): Kandidat
    (siehe ``_is_ki_score_candidate_row``) UND ``ki_signal_score``
    numerisch/endlich."""
    return (_is_ki_score_candidate_row(obj, freeze_date)
            and _is_finite_number(obj.get("ki_signal_score")))


def _ki_score_population_keys(rows: list[dict], freeze_date: date | None,
                              min_date: date | None = None) -> set[tuple]:
    """Dedupe-Set der ``(ticker, date)``-Schlüssel aller Zeilen in der
    KI-Score-Freeze-Population — analog ``_freeze_population_keys``."""
    keys: set[tuple] = set()
    for obj in rows:
        if not _is_ki_score_population_row(obj, freeze_date):
            continue
        if min_date is not None:
            entry_date = _parse_dmy_date(obj.get("date"))
            if entry_date is None or entry_date < min_date:
                continue
        keys.add((obj.get("ticker"), obj.get("date")))
    return keys


def _count_ki_score_freeze_population(export_path) -> tuple[int, int] | None:
    """``(n, total_zeilen)`` der KI-Score-Freeze-Population aus dem
    Matured-Export, oder ``None`` bei fehlender/unlesbarer Datei. Liest
    über denselben ``_read_matured_export_rows``-Helper wie der Setup-Edge-
    Zähler (Single Source of Truth fürs Datei-Einlesen)."""
    result = _read_matured_export_rows(export_path)
    if result is None:
        return None
    total, rows = result
    freeze_date = _parse_dmy_date(_KI_SCORE_FREEZE_DATE_STR)
    n = len(_ki_score_population_keys(rows, freeze_date))
    return n, total


def _ki_score_freeze_rate_last_14d(export_path, now: datetime | None = None) -> tuple[int, int] | None:
    """``(zeilen, distinct_handelstage)`` der KI-Score-Population mit
    Eintrittsdatum in den letzten ``_FREEZE_RATE_WINDOW_DAYS`` Kalendertagen
    — analog ``_freeze_rate_last_14d``. Fenster seit 30.10.2026 identisch zur
    Setup/Conviction-Rate (dieselbe Konstante, war vorher unabhängig
    hartcodiert 14) — Konsistenz-Nachzug, kein eigenes "(14T)"-Digest-Label
    existierte für diese Funktion (einziger Konsument ist
    ``eval_status_line`` über ``scripts/health_check_digest.py``, zeigt nur
    einen Durchschnitt "ca. X/Y Zeilen/Tag" ohne Fenster-Text). Funktionsname
    bleibt wie bei ``_freeze_rate_last_14d`` aus Aufrufer-Kompatibilität
    historisch bei ``_14d``."""
    result = _read_matured_export_rows(export_path)
    if result is None:
        return None
    total, rows = result
    freeze_date = _parse_dmy_date(_KI_SCORE_FREEZE_DATE_STR)
    if now is None:
        now = datetime.now(timezone.utc)
    cutoff = now.date() - timedelta(days=_FREEZE_RATE_WINDOW_DAYS)
    keys = _ki_score_population_keys(rows, freeze_date, min_date=cutoff)
    tage = {d for (_t, d) in keys}
    return len(keys), len(tage)


# ── Eval-Autorun-Digest-Zeile (Erratum 22.10.2026) ──────────────────────────
# Zwei Zustände pro Test-Familie (Setup-Edge/Conviction, KI-Score), rein
# anzeigend — die eigentliche Trigger-Prüfung + Auswertung läuft in
# ``scripts/freeze_eval.py``/``scripts/health_check_digest.py``. Diese
# Funktion formatiert nur, was der Caller bereits ermittelt hat:
#   - VOR Erreichen des Auslösers: "🧪 <Label>: n = x/250, ca. y Zeilen/Tag"
#   - NACH Auslösung (einmalig, ``verdict_text`` gesetzt): "🧪 <Label>
#     ausgewertet: <Verdikt>, Details in eval_results.jsonl"
# REIN ANZEIGE — kein Score-/Filter-/Push-Effekt, fail-soft (nie Exception).
def eval_status_line(label: str, pop: tuple[int, int] | None, n_target: int,
                     rate: tuple[int, int] | None, *,
                     verdict_text: str | None = None) -> str:
    try:
        if verdict_text:
            return (f"🧪 {label} ausgewertet: {verdict_text}, "
                    f"Details in {EVAL_RESULTS_FILE}")
        n_txt = f"n = {pop[0]}/{n_target}" if pop is not None else "nicht ermittelbar"
        rate_txt = ""
        if rate is not None and rate[1] > 0:
            rate_txt = f", ca. {rate[0] / rate[1]:.1f} Zeilen/Tag"
        return f"🧪 {label}: {n_txt}{rate_txt}"
    except Exception:  # pragma: no cover — äußerster Fail-Soft-Guard
        return f"🧪 {label}: nicht ermittelbar"


# ── Wöchentlicher Zusammenfassungs-Block (Digest-Zusatz, 25.09.2026) ────────
# Bündelt zwei bereits maschinenlesbare, aber bisher verstreute Inhalte zu
# EINEM Montags-Block im bestehenden Health-Check-Digest — KEIN neuer
# Workflow, KEIN neuer externer Datenabruf (SEC-Automatisierung bleibt
# explizit außen vor, eigenes späteres Vorhaben):
#   (a) §4-Re-Test-Zähler-FORTSCHRITT (Delta seit letzter Woche, nicht der
#       ohnehin schon täglich sichtbare Snapshot-Wert aus retest_counter_line)
#   (b) offene/beobachtete Punkte aus ``open_items.json`` (PR #560) — NUR was
#       sich seit dem letzten Wochenblock geändert hat (neu/Status-Wechsel/
#       erledigt), analog dem "nur bei echter Flanke"-Muster aus der
#       Exit-P2-Push-Dedupe-Logik (ki_agent.py) — kein Dauer-Nennen eines
#       unveränderten Zustands.
#
# GATE: nur Montag (``now_ts.weekday() == 0``). Die "nur postclose"-Hälfte
# des status_review_reminder.py-Vorbilds überträgt sich NICHT 1:1 hierher —
# health_check_digest.py läuft NICHT im Zwei-Run-Premarket/Postclose-Modell
# des Daily-Runs, sondern auf einem EIGENEN, einzigen täglichen Cron
# (``47 8 * * *``, siehe health_check_digest.yml). Ein "postclose"-Filter
# ist hier schlicht nicht anwendbar — der Montag-Wochentags-Gate allein
# erreicht denselben Zweck (≈1×/Woche), weil der Digest ohnehin nur 1×/Tag
# läuft. Der bestehende ``_already_sent_today``-Mehrfach-Trigger-Schutz in
# ``health_check_digest.main()`` deckt einen zweiten manuellen
# ``workflow_dispatch`` am selben Montag automatisch mit ab — KEIN
# zusätzlicher State-Dedup-Mechanismus für den Wochenblock selbst nötig
# (Wiederverwendung statt Duplikation, siehe Exzellenz-Block Punkt 4).
#
# STATE: ein neuer verschachtelter Key ``weekly_digest`` in der BESTEHENDEN
# ``health_check_digest_state.json`` (kein neues State-File, keine neue
# Commit-/Retry-Workflow-Logik — reitet auf demselben atomaren
# tmp+os.replace-Write + demselben Git-Retry-Loop im Workflow-YAML mit).
#
# DIFF-KOMPLEXITÄT (Exzellenz-Block Punkt 6, geprüft — KEIN Mini-Stopp
# nötig): der Vergleich ist ein reiner Snapshot-zu-Snapshot-Diff (letzter
# Montag vs. dieser Montag), unabhängig davon, wie oft sich ein Item
# ZWISCHEN zwei Montagen ändert — Zwischenstände werden bewusst nicht
# einzeln nachverfolgt (identisches Prinzip wie beim Exit-P2-Flanken-Modell:
# nur der Endzustand zählt). Einzige Kehrseite: ein Item, das zwischen zwei
# Montagen sowohl neu angelegt ALS AUCH wieder entfernt wird, taucht in
# keinem Snapshot auf und wird nicht gemeldet — akzeptierter, im Repo
# bereits präzedierter Trade-off eines Snapshot-Diffs, kein neues Risiko.

OPEN_ITEMS_FILE = config.OPEN_ITEMS_FILE
_OPEN_ITEMS_ACTIVE_STATUSES = frozenset({"offen", "beobachtet"})


def _load_open_items(path) -> list[dict] | None:
    """Liest ALLE Items aus ``open_items.json``. ``None`` bei fehlender/
    kaputter Datei oder unerwartetem Schema (fail-soft, analog den übrigen
    Digest-Zeilen-Helpern in diesem Modul). Absichtlich rein lesend — keine
    Validierung/Konsistenz-Prüfung (das ist Aufgabe von
    ``scripts/lint_open_items_consistency.py`` im PR-Pfad, nicht dieses
    Backend-Digest-Lesers)."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None
    if not isinstance(raw, dict):
        return None
    items = raw.get("items")
    if not isinstance(items, list):
        return None
    return [it for it in items if isinstance(it, dict)]


def _open_items_active_snapshot(items: list[dict]) -> dict[str, str]:
    """``{id: status}`` NUR für Items mit Status offen/beobachtet — die
    Vergleichs-Basis für den Wochen-Diff. Items ohne ``id`` werden
    übersprungen (kein Diff-Anker möglich)."""
    out: dict[str, str] = {}
    for it in items:
        item_id = it.get("id")
        status = it.get("status")
        if item_id and status in _OPEN_ITEMS_ACTIVE_STATUSES:
            out[item_id] = status
    return out


def _open_items_diff_lines(prev_snapshot: dict, items: list[dict]) -> list[str]:
    """PURE: vergleicht die letzte gespeicherte Snapshot (``{id: status}``)
    gegen die aktuellen Items und liefert NUR Zeilen für tatsächliche
    Änderungen (neu / Status-Wechsel / seit letzter Woche nicht mehr
    offen-beobachtet). Kein Item-Recall für unveränderte Punkte."""
    by_id = {it.get("id"): it for it in items if it.get("id")}
    current = _open_items_active_snapshot(items)
    lines: list[str] = []

    for item_id, status in sorted(current.items()):
        it = by_id.get(item_id, {})
        title = it.get("title") or item_id
        if item_id not in prev_snapshot:
            lines.append(f"  🆕 {title} ({status})")
        elif prev_snapshot[item_id] != status:
            lines.append(f"  🔁 {title}: {prev_snapshot[item_id]} → {status}")

    for item_id in sorted(set(prev_snapshot) - set(current)):
        it = by_id.get(item_id)
        if it is not None:
            title = it.get("title") or item_id
            final_status = it.get("status", "?")
            lines.append(f"  ✅ {title} (jetzt: {final_status})")
        else:
            lines.append(f"  ✅ {item_id} (entfernt)")

    return lines


def weekly_summary_lines(now_ts: datetime, prev_state: dict, *,
                         open_items_path=None,
                         matured_export_path=None) -> tuple[list[str], dict]:
    """PURE (bis auf die zwei fail-soft Datei-Reads): liefert
    ``(lines, state_updates)`` für den wöchentlichen Digest-Zusatzblock.

    ``lines`` ist LEER (``[]``), wenn (a) heute kein Montag ist, ODER
    (b) Montag ist, sich aber NICHTS gegenüber der letzten gespeicherten
    Woche geändert hat (bewusste Rauschen-Vermeidung — siehe Modul-
    Kommentar oben: kein "keine Änderungen"-Leerlauf-Hinweis, der Block
    entfällt dann ganz. Begründung: der übrige Digest-Push selbst dient
    bereits täglich als Liveness-Signal [CLAUDE.md "OK-Push ist bewusst
    täglich"] — ein zusätzliches "diese Woche nichts Neues" für EINEN
    Sub-Block liefert keinen Zusatz-Nutzen, nur genau das Rauschen, das
    dieser Block laut Auftrag vermeiden soll).

    ``state_updates`` ist ``{}`` an einem Nicht-Montag (State bleibt
    unangetastet — der nächste Montag vergleicht weiterhin gegen die
    letzte ECHTE Montags-Snapshot). An einem Montag wird IMMER
    ``{"weekly_digest": {...}}`` zurückgegeben (auch wenn ``lines`` leer
    ist) — der Aufrufer soll den frischen Snapshot trotzdem persistieren,
    sonst würde ein still-unverändertes Item beim übernächsten Montag
    fälschlich wieder als "neu" erscheinen (Snapshot muss weiterrücken).
    """
    if now_ts.weekday() != 0:
        return [], {}

    prev = (prev_state or {}).get("weekly_digest") or {}
    prev_open_snapshot: dict = prev.get("open_items_snapshot") or {}
    prev_retest_n = prev.get("retest_n")

    items = _load_open_items(
        open_items_path if open_items_path is not None
        else OPEN_ITEMS_FILE)
    items = items if items is not None else []
    open_lines = _open_items_diff_lines(prev_open_snapshot, items)
    new_open_snapshot = _open_items_active_snapshot(items)

    counts = retest_counter_value(matured_export_path)
    new_retest_n = counts[0] if counts is not None else prev_retest_n
    retest_line: str | None = None
    if counts is not None:
        n, total = counts
        if prev_retest_n is None:
            retest_line = f"  📊 §4-Zähler: n = {n}/{_RETEST_N_TARGET} (Erstlauf)"
        elif n != prev_retest_n:
            delta = n - prev_retest_n
            sign = "+" if delta >= 0 else ""
            retest_line = (f"  📊 §4-Zähler: {prev_retest_n} → {n} "
                           f"({sign}{delta}) von {_RETEST_N_TARGET}")

    lines: list[str] = []
    if retest_line or open_lines:
        lines.append("📅 Wochenübersicht:")
        if retest_line:
            lines.append(retest_line)
        lines.extend(open_lines)

    state_updates = {
        "weekly_digest": {
            "last_monday_iso": now_ts.strftime("%Y-%m-%d"),
            "retest_n": new_retest_n,
            "open_items_snapshot": new_open_snapshot,
        }
    }
    return lines, state_updates


# ── Fällige Wiedervorlagen (Digest-Zeile, 22.10.2026) ─────────────────────────
# Bisher standen Wiedervorlage-Termine ausschließlich als Freitext in
# SESSION_HANDOVER.md/open_items.json-Beschreibungen — kein Termin erschien
# automatisch, alles hing an Easys/Claudes Erinnerung. Neues OPTIONALES,
# additives Feld ``faellig_am`` (ISO-Datum ``YYYY-MM-DD``) in einzelnen
# Items macht den NÄCHSTEN Termin maschinenlesbar — KEIN Ersatz für die
# Freitext-Wiedervorlage-Historie (die bleibt unverändert bestehen), nur ein
# zusätzlicher, strukturierter Zeiger auf das nächste Datum. Items ohne
# dieses Feld (die meisten — relative/zähler-basierte Wiedervorlagen wie
# "ca. 10 Handelstage") werden hier übersprungen, NICHT fehlinterpretiert.
#
# Berlin-Datum (nicht UTC): ein Digest-Lauf kurz nach Mitternacht UTC kann
# in Berlin schon der nächste Kalendertag sein (CET/CEST = UTC+1/+2) — ein
# reiner UTC-Tagesvergleich würde an dieser Grenze bis zu einen Tag zu spät
# melden. ``now_ts`` kommt bereits tz-aware (UTC) aus
# ``scripts/health_check_digest.py`` — Konvertierung nach Berlin vor dem
# Datums-Vergleich ist deshalb Pflicht, nicht Kosmetik.
_FAELLIG_AM_FIELD = "faellig_am"


def _parse_faellig_am(raw) -> date | None:
    """Fail-soft ISO-Datum-Parser. ``None`` bei fehlendem/kaputtem Feld —
    NIE Exception, NIE Rateversuch (kein Freitext-Parsing, siehe Modul-
    Kommentar oben)."""
    if not isinstance(raw, str):
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def due_items_lines(now_ts: datetime, *, path=None) -> list[str]:
    """Digest-Zeilen für heute fällige / überfällige Wiedervorlagen aus
    ``open_items.json`` (Feld ``faellig_am``). Fail-soft (nie Exception),
    leere Liste wenn nichts fällig ist oder die Datei fehlt/kaputt ist.

    Zwei Zeilenarten (NUR für Items mit Status ``offen``/``beobachtet`` —
    ``erledigt`` wird nie gelistet):
      - ``📅 Heute fällig: <id> – <Kurztitel>``       (``faellig_am == heute``)
      - ``⏰ Überfällig seit N Tagen: <id>``           (``faellig_am < heute``)
    Ein Item mit ``faellig_am`` in der Zukunft erzeugt KEINE Zeile. Ein
    fehlendes/unparsebares ``faellig_am`` wird übersprungen (kein Crash).
    """
    try:
        items = _load_open_items(path if path is not None else OPEN_ITEMS_FILE)
        if not items:
            return []
        if now_ts.tzinfo is None:
            now_ts = now_ts.replace(tzinfo=timezone.utc)
        today_berlin = now_ts.astimezone(ZoneInfo("Europe/Berlin")).date()
        lines: list[str] = []
        for it in items:
            if it.get("status") not in _OPEN_ITEMS_ACTIVE_STATUSES:
                continue
            due = _parse_faellig_am(it.get(_FAELLIG_AM_FIELD))
            if due is None:
                continue
            item_id = it.get("id") or "?"
            if due == today_berlin:
                title = it.get("title") or item_id
                lines.append(f"📅 Heute fällig: {item_id} – {title}")
            elif due < today_berlin:
                days = (today_berlin - due).days
                lines.append(f"⏰ Überfällig seit {days} Tagen: {item_id}")
        return lines
    except Exception:  # pragma: no cover — nie den Digest brechen
        return []


# ── inst_ownership_history-Liveness (Digest-Zeile, 11.08.2026) ────────────────
# LIVENESS, NICHT Änderungen: die #518-Sammlung ist change-based (ein Punkt nur
# bei 13F-Änderung). Eine „letzter neuer Punkt"-Anzeige stünde quartalslang still
# = Fehlalarm-Falle (dieselbe Lehre wie beim §4-Zähler-Stillstand). Deshalb misst
# diese Zeile NICHT die Punkt-Frische, sondern (a) die akkumulierte Struktur der
# Datei und (b) ob der DAILY-RUN-Sammler frisch lief. Der Sammler
# (``_persist_inst_ownership_history``) läuft ungegated in BEIDEN Daily-Run-Phasen
# (premarket + postclose), never-failing → ein frischer Daily-Run = der Pool wurde
# heute beobachtet, auch wenn 13F unverändert und 0 neue Punkte. Genau das trennt
# „Sammler tot" (Daily-Run-Lauf ausständig) von „13F unverändert" (Lauf frisch).
#
# KRITISCH (Guardian-Fix): die Frische wird NUR gegen ``premarket``/``postclose``-
# Läufe gemessen — NICHT gegen den stündlichen ``ki_agent_tick`` (der den Sammler
# NICHT aufruft). Sonst maskierte der stündliche ki_agent einen toten Daily-Run
# und die Zeile zeigte fälschlich „läuft". Der Digest reicht deshalb
# ``latest_daily_run_ts(state_entries)`` als ``last_run_iso`` durch.
INST_OWNERSHIP_HISTORY_FILE = config.INST_OWNERSHIP_HISTORY_FILE
# 90 h: der reale Worst-Case-Abstand vom täglichen 08:47-Digest zum vorigen
# Daily-Run ist der DIENSTAG nach einem Feiertags-Montag — am Feiertag läuft kein
# Daily-Run, der Dienstags-premarket (Cron 06:17, Drift real ~10:40–12:43 UTC)
# landet erst NACH dem 08:47-Digest → letzter Lauf = Fr-postclose (real
# ~22:14–23:11 UTC) → Di 08:47 − Fr 23:11 ≈ 82 h. (Ein gewöhnlicher Montag ist
# nur ~58 h, klar darunter.) 90 h toleriert beide Fälle (kein Wochenend-/
# Feiertags-Fehlalarm), flaggt aber einen echt toten Daily-Run (ein zusätzlich
# verpasster Handelstag → > 90 h). Sekundär zu S12 (workday-genaue postclose-
# Frequenz, die primäre + schärfere Alarm-Instanz).
# WICHTIG: der Digest MUSS das Freshness-Fenster gegen einen JSONL-Load laden,
# der WEITER ist als diese Schwelle (``_INST_OWN_LOOKBACK_HOURS`` unten), nicht
# gegen das 24h-Standard-Fenster — sonst wäre die Schwelle unerreichbar und der
# Freitag-postclose am Montag-Digest bereits weggeschnitten (Wochenend-Fehlalarm).
_INST_OWN_FRESH_HOURS = 90
# Lookback für den Daily-Run-Liveness-JSONL-Load im Digest. MUSS >
# _INST_OWN_FRESH_HOURS sein (Reachability-Invariante, per Test verriegelt),
# damit ein noch-frischer (≤ 90 h) Daily-Run im geladenen Fenster liegt.
_INST_OWN_LOOKBACK_HOURS = 96


def latest_daily_run_ts(entries) -> str | None:
    """Jüngster ``run_ts`` NUR aus Daily-Run-Läufen (premarket/postclose).

    Filtert den stündlichen ``ki_agent_tick`` heraus — der schreibt zwar in
    ``health_check_log.jsonl``, ruft aber ``_persist_inst_ownership_history``
    NICHT. Ohne diesen Filter maskierte der stündliche ki_agent einen toten
    Daily-Run-Sammler. Fail-soft: leere/kaputte Eingabe → ``None``.
    """
    try:
        ts = [e.get("run_ts") for e in (entries or [])
              if isinstance(e, dict)
              and e.get("run_phase") in _DIGEST_DAILY_RUN_PHASES
              and e.get("run_ts")]
        return max(ts) if ts else None
    except Exception:  # pragma: no cover — nie den Digest brechen
        return None


def _read_inst_ownership_history(path):
    """Fail-soft Reader → ``(state, counts)``. NIE Exception.

    ``state``:
      ``"absent"``     — Datei existiert NICHT (Zustand b: noch nie gesammelt).
      ``"unparsable"`` — Datei da, aber kein gültiges JSON-Dict (Zustand c).
      ``"empty"``      — Datei da, parst zu leerem Dict (Zustand c: nichts drin).
      ``"ok"``         — Datei da mit Daten, ``counts = (n_tickers, n_points)``.
    Schema (aus #518): ``{ticker: [{date, inst_ownership, insider_ownership}, …]}``.
    """
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return ("absent", None)
    except (json.JSONDecodeError, OSError, UnicodeDecodeError, ValueError):
        return ("unparsable", None)
    if not isinstance(data, dict):
        return ("unparsable", None)
    if not data:
        return ("empty", (0, 0))
    n_tickers = 0
    n_points = 0
    for _t, series in data.items():
        if isinstance(series, list):
            n_tickers += 1
            n_points += sum(1 for p in series if isinstance(p, dict))
    return ("ok", (n_tickers, n_points))


def _inst_own_run_age_hours(last_run_iso, now_ts=None):
    """Alter des letzten Laufs in Stunden aus ISO-UTC + ``now_ts``.
    ``None`` bei fehlendem/unparsebarem Stempel."""
    dt = _parse_iso_utc(last_run_iso)
    if dt is None:
        return None
    now = now_ts or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return (now - dt).total_seconds() / 3600.0


def inst_ownership_liveness_line(hist_path=None, *, last_run_iso=None,
                                 now_ts=None) -> str:
    """Eine Zeile LIVENESS für den Digest-Push — fail-soft (nie Exception/leer).

    Drei Zustände klar getrennt (Kernanforderung):
      a) **läuft** — Datei da + Sammler-Lauf frisch → „läuft · N Ticker · M Punkte".
      b) **noch nie gesammelt** — Datei existiert nicht (KEIN Fehler, KEIN „0
         beobachtet", KEIN „nicht ermittelbar") → „sammelt ab dem nächsten postclose".
      c) **kaputt** — Datei unlesbar/leer ODER Sammler-Lauf ausständig (tot).

    ``last_run_iso`` (vom Digest aus dem 24h-Fenster) beweist „heute beobachtet":
    gesetzt+jung → frisch, fehlend/alt → Lauf ausständig. Trennt so „13F
    unverändert" (frisch, 0 neue Punkte OK) von „Sammler tot" (Lauf ausständig).
    """
    try:
        path = hist_path if hist_path is not None else INST_OWNERSHIP_HISTORY_FILE
        state, counts = _read_inst_ownership_history(path)
        if state == "absent":
            return ("🏛 Inst-Ownership: sammelt ab dem nächsten postclose "
                    "(Datei noch nicht angelegt)")
        if state == "unparsable":
            return "🏛 Inst-Ownership: Datei unlesbar/kaputt"
        if state == "empty":
            return "🏛 Inst-Ownership: Datei leer — kein Ticker gesammelt"
        n_tickers, n_points = counts
        age = _inst_own_run_age_hours(last_run_iso, now_ts)
        fresh = age is not None and age <= _INST_OWN_FRESH_HOURS
        if fresh:
            return (f"🏛 Inst-Ownership: läuft · {n_tickers} Ticker · "
                    f"{n_points} Punkte")
        return (f"🏛 Inst-Ownership: {n_tickers} Ticker · {n_points} Punkte · "
                f"Sammler-Lauf ausständig (>{_INST_OWN_FRESH_HOURS}h)")
    except Exception:  # pragma: no cover — nie den Digest brechen
        return "🏛 Inst-Ownership: Status nicht ermittelbar"


# ── options_oi_history-Liveness (Digest, 11.08.2026) ──────────────────────────
# ANDERS als inst_ownership: der Sammler läuft NUR postclose (1×/Werktag), NICHT
# beide Phasen. Die Frische wird deshalb NICHT gegen den generischen Daily-Run-
# Stempel gemessen (der wäre auch bei totem postclose durch premarket frisch),
# sondern gegen das NEUESTE ``date`` IN DER DATEI selbst — das ist der einzige
# ehrliche „wann hat der Sammler zuletzt geschrieben"-Anker.
OPTIONS_OI_HISTORY_FILE = config.OPTIONS_OI_HISTORY_FILE
# 5 Kalendertage: der postclose-Sammler schreibt 1×/Werktag. Worst-Case normaler
# Abstand am Digest-Morgen: Fr-postclose (date=Fr), langes Wochenende + Feiertags-
# Montag, Di-postclose noch nicht gelaufen → Di-08:47-Digest sieht newest=Fr =
# 4 Tage. 5 vermeidet den Fehlalarm; ein ECHT toter Sammler zeigt ≥ 6 Tage
# innerhalb von 2 Digests. (S12 bleibt die schärfere workday-genaue postclose-
# Instanz; diese Zeile ist der weiche Digest-Sichtbarkeits-Hinweis.)
_OPTIONS_OI_STALE_DAYS = 5


def _read_options_oi_history(path):
    """Fail-soft Reader → ``(state, info)``. NIE Exception.

    ``state``:
      ``"absent"``     — Datei existiert NICHT (Zustand b: noch nie gesammelt).
      ``"unparsable"`` — Datei da, aber kein gültiges JSON-Dict (Zustand c).
      ``"empty"``      — Datei da, parst zu leerem Dict ODER ohne datierte Punkte
                         (Zustand c).
      ``"ok"``         — ``info`` = ``{n_tickers, n_points, newest_date,
                         tickers_on_newest, chains_on_newest}``.
    Schema: ``{ticker: [{date, expiry, spot, shares_outstanding, calls, puts}, …]}``
    (seit 14.11.2026 je neuem Punkt zusätzlich ``oi_abgerufen_utc/_et``, ``oi_stand``;
    hier nicht gelesen).
    ``chains_on_newest`` zählt Punkte am neuesten Datum mit ``calls is not None``
    (None = keine Kette; ``[]`` = Kette da, kein oi>0-Strike — beide sind gültige
    Beobachtungen, aber nur ``None`` heißt „unbeobachtbar")."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return ("absent", None)
    except (json.JSONDecodeError, OSError, UnicodeDecodeError, ValueError):
        return ("unparsable", None)
    if not isinstance(data, dict):
        return ("unparsable", None)
    if not data:
        return ("empty", None)
    n_tickers = 0
    n_points = 0
    newest = None
    for series in data.values():
        if not isinstance(series, list):
            continue
        n_tickers += 1
        for p in series:
            if not isinstance(p, dict):
                continue
            n_points += 1
            d = p.get("date")
            if isinstance(d, str) and (newest is None or d > newest):
                newest = d
    if newest is None:
        return ("empty", None)          # Ticker-Keys da, aber kein datierter Punkt
    tickers_on_newest = 0
    chains_on_newest = 0
    for series in data.values():
        if not isinstance(series, list):
            continue
        for p in series:
            if isinstance(p, dict) and p.get("date") == newest:
                tickers_on_newest += 1
                if p.get("calls") is not None:   # None = keine Kette (unbeobachtbar)
                    chains_on_newest += 1
                break
    return ("ok", {"n_tickers": n_tickers, "n_points": n_points,
                   "newest_date": newest, "tickers_on_newest": tickers_on_newest,
                   "chains_on_newest": chains_on_newest})


def _options_oi_date_age_days(newest_date, now_ts=None):
    """Kalendertage zwischen ``newest_date`` (ISO ``YYYY-MM-DD``) und ``now``.
    ``None`` bei fehlendem/unparsebarem Datum."""
    try:
        y, m, d = (int(x) for x in newest_date.split("-"))
        nd = date(y, m, d)
    except (ValueError, AttributeError, TypeError):
        return None
    now = now_ts or datetime.now(timezone.utc)
    return (now.date() - nd).days


def options_oi_liveness_line(hist_path=None, *, now_ts=None) -> str:
    """Eine Zeile LIVENESS für den Digest — fail-soft (nie Exception/leer).

    Drei Zustände klar getrennt (Kernanforderung), Frische aus dem NEUESTEN
    ``date`` in der Datei (postclose-only Sammler):
      a) **läuft** — Datei da + Stand frisch → „läuft · {stand}: N Ticker mit
         Kette (von M) · K gesamt · P Punkte".
      b) **noch nie gesammelt** — Datei fehlt (KEIN Fehler) → „sammelt ab dem
         nächsten postclose".
      c) **kaputt** — Datei unlesbar/leer, ODER Stand überfällig, ODER letzter
         Lauf erfasste 0 Ketten.

    Gesamt-Ticker + Gesamt-Punkte stehen in jeder ok-Variante, damit ein stiller
    Ausfall am Folgetag (Punkte wachsen nicht) auffällt."""
    try:
        path = hist_path if hist_path is not None else OPTIONS_OI_HISTORY_FILE
        state, info = _read_options_oi_history(path)
        if state == "absent":
            return ("🎯 Options-OI: sammelt ab dem nächsten postclose "
                    "(Datei noch nicht angelegt)")
        if state == "unparsable":
            return "🎯 Options-OI: Datei unlesbar/kaputt"
        if state == "empty":
            return "🎯 Options-OI: Datei leer — kein Ticker gesammelt"
        n_t = info["n_tickers"]
        n_p = info["n_points"]
        newest = info["newest_date"]
        on_new = info["tickers_on_newest"]
        chains = info["chains_on_newest"]
        age = _options_oi_date_age_days(newest, now_ts)
        if age is None or age > _OPTIONS_OI_STALE_DAYS:
            return (f"🎯 Options-OI: {n_t} Ticker · {n_p} Punkte · "
                    f"Sammler-Lauf überfällig (letzter Stand {newest}, "
                    f">{_OPTIONS_OI_STALE_DAYS}d)")
        if chains == 0:
            return (f"🎯 Options-OI: letzter Lauf {newest} erfasste 0 Ketten "
                    f"(von {on_new} Tickern) — kaputt/leer · {n_t} Ticker · "
                    f"{n_p} Punkte")
        return (f"🎯 Options-OI: läuft · {newest}: {chains} Ticker mit Kette "
                f"(von {on_new}) · {n_t} gesamt · {n_p} Punkte")
    except Exception:  # pragma: no cover — nie den Digest brechen
        return "🎯 Options-OI: Status nicht ermittelbar"


# ── options_chain_raw-Liveness (Digest, 17.10.2026) ───────────────────────────
# Analog options_oi_liveness_line, aber JSONL statt Dict-JSON (eine Zeile je
# (ticker, date)). Zusätzlicher QUALITÄTS-Zähler (Kernzweck dieser Zeile):
# Yahoo liefert Optionspreise nach Börsenschluss (postclose-Lauf 21:37 UTC)
# oft mit Bid/Ask = 0 — ob die Rohdaten für eine spätere Leihgebühr-/
# Net-Delta-Auswertung überhaupt brauchbar sind, zeigt sich NUR an diesem
# Anteil, nicht an der reinen Zeilenzahl. REIN ANZEIGEND, kein Alarm, kein
# neuer S-Check, keine Push-Änderung.
_OPTIONS_CHAIN_RAW_STALE_DAYS = 5   # identisch zu _OPTIONS_OI_STALE_DAYS (gleicher Sammel-Rhythmus)


def _read_options_chain_raw(path):
    """Fail-soft JSONL-Reader → ``(state, info)``. NIE Exception.

    ``state``:
      ``"absent"``     — Datei existiert NICHT (noch nie gesammelt).
      ``"unparsable"``/``"empty"`` — keine gültige Zeile mit Datum.
      ``"ok"``         — ``info`` = ``{n_rows, newest_date, rows_on_newest,
                         atm_total, atm_bidask_ok}``.

    ``atm_total``/``atm_bidask_ok`` zählen NUR über die Zeilen des NEUESTEN
    Datums, über alle Strikes aller erfassten Verfälle (``calls`` + ``puts``)
    mit ``|strike/spot − 1| <= OPTIONS_CHAIN_RAW_DIGEST_ATM_RANGE`` (engeres
    Fenster als der ±30 %-Speicher-Filter) — ``atm_bidask_ok`` zählt davon
    die mit ``bid > 0 AND ask > 0``. Kaputte/unparsebare Einzelzeilen werden
    übersprungen, nicht die ganze Datei verworfen."""
    try:
        rows: list = []
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if not s:
                    continue
                try:
                    obj = json.loads(s)
                except (json.JSONDecodeError, ValueError, TypeError):
                    continue
                if isinstance(obj, dict):
                    rows.append(obj)
    except FileNotFoundError:
        return ("absent", None)
    except Exception:
        return ("unparsable", None)
    if not rows:
        return ("empty", None)
    newest = None
    for r in rows:
        d = r.get("date")
        if isinstance(d, str) and (newest is None or d > newest):
            newest = d
    if newest is None:
        return ("empty", None)
    rows_on_newest = [r for r in rows if r.get("date") == newest]
    atm_total = 0
    atm_bidask_ok = 0
    for r in rows_on_newest:
        spot = r.get("spot")
        if not isinstance(spot, (int, float)) or isinstance(spot, bool) or spot <= 0:
            continue
        for exp in (r.get("expiries") or []):
            if not isinstance(exp, dict):
                continue
            for side in ("calls", "puts"):
                for leg in (exp.get(side) or []):
                    if not isinstance(leg, dict):
                        continue
                    strike = leg.get("strike")
                    if not isinstance(strike, (int, float)) or isinstance(strike, bool):
                        continue
                    if abs(strike / spot - 1) > OPTIONS_CHAIN_RAW_DIGEST_ATM_RANGE:
                        continue
                    atm_total += 1
                    bid = leg.get("bid")
                    ask = leg.get("ask")
                    if (isinstance(bid, (int, float)) and not isinstance(bid, bool) and bid > 0
                            and isinstance(ask, (int, float)) and not isinstance(ask, bool) and ask > 0):
                        atm_bidask_ok += 1
    return ("ok", {"n_rows": len(rows), "newest_date": newest,
                   "rows_on_newest": len(rows_on_newest),
                   "atm_total": atm_total, "atm_bidask_ok": atm_bidask_ok})


def options_chain_raw_liveness_line(path=None, *, now_ts=None) -> str:
    """Eine Zeile für den Digest — fail-soft (nie Exception/leer). Zeigt
    Zeilenzahl + den Bid/Ask-Brauchbarkeits-Anteil am ATM-nahen Fenster des
    letzten Sammel-Tages (Kernzweck: nach Börsenschluss sind Bid/Ask oft 0)."""
    try:
        p = path if path is not None else OPTIONS_CHAIN_RAW_FILE
        state, info = _read_options_chain_raw(p)
        if state == "absent":
            return ("📦 Options-Rohkette: sammelt ab dem nächsten postclose "
                    "(Datei noch nicht angelegt)")
        if state in ("unparsable", "empty"):
            return "📦 Options-Rohkette: Datei unlesbar/leer"
        n_rows  = info["n_rows"]
        newest  = info["newest_date"]
        y       = info["rows_on_newest"]
        atm_tot = info["atm_total"]
        atm_ok  = info["atm_bidask_ok"]
        age = _options_oi_date_age_days(newest, now_ts)   # dieselbe Helper-Logik wie options_oi
        if age is None or age > _OPTIONS_CHAIN_RAW_STALE_DAYS:
            return (f"📦 Options-Rohkette: {n_rows} Ticker-Tage · "
                    f"Sammler-Lauf überfällig (letzter Stand {newest}, "
                    f">{_OPTIONS_CHAIN_RAW_STALE_DAYS}d)")
        return (f"📦 Options-Rohkette: läuft · {n_rows} Ticker-Tage · "
                f"letzter Tag {newest}: {y} Ticker · "
                f"Bid&Ask > 0 bei {atm_ok} von {atm_tot} ATM-nahen Strikes (±10 %)")
    except Exception:  # pragma: no cover — nie den Digest brechen
        return "📦 Options-Rohkette: Status nicht ermittelbar"


# ── news_coverage-Liveness (Digest, 21.10.2026) ───────────────────────────────
# News-Coverage-Watchdog: SCHRITT-0-Befund war ein 19+ Tage unbemerkter
# Totalausfall der Karten-News (ab 02.10.2026 02:16 UTC), weil es für
# ``get_yahoo_news``/``get_combined_news`` (generate_report.py) KEINEN
# persistierten Zähler gab — anders als die Provider-Health-Tier-3-
# Telemetrie ``news_rss`` (ki_agent.py), die eine KOMPLETT unabhängige
# News-Pipeline misst (5 RSS-Quellen, eigener Score-Pfad) und während des
# Ausfalls unbeeinträchtigt weiterlief. Diese Zeile schließt NUR die
# Karten-News-Lücke — reine Anzeige, kein Alarm/Push, kein neuer S-Check.

def _read_news_coverage(path):
    """Fail-soft JSONL-Reader → ``(state, info)``. NIE Exception.

    ``state``:
      ``"absent"``     — Datei existiert NICHT (noch nie gesammelt).
      ``"unparsable"``/``"empty"`` — keine gültige Zeile.
      ``"ok"``         — ``info`` = ``{"rows": [...]}`` (alle gültigen
                         Zeilen, Einfüge-Reihenfolge = Lauf-Reihenfolge).
    """
    try:
        rows: list = []
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if not s:
                    continue
                try:
                    obj = json.loads(s)
                except (json.JSONDecodeError, ValueError, TypeError):
                    continue
                if isinstance(obj, dict):
                    rows.append(obj)
    except FileNotFoundError:
        return ("absent", None)
    except Exception:
        return ("unparsable", None)
    if not rows:
        return ("empty", None)
    return ("ok", {"rows": rows})


def news_coverage_liveness_line(path=None, *, now_ts=None) -> str:
    """Eine Zeile für den Digest — fail-soft (nie Exception/leer). Zeigt
    die Abdeckung des LETZTEN Laufs (Top-10 + Watchlist, Quellenaufteilung
    yfinance/RSS-Fallback)."""
    try:
        p = path if path is not None else NEWS_COVERAGE_LOG_FILE
        state, info = _read_news_coverage(p)
        if state == "absent":
            return "📰 News-Abdeckung: sammelt ab dem nächsten Lauf (Datei noch nicht angelegt)"
        if state in ("unparsable", "empty"):
            return "📰 News-Abdeckung: Datei unlesbar/leer"
        last = info["rows"][-1]
        n_top10  = last.get("n_top10") or 0
        top10_ok = last.get("top10_mit_news") or 0
        n_wl     = last.get("n_wl") or 0
        wl_ok    = last.get("wl_mit_news") or 0
        yf_kept  = last.get("yfinance_kept") or 0
        rss_kept = last.get("rss_fallback_kept") or 0
        return (f"📰 News-Abdeckung: letzter Lauf Top-10 {top10_ok}/{n_top10} · "
                f"Watchlist {wl_ok}/{n_wl} · Quelle yfinance {yf_kept} / RSS {rss_kept}")
    except Exception:  # pragma: no cover — nie den Digest brechen
        return "📰 News-Abdeckung: Status nicht ermittelbar"


def apewisdom_attention_digest_line(path=None, *, now_ts=None) -> str:
    """Eine Digest-Zeile für die Reddit-Aufmerksamkeits-Schattensammlung
    (ApeWisdom, 23.10.2026) — fail-soft (nie Exception/leer). Zeigt, wie
    viele überwachte Ticker am LETZTEN Sammel-Tag auf Reddit erwähnt wurden
    (``found=True``) und die Summe ihrer Mentions ("Punkte"). Rein
    deskriptiv — KEIN Score-/Push-/Top-10-Bezug; diese Sammlung fließt in
    keinen Berechnungspfad zurück (siehe generate_report.py-Konstanten-
    Block + open_items.json "reddit-shadow-apewisdom")."""
    try:
        p = path if path is not None else APEWISDOM_ATTENTION_LOG_FILE
        state, info = _read_news_coverage(p)
        if state == "absent":
            return "🗣 Reddit-Schatten (ApeWisdom): sammelt ab dem nächsten Lauf (Datei noch nicht angelegt)"
        if state in ("unparsable", "empty"):
            return "🗣 Reddit-Schatten (ApeWisdom): Datei unlesbar/leer"
        rows = info["rows"]
        last_date = rows[-1].get("date")
        last_day_rows = [r for r in rows if r.get("date") == last_date]
        n_found = sum(1 for r in last_day_rows if r.get("found"))
        total_mentions = sum(int(r.get("mentions") or 0)
                              for r in last_day_rows if r.get("found"))
        return (f"🗣 Reddit-Schatten (ApeWisdom): läuft · "
                f"{n_found} Ticker · {total_mentions} Punkte")
    except Exception:  # pragma: no cover — nie den Digest brechen
        return "🗣 Reddit-Schatten (ApeWisdom): Status nicht ermittelbar"


def news_coverage_warn_line(path=None, *, now_ts=None) -> str | None:
    """Warnzeile NUR wenn in ALLEN Läufen im ``NEWS_COVERAGE_WARN_WINDOW_
    HOURS``-Fenster die Summe (Top-10-mit-News + Watchlist-mit-News) 0 war
    — sonst ``None`` (kein Fund, keine Zeile). Bewusst streng über das
    GESAMTE Fenster aggregiert statt pro Ticker/Lauf: einzelne Ticker haben
    legitim keine News, das soll NICHT alarmieren. Kein Fenster-Datenpunkt
    → ``None`` (kein Fund, nicht „Warnung")."""
    try:
        p = path if path is not None else NEWS_COVERAGE_LOG_FILE
        state, info = _read_news_coverage(p)
        if state != "ok":
            return None
        now = now_ts or datetime.now(timezone.utc)
        cutoff = now - timedelta(hours=NEWS_COVERAGE_WARN_WINDOW_HOURS)
        in_window = []
        for r in info["rows"]:
            ts = r.get("ts_utc")
            if not isinstance(ts, str):
                continue
            try:
                dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
            except Exception:
                continue
            if dt >= cutoff:
                in_window.append(r)
        if not in_window:
            return None
        total_with_news = sum(
            (r.get("top10_mit_news") or 0) + (r.get("wl_mit_news") or 0)
            for r in in_window
        )
        if total_with_news == 0:
            return (f"⚠️ News-Abdeckung 0 in allen {len(in_window)} Läufen der letzten "
                    f"{NEWS_COVERAGE_WARN_WINDOW_HOURS} h (Top-10 + Watchlist)")
        return None
    except Exception:  # pragma: no cover — nie den Digest brechen
        return None


# ── Generischer Daten-Abdeckungs-Wächter (Digest, 21.10.2026) ─────────────────
# Folge-Projekt zum News-Coverage-Watchdog: EIN gemeinsames Schema für die 6
# Quellen aus der Inventur (``open_items.json`` "datenquellen-coverage-
# inventur"), die bislang keinen Zähler/Digest/Warnung hatten. Beide Module
# (generate_report.py UND ki_agent.py) rufen ``persist_coverage_row`` für
# ihre jeweils eigenen Quellen auf — EINE gemeinsame ``coverage_history.
# jsonl``-Datei, unterschieden per ``quelle``-Feld. Lese-/Schreibfunktionen
# leben hier (health_check.py), weil beide Module health_check bereits
# importieren (analog ``instrument_provider_call``). Die Akkumulatoren
# selbst (laufzeit-lokale erwartet/erhalten/Fehlertyp-Zähler während EINES
# Runs) leben in den jeweiligen Modulen — hier nur die geteilte
# Persistenz-/Digest-Logik.

def _load_coverage_keys(path) -> set:
    """Fail-soft ``(date, run_phase, quelle, tick_hour)``-Key-Set-Loader für
    Idempotenz — analog ``_load_news_coverage_keys``, aber mit zusätzlichem
    ``quelle``-Schlüsselteil (mehrere Quellen teilen sich dieselbe Datei)
    UND ``tick_hour`` (Befund-B-Fix 22.10.2026 — ``None`` für generate_
    report.py-Zeilen [premarket/postclose], die UTC-Stunde für ki_agent-
    Tick-Zeilen; ``.get("tick_hour")`` liefert fail-soft ``None`` für
    Alt-Zeilen vor diesem Fix, die das Feld noch nicht trugen — ein
    Alt-Eintrag ohne ``tick_hour`` blockiert dadurch höchstens EINEN
    künftigen ``tick_hour=None``-Key, was für ``ki_agent_tick`` ohnehin nie
    vorkommt, siehe ``persist_coverage_row``)."""
    keys: set = set()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if not s:
                    continue
                try:
                    d = json.loads(s)
                except Exception:
                    continue
                if not isinstance(d, dict):
                    continue
                k = (d.get("date"), d.get("run_phase"), d.get("quelle"), d.get("tick_hour"))
                if k[0] is not None and k[2] is not None:
                    keys.add(k)
    except FileNotFoundError:
        pass
    except Exception:
        pass
    return keys


def persist_coverage_row(quelle: str, n_erwartet: int, n_erhalten: int,
                         error_counts: dict | None = None, *,
                         n_mit_daten: int | None = None,
                         report_date_iso: str | None = None,
                         run_phase: str | None = None,
                         now_fn=None, path=None) -> int:
    """Persistiert EINE Abdeckungs-Zeile für ``quelle`` als append-only
    JSONL-Zeile (``coverage_history.jsonl``) — generischer Daten-
    Abdeckungs-Wächter (21.10.2026).

    "Abdeckung" (``n_erhalten``) = hat der Provider-Call geantwortet (kein
    echter Fehler), NICHT ob das Ergebnis inhaltlich nicht-leer war — ein
    Ticker ohne Optionskette/Earnings-Termin/Insider-Käufe ist ein
    LEGITIMES Nicht-Ergebnis, keine Störung. ``n_erhalten`` wird vom
    jeweils aufrufenden Modul bereits so berechnet (erwartet − echte Fehler).

    ``n_mit_daten`` (additiv, Folge-PR 22.10.2026 — Stiller-Leer-Ausfall-
    Lücke): zählt, wie viele der erwarteten Calls tatsächlich NICHT-leere
    Daten lieferten — unabhängig davon, ob eine Leere "legitim" war oder
    ein stiller Schluck-Pfad (Antwort kam, war aber leer, OHNE Exception —
    genau das Muster des 19-Tage-Karten-News-Ausfalls). ``None`` wenn der
    Aufrufer diese Dimension nicht misst (bleibt im JSON als ``null`` —
    Reader behandeln das fail-soft als "unbekannt", NICHT als 0).

    Idempotent über ``(date, run_phase, quelle)`` — ein zweiter Lauf am
    selben Tag/derselben Phase für dieselbe Quelle erzeugt keine
    Duplikat-Zeile. ``n_erwartet == 0`` wird NICHT geschrieben (keine
    Zeile für Quellen, die in diesem Run gar nicht aufgerufen wurden —
    analog dem ``calls > 0``-Gating der bestehenden Provider-Akkumulatoren).

    STILLER-TOTAL-AUSFALL-FIX (22.10.2026, Befund B): ``run_phase=
    "ki_agent_tick"`` ist für JEDEN ki_agent-Tick eines Tages DERSELBE
    konstante String (anders als ``"premarket"``/``"postclose"``, die bei
    generate_report.py pro Tag je genau einmal vorkommen) — die reine
    ``(date, run_phase, quelle)``-Idempotenz hätte deshalb ab dem ZWEITEN
    Tick eines Tages JEDE weitere Zeile als Duplikat erkannt und
    verschluckt (verifiziert: 04:47-Tick schrieb, 10:11/11:55/15:17/19:16
    desselben Tages nicht — alle vier loggen nur den Skip auf INFO-Level,
    unsichtbar im Workflow-Log ohne gezielte Suche). Deshalb trägt der
    Idempotenz-Key für ``run_phase == "ki_agent_tick"`` zusätzlich die
    Tick-Stunde (``tick_hour``, ``now_fn()``-UTC-Stunde) — ein Tick pro
    Stunde ist die reale Taktung (``ki_agent.yml``: ``17 * * * *``), kein
    zweiter Tick innerhalb derselben Stunde ist vorgesehen. Für
    generate_report.py (``premarket``/``postclose``) bleibt ``tick_hour``
    ``None`` — Verhalten dort unverändert (ein Lauf pro Phase pro Tag).
    """
    if not COVERAGE_LOG_ENABLED:
        return 0
    if n_erwartet <= 0:
        return 0
    path = path if path is not None else COVERAGE_LOG_FILE
    now_fn = now_fn or (lambda: datetime.now(timezone.utc))
    t_iso = report_date_iso or trading_date.us_trading_date_iso()
    try:
        _now = now_fn()
        tick_hour = _now.strftime("%H") if run_phase == "ki_agent_tick" else None
        existing_keys = _load_coverage_keys(path)
        key = (t_iso, run_phase, quelle, tick_hour)
        if key in existing_keys:
            log.info("coverage_history: (%s, %s, %s, %s) bereits vorhanden — skip",
                     t_iso, run_phase, quelle, tick_hour)
            return 0
        line = {
            "date":         t_iso,
            "run_phase":    run_phase,
            "quelle":       quelle,
            "tick_hour":    tick_hour,
            "ts_utc":       _now.isoformat(),
            "n_erwartet":   int(n_erwartet),
            "n_erhalten":   int(n_erhalten),
            "n_mit_daten":  int(n_mit_daten) if n_mit_daten is not None else None,
            "error_counts": dict(error_counts or {}),
        }
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n")
        log.info("coverage_history: 1 neue Zeile (%s: %d/%d erhalten, %s mit Daten)",
                 quelle, n_erhalten, n_erwartet, n_mit_daten)
        return 1
    except Exception as exc:   # pragma: no cover — nie den Lauf brechen
        log.warning("coverage_history: Schreiben fehlgeschlagen (%s): %s", quelle, exc)
        return 0


def _read_coverage_rows(path):
    """Fail-soft JSONL-Reader → ``(state, rows)``. NIE Exception."""
    try:
        rows: list = []
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if not s:
                    continue
                try:
                    obj = json.loads(s)
                except (json.JSONDecodeError, ValueError, TypeError):
                    continue
                if isinstance(obj, dict):
                    rows.append(obj)
    except FileNotFoundError:
        return ("absent", None)
    except Exception:
        return ("unparsable", None)
    if not rows:
        return ("empty", None)
    return ("ok", rows)


def coverage_liveness_line(quelle: str, path=None, *, now_ts=None) -> str:
    """Eine Digest-Zeile für EINE Quelle — fail-soft (nie Exception/leer).
    Zeigt den letzten Lauf dieser Quelle (erhalten/erwartet)."""
    try:
        p = path if path is not None else COVERAGE_LOG_FILE
        state, rows = _read_coverage_rows(p)
        if state == "absent":
            return f"📡 Abdeckung {quelle}: sammelt ab dem nächsten Lauf (Datei noch nicht angelegt)"
        if state in ("unparsable", "empty"):
            return f"📡 Abdeckung {quelle}: Datei unlesbar/leer"
        own_rows = [r for r in rows if r.get("quelle") == quelle]
        if not own_rows:
            return f"📡 Abdeckung {quelle}: noch keine Zeile für diese Quelle"
        last = own_rows[-1]
        erw = last.get("n_erwartet") or 0
        erh = last.get("n_erhalten") or 0
        return f"📡 Abdeckung {quelle}: letzter Lauf {erh}/{erw}"
    except Exception:  # pragma: no cover — nie den Digest brechen
        return f"📡 Abdeckung {quelle}: Status nicht ermittelbar"


def coverage_warn_line(quelle: str, path=None, *, now_ts=None) -> str | None:
    """Warnzeile für EINE Quelle, NUR wenn in ALLEN Läufen im
    ``COVERAGE_WARN_WINDOW_HOURS``-Fenster ``n_erhalten == 0`` UND
    ``n_erwartet > 0`` war — sonst ``None`` (kein Fund). Analog
    ``news_coverage_warn_line``."""
    try:
        p = path if path is not None else COVERAGE_LOG_FILE
        state, rows = _read_coverage_rows(p)
        if state != "ok":
            return None
        own_rows = [r for r in rows if r.get("quelle") == quelle]
        if not own_rows:
            return None
        now = now_ts or datetime.now(timezone.utc)
        cutoff = now - timedelta(hours=COVERAGE_WARN_WINDOW_HOURS)
        in_window = []
        for r in own_rows:
            ts = r.get("ts_utc")
            if not isinstance(ts, str):
                continue
            try:
                dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
            except Exception:
                continue
            if dt >= cutoff:
                in_window.append(r)
        if not in_window:
            return None
        rows_with_expected = [r for r in in_window if (r.get("n_erwartet") or 0) > 0]
        if not rows_with_expected:
            return None
        total_erhalten = sum((r.get("n_erhalten") or 0) for r in rows_with_expected)
        if total_erhalten == 0:
            return (f"⚠️ Abdeckung {quelle} 0 in allen {len(rows_with_expected)} Läufen "
                    f"der letzten {COVERAGE_WARN_WINDOW_HOURS} h")
        return None
    except Exception:  # pragma: no cover — nie den Digest brechen
        return None


def coverage_silent_empty_warn_line(quelle: str, path=None, *, now_ts=None) -> str | None:
    """Warnzeile für EINEN stillen Leer-Ausfall — Folge-PR 22.10.2026.

    Anders als ``coverage_warn_line`` (misst ``n_erhalten`` — "hat der Call
    GEANTWORTET, ohne Exception") misst diese Funktion ``n_mit_daten`` —
    "lieferte der Call auch tatsächlich NICHT-leere Daten". Ein Call kann
    erfolgreich antworten (``n_erhalten > 0``) und trotzdem in JEDEM Lauf
    leer bleiben — genau das Muster, das den Karten-News-Ausfall (#593)
    19 Tage unsichtbar ließ.

    Fenster ist QUELLEN-ABHÄNGIG: ``COVERAGE_SILENT_EMPTY_WINDOW_HOURS_
    DENSE`` (24h) für ``options_atm``/``earnings_date`` (mehrere Ticker pro
    Lauf — ein Komplettausfall ist schon nach 1 Tag verdächtig),
    ``COVERAGE_SILENT_EMPTY_WINDOW_HOURS_SPARSE`` (7 Tage) für die übrigen
    4 Quellen (ein einzelner leerer Tag ist dort völlig normal). Eine
    Quelle außerhalb beider Listen liefert ``None`` (keine Bewertung).

    Zeilen OHNE ``n_mit_daten``-Feld (alte Zeilen vor dieser PR, additiv —
    Feld fehlt oder ist ``null``) werden fail-soft aus dem Fenster
    AUSGESCHLOSSEN (nicht als 0 gewertet) — sonst würde ein Bestand aus
    Vor-PR-Zeilen fälschlich als "0 mit Daten" erscheinen. Kein
    Fenster-Datenpunkt mit bekanntem ``n_mit_daten`` → ``None`` (kein Fund).
    """
    try:
        p = path if path is not None else COVERAGE_LOG_FILE
        if quelle in COVERAGE_SILENT_EMPTY_DENSE_QUELLEN:
            window_hours = COVERAGE_SILENT_EMPTY_WINDOW_HOURS_DENSE
        elif quelle in COVERAGE_SILENT_EMPTY_SPARSE_QUELLEN:
            window_hours = COVERAGE_SILENT_EMPTY_WINDOW_HOURS_SPARSE
        else:
            return None
        state, rows = _read_coverage_rows(p)
        if state != "ok":
            return None
        own_rows = [r for r in rows if r.get("quelle") == quelle]
        if not own_rows:
            return None
        now = now_ts or datetime.now(timezone.utc)
        cutoff = now - timedelta(hours=window_hours)
        in_window = []
        for r in own_rows:
            ts = r.get("ts_utc")
            if not isinstance(ts, str):
                continue
            try:
                dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
            except Exception:
                continue
            if dt >= cutoff:
                in_window.append(r)
        # Nur Zeilen mit bekanntem n_mit_daten UND n_erwartet > 0 zählen —
        # alte Zeilen (Feld fehlt/null) werden fail-soft übersprungen.
        rows_known = [
            r for r in in_window
            if (r.get("n_erwartet") or 0) > 0 and r.get("n_mit_daten") is not None
        ]
        if not rows_known:
            return None
        total_mit_daten = sum(int(r.get("n_mit_daten") or 0) for r in rows_known)
        if total_mit_daten == 0:
            window_desc = (f"{window_hours} h" if window_hours < 48
                           else f"{window_hours // 24} Tage")
            return (f"⚠️ {quelle}: in allen {len(rows_known)} Läufen der letzten "
                    f"{window_desc} keine Daten (n_mit_daten = 0 bei n_erwartet > 0)")
        return None
    except Exception:  # pragma: no cover — nie den Digest brechen
        return None


def coverage_overview_line(path=None, *, now_ts=None,
                           quellen: list[str] | None = None,
                           exclude: set | frozenset | None = None) -> str:
    """EINE Übersichtszeile "N von M Quellen unter Baseline". Berücksichtigt
    BEIDE Warnarten (Folge-PR 22.10.2026):
      a) die LETZTE Zeile dieser Quelle hat ``n_erhalten == 0`` UND
         ``n_erwartet > 0`` (Call-Ebene — ``coverage_warn_line``-Logik,
         hier auf die letzte Zeile statt das 24h-Fenster angewandt), ODER
      b) ``coverage_silent_empty_warn_line(q)`` liefert eine Warnung
         (Inhalts-Ebene — stiller Leer-Ausfall trotz erfolgreicher Calls).
    Iteriert über ALLE bekannten Quellen (``COVERAGE_QUELLEN``,
    überschreibbar für Tests), nicht nur über die mit bereits vorhandenen
    Zeilen — eine Quelle, die NIE geschrieben hat, zählt NICHT als "unter
    Baseline" (kein Fund ≠ Ausfall).

    ``exclude`` (Wächter 23.10.2026): Quellen, die als "bekannt tot"
    gelten (``known_dead_coverage_quellen``), zählen weder in N noch in M;
    ihre Anzahl wird als Zusatz "· K bekannt tot (ausgenommen)" angehängt.
    ``None``/leer → Verhalten unverändert."""
    try:
        p = path if path is not None else COVERAGE_LOG_FILE
        quellen = quellen if quellen is not None else COVERAGE_QUELLEN
        excl = set(exclude or ())
        n_excl = len([q for q in quellen if q in excl])
        quellen = [q for q in quellen if q not in excl]
        suffix = f" · {n_excl} bekannt tot (ausgenommen)" if n_excl else ""
        state, rows = _read_coverage_rows(p)
        if state != "ok":
            return f"📡 Abdeckungs-Übersicht: 0 von {len(quellen)} Quellen unter Baseline{suffix}"
        n_under = 0
        for q in quellen:
            own_rows = [r for r in rows if r.get("quelle") == q]
            if not own_rows:
                continue
            last = own_rows[-1]
            call_fail = (last.get("n_erwartet") or 0) > 0 and (last.get("n_erhalten") or 0) == 0
            silent_empty = coverage_silent_empty_warn_line(q, p, now_ts=now_ts) is not None
            if call_fail or silent_empty:
                n_under += 1
        return f"📡 Abdeckungs-Übersicht: {n_under} von {len(quellen)} Quellen unter Baseline{suffix}"
    except Exception:  # pragma: no cover — nie den Digest brechen
        return "📡 Abdeckungs-Übersicht: Status nicht ermittelbar"


# ── Bekannt tote Quellen (Wächter, Easy-Entscheid 23.10.2026) ────────────────
# reddit_mentions (Reddit-403), openinsider (ConnectionError), fda_calendar
# (Anti-Bot) sind seit mind. 27.07.2026 tot und bewusst NICHT repariert
# (KI-Freeze). Der Digest soll sie nicht täglich als ⚠️ melden — ABER nur,
# solange das zugeordnete open_item offen/beobachtet ist (fehlt das Item,
# ist es erledigt oder ist open_items.json unlesbar → normale ⚠️-Meldung,
# fail-safe: lieber zu viel melden als verschlucken). Liefert eine dieser
# Quellen wieder Daten, gilt sie NICHT mehr als tot (normale Zeilen) und
# der Digest meldet das zusätzlich als Neuigkeit (coverage_recovered_line).
# REIN ANZEIGE im Digest-Body — kein Einfluss auf Push-Klasse, Score,
# Filter, Push oder Exit.
COVERAGE_KNOWN_DEAD_QUELLEN: dict[str, str] = {
    "reddit_mentions": "bekannt-tote-quellen-digest",
    "openinsider":     "bekannt-tote-quellen-digest",
    "fda_calendar":    "bekannt-tote-quellen-digest",
}


def _coverage_has_data_recently(quelle: str, rows: list, now_ts=None) -> bool:
    """True, wenn im ``COVERAGE_WARN_WINDOW_HOURS``-Fenster mind. eine Zeile
    dieser Quelle tatsächlich Daten lieferte (``n_mit_daten > 0``; bei
    Alt-Zeilen ohne das Feld ersatzweise ``n_erhalten > 0``)."""
    now = now_ts or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=COVERAGE_WARN_WINDOW_HOURS)
    for r in rows:
        if r.get("quelle") != quelle:
            continue
        ts = r.get("ts_utc")
        if not isinstance(ts, str):
            continue
        try:
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        if dt < cutoff:
            continue
        nmd = r.get("n_mit_daten")
        try:
            if nmd is not None:
                if int(nmd) > 0:
                    return True
            elif int(r.get("n_erhalten") or 0) > 0:
                return True
        except (TypeError, ValueError):
            continue
    return False


def known_dead_coverage_quellen(open_items_path=None, coverage_path=None, *,
                                now_ts=None) -> dict[str, str]:
    """``{quelle: open_item_id}`` der Quellen, die der Digest als "bekannt
    tot" kennzeichnen darf: zugeordnetes open_item existiert mit Status
    offen/beobachtet UND die Quelle lieferte im 24h-Fenster KEINE Daten.
    Fail-soft: jeder Fehler → ``{}`` (= normale ⚠️-Meldungen)."""
    try:
        items = _load_open_items(open_items_path if open_items_path is not None
                                 else OPEN_ITEMS_FILE)
        if not items:
            return {}
        active = {it.get("id") for it in items
                  if it.get("status") in _OPEN_ITEMS_ACTIVE_STATUSES}
        state, rows = _read_coverage_rows(coverage_path if coverage_path is not None
                                          else COVERAGE_LOG_FILE)
        rows = rows if state == "ok" else []
        out: dict[str, str] = {}
        for q, item_id in COVERAGE_KNOWN_DEAD_QUELLEN.items():
            if item_id in active and not _coverage_has_data_recently(q, rows, now_ts):
                out[q] = item_id
        return out
    except Exception:  # pragma: no cover — nie den Digest brechen
        return {}


def coverage_known_dead_line(quelle: str, item_id: str) -> str:
    """Ersatz-Zeile für eine bekannt tote Quelle (statt Liveness + ⚠️)."""
    return f"ℹ️ {quelle}: bekannt tot (siehe open_items: {item_id})"


def coverage_recovered_line(quelle: str, open_items_path=None, coverage_path=None,
                            *, now_ts=None) -> str | None:
    """Neuigkeits-Zeile, wenn eine als bekannt tot geführte Quelle (Item
    offen/beobachtet) im 24h-Fenster wieder Daten lieferte — sonst ``None``."""
    try:
        item_id = COVERAGE_KNOWN_DEAD_QUELLEN.get(quelle)
        if not item_id:
            return None
        items = _load_open_items(open_items_path if open_items_path is not None
                                 else OPEN_ITEMS_FILE) or []
        if not any(it.get("id") == item_id
                   and it.get("status") in _OPEN_ITEMS_ACTIVE_STATUSES for it in items):
            return None
        state, rows = _read_coverage_rows(coverage_path if coverage_path is not None
                                          else COVERAGE_LOG_FILE)
        if state != "ok" or not _coverage_has_data_recently(quelle, rows, now_ts):
            return None
        return (f"🆕 {quelle} liefert wieder Daten (als tot geführt, "
                f"open_items: {item_id}) — prüfen")
    except Exception:  # pragma: no cover — nie den Digest brechen
        return None


# ── ftd_history-Liveness (Digest, 11.08.2026) ─────────────────────────────────
# ANDERS als options_oi: FTD schreibt nur NEUE Punkte, wenn SEC ein neues
# Halbmonats-File veröffentlicht (~2×/Monat). „Punkte wachsen nicht" ist also der
# NORMALFALL zwischen SEC-Releases, NICHT „kaputt". Die Frische kommt deshalb aus
# dem HEARTBEAT ``last_run`` im Sidecar ``ftd_history_state.json`` (der Sammler
# schreibt ihn bei JEDEM postclose-Lauf), NICHT aus dem neuesten Punkt-Datum. So
# trennt sich „läuft, kein neues File" (normal) sauber von „Sammler tot/überfällig".
FTD_HISTORY_FILE = config.FTD_HISTORY_FILE
FTD_HISTORY_STATE_FILE = config.FTD_HISTORY_STATE_FILE
# 108 h (4,5 Tage): FTD läuft postclose NUR 1×/Werktag (inst_ownership läuft 2×/Tag
# → dort reichen 90 h). Bei 1×/Tag ist der normale Wochenend-/Feiertags-Abstand am
# Digest-Morgen größer: Fr-postclose → Di-08:47-Digest (Feiertags-Montag) ≈ 83 h,
# knapp unter 90 → Fehlalarm-Risiko. 108 h gibt Marge über den Feiertags-Fall und
# flaggt trotzdem einen echt toten Sammler binnen ~2 verpasster Handelstage.
_FTD_FRESH_HOURS = 108


def _read_ftd_history(path):
    """Fail-soft Reader → ``(state, info)``. ``state`` ∈ absent/unparsable/empty/ok.
    ``info`` bei ok: ``(n_tickers, n_points, newest_first_available, newest_file)``.
    Schema: ``{ticker: [{settlement_date, first_available, fails, price, source_file}]}``."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return ("absent", None)
    except (json.JSONDecodeError, OSError, UnicodeDecodeError, ValueError):
        return ("unparsable", None)
    if not isinstance(data, dict):
        return ("unparsable", None)
    if not data:
        return ("empty", None)
    n_tickers = 0
    n_points = 0
    newest_avail = None
    newest_file = None
    for series in data.values():
        if not isinstance(series, list):
            continue
        n_tickers += 1
        for p in series:
            if not isinstance(p, dict):
                continue
            n_points += 1
            fa = p.get("first_available")
            if isinstance(fa, str) and (newest_avail is None or fa > newest_avail):
                newest_avail = fa
                newest_file = p.get("source_file")
    if n_points == 0:
        return ("empty", None)
    return ("ok", (n_tickers, n_points, newest_avail, newest_file))


def _read_ftd_state(path):
    """Fail-soft State-Reader → dict (ok), ``None`` (absent) oder
    ``"__unparsable__"`` (Datei da, kaputt)."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return None
    except (json.JSONDecodeError, OSError, UnicodeDecodeError, ValueError):
        return "__unparsable__"
    return data if isinstance(data, dict) else "__unparsable__"


def ftd_liveness_line(hist_path=None, state_path=None, *, now_ts=None) -> str:
    """Eine Zeile LIVENESS für den Digest — fail-soft (nie Exception/leer).

    Drei Zustände klar getrennt, Frische aus dem Heartbeat ``last_run``:
      a) **läuft** — Heartbeat frisch + gesunder ``last_result`` → „läuft (…) · …".
      b) **noch nie gesammelt** — kein State UND keine/leere Datei → „sammelt ab
         dem nächsten postclose".
      c) **kaputt** — State/Datei unlesbar, ODER Heartbeat überfällig, ODER
         ``last_result`` = fetch/parse-Fail („läuft, aber Quelle kaputt")."""
    try:
        hp = hist_path if hist_path is not None else FTD_HISTORY_FILE
        sp = state_path if state_path is not None else FTD_HISTORY_STATE_FILE
        state = _read_ftd_state(sp)
        hstate, hinfo = _read_ftd_history(hp)

        # b) noch nie: weder Heartbeat noch Daten.
        if state is None and hstate in ("absent", "empty"):
            return "📉 FTD: sammelt ab dem nächsten postclose (noch kein Lauf)"
        # c) kaputte Dateien.
        if state == "__unparsable__":
            return "📉 FTD: State-Datei unlesbar/kaputt"
        if hstate == "unparsable":
            return "📉 FTD: Datei unlesbar/kaputt"
        # c) Heartbeat überfällig (Sammler tot).
        last_run = (state or {}).get("last_run")
        last_result = (state or {}).get("last_result") or "?"
        age = _inst_own_run_age_hours(last_run, now_ts)   # generischer ISO-Age-Helper
        if age is None or age > _FTD_FRESH_HOURS:
            return (f"📉 FTD: Sammler-Lauf überfällig "
                    f"(letzter Lauf {last_run or '—'}, >{_FTD_FRESH_HOURS}h)")
        # c) Sammler läuft, aber die Quelle ist kaputt.
        if last_result.startswith("fetch_failed") or last_result.startswith("parse_failed"):
            return f"📉 FTD: läuft, aber Quelle kaputt ({last_result})"
        # a) läuft — Daten-Aktualität aus der Datei.
        if hstate != "ok":
            return f"📉 FTD: läuft ({last_result}) · noch keine Daten gesammelt"
        n_t, n_p, newest_avail, newest_file = hinfo
        return (f"📉 FTD: läuft ({last_result}) · neuestes File {newest_file} · "
                f"{n_t} Ticker · {n_p} Punkte · zuletzt verfügbar {newest_avail}")
    except Exception:  # pragma: no cover — nie den Digest brechen
        return "📉 FTD: Status nicht ermittelbar"


# ── reg_sho_history-Liveness (Digest, 11.08.2026) ─────────────────────────────
# Wie FTD heartbeat-basiert (Sidecar-State ``last_run`` + Quell-Health), aber
# reg_sho schreibt TÄGLICH einen Punkt je Ticker (dicht). Die Zeile surfaced auch
# die BÖRSEN-LÜCKE: „K geprüft / M none" macht sichtbar, wenn viele Ticker
# mangels abgedeckter Börse (NYSE!) ungeprüft bleiben.
REG_SHO_HISTORY_FILE = config.REG_SHO_HISTORY_FILE
REG_SHO_HISTORY_STATE_FILE = config.REG_SHO_HISTORY_STATE_FILE
_REG_SHO_FRESH_HOURS = 108   # 1×/Werktag wie FTD (Feiertags-Marge, siehe _FTD_FRESH_HOURS)


def _read_reg_sho_history(path):
    """Fail-soft → ``(state, info)``. ``state`` ∈ absent/unparsable/empty/ok.
    ``info`` bei ok: ``(n_tickers, n_points, newest_date)``."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return ("absent", None)
    except (json.JSONDecodeError, OSError, UnicodeDecodeError, ValueError):
        return ("unparsable", None)
    if not isinstance(data, dict):
        return ("unparsable", None)
    if not data:
        return ("empty", None)
    n_tickers = 0
    n_points = 0
    newest = None
    for series in data.values():
        if not isinstance(series, list):
            continue
        n_tickers += 1
        for p in series:
            if not isinstance(p, dict):
                continue
            n_points += 1
            dt = p.get("date")
            if isinstance(dt, str) and (newest is None or dt > newest):
                newest = dt
    if n_points == 0:
        return ("empty", None)
    return ("ok", (n_tickers, n_points, newest))


def reg_sho_liveness_line(hist_path=None, state_path=None, *, now_ts=None) -> str:
    """Eine Zeile LIVENESS für den Digest — fail-soft (nie Exception/leer).

    Drei Zustände (Frische aus Heartbeat ``last_run``):
      a) **läuft** — frischer Heartbeat + Nasdaq-Quelle ok → „läuft · nasdaq=… …".
      b) **noch nie gesammelt** — kein State + keine Daten → „sammelt ab dem
         nächsten postclose".
      c) **kaputt** — State/Datei unlesbar, Heartbeat überfällig, oder Nasdaq-
         Quelle tot.
    Die „K geprüft / M none"-Zahlen machen die Börsen-Lücke sichtbar."""
    try:
        hp = hist_path if hist_path is not None else REG_SHO_HISTORY_FILE
        sp = state_path if state_path is not None else REG_SHO_HISTORY_STATE_FILE
        state = _read_ftd_state(sp)                    # gleiches fail-soft State-Read
        hstate, hinfo = _read_reg_sho_history(hp)

        if state is None and hstate in ("absent", "empty"):
            return "📋 Reg-SHO: sammelt ab dem nächsten postclose (noch kein Lauf)"
        if state == "__unparsable__":
            return "📋 Reg-SHO: State-Datei unlesbar/kaputt"
        if hstate == "unparsable":
            return "📋 Reg-SHO: Datei unlesbar/kaputt"
        last_run = (state or {}).get("last_run")
        nasdaq_res = (state or {}).get("nasdaq_result") or "?"
        nyse_res = (state or {}).get("nyse_result") or "?"
        checked = (state or {}).get("last_checked")
        none_n = (state or {}).get("last_none")
        age = _inst_own_run_age_hours(last_run, now_ts)
        if age is None or age > _REG_SHO_FRESH_HOURS:
            return (f"📋 Reg-SHO: Sammler-Lauf überfällig "
                    f"(letzter Lauf {last_run or '—'}, >{_REG_SHO_FRESH_HOURS}h)")
        if str(nasdaq_res).startswith("fetch_failed") or str(nasdaq_res).startswith("empty"):
            return f"📋 Reg-SHO: läuft, aber Nasdaq-Quelle kaputt ({nasdaq_res})"
        cov = f"{checked} geprüft / {none_n} none" if checked is not None else "?"
        n_p = hinfo[1] if hstate == "ok" else 0
        return (f"📋 Reg-SHO: läuft · nasdaq={nasdaq_res} nyse={nyse_res} · "
                f"heute {cov} · {n_p} Punkte")
    except Exception:  # pragma: no cover — nie den Digest brechen
        return "📋 Reg-SHO: Status nicht ermittelbar"


def _diagnose_block_for(fail: dict) -> str | None:
    """Signal-spezifischer READ-ONLY-Kontextblock für EIN crit-Fail-Dict.

    State-Fail: ``{"id": "S<n>", "detail": ...}``.
    Provider-Fail: ``{"provider": ..., "tier": ..., "reason": ...}``.
    Unbekannte State-ID → generischer Block (nennt Signal + Werte, bleibt
    READ-ONLY). Rückgabe ``None`` nur bei unbrauchbarem Input. Pure, fail-soft.
    """
    if not isinstance(fail, dict):
        return None
    # Provider-Fail (kein "id", aber "provider").
    if "provider" in fail and "id" not in fail:
        return _DIAGNOSE_PROVIDER_BLOCK.format(
            prov=fail.get("provider", "?"),
            tier=fail.get("tier", "?"),
            d=(fail.get("reason") or "—"),
        )
    sig = fail.get("id")
    if not sig:
        return None
    tmpl = _DIAGNOSE_SIGNAL_BLOCKS.get(sig)
    detail = fail.get("detail") or "—"
    if tmpl is not None:
        return tmpl.format(d=detail)
    return _DIAGNOSE_GENERIC_BLOCK.format(id=sig, d=detail)


def build_diagnose_prompt(crit_fails: list[dict], *, digest_date: str) -> str | None:
    """Baut EINEN kombinierten, kopierbaren READ-ONLY-Diagnose-Prompt für die
    crit-Signale eines Laufs (mehrere crits → ein Prompt, der alle nennt).

    Gemeinsames Skelett (Projekt-Kennzeile + Vorsicht/READ-ONLY-Kopf, Fuß
    „melden statt fixen") + je Signal ein spezifischer Kontext-/Frage-Block mit
    den KONKRETEN Lauf-Werten. NIEMALS ein Bau-Prompt.

    Pure, fail-soft: keine crit / kein brauchbarer Block → ``None`` (Caller
    hängt dann nichts an, der crit-Push geht unverändert raus).
    """
    if not crit_fails:
        return None
    blocks = []
    for f in crit_fails:
        try:
            b = _diagnose_block_for(f)
        except Exception:
            b = None
        if b:
            blocks.append(b)
    if not blocks:
        return None
    n = len(blocks)
    head = (
        f"{_DIAGNOSE_PROMPT_HEADER}\n\n"
        f"Der Health-Check-Digest {digest_date} meldet {n} crit-Signal(e). "
        f"Diagnostiziere die Ursache je Signal:"
    )
    return "\n\n".join([head, *blocks, _DIAGNOSE_PROMPT_FOOTER])


# ── Position-ohne-Watchlist-Wächter (Digest-Zeile, 31.10.2026) ────────────────
# Geister-Positionen-Bug-Klasse (siehe open_items.json
# "geister-positionen-ionq-pdyn"): eine Position bleibt im Positions-Gist
# stehen, obwohl der Ticker längst von der persönlichen Watchlist verschwunden
# ist — bisher KEIN automatischer Wächter, nur Zufallsfund. Dieser Block
# gleicht täglich `app_data.json["positions"]` gegen `watchlist_personal.json`
# ab und meldet Positionen, die seit > 1 Handelstag ohne Watchlist-Eintrag
# sind — rein anzeigend/warnend, KEINE automatische Löschung.
#
# "Unbekannt ≠ ok" (Auftrags-Vorgabe): ist `watchlist_personal.json` nicht
# lesbar (fehlt/kaputt), wird das NICHT als "keine Geister gefunden"
# interpretiert — stattdessen eine eigene Warn-Zeile, State bleibt
# unangetastet (wir wissen nichts Verlässliches, also wird nichts fortge-
# schrieben, das später fälschlich als "schon lange bekannt" gilt).
#
# Grace-Periode: der erste Tag, an dem ein Ticker ohne Watchlist-Eintrag
# auffällt, wird nur im State vermerkt (Start der Uhr) — noch KEINE Zeile.
# Das verhindert Alarm bei einer legitimen Aktion desselben Tages (Ticker
# wird bewusst von der Watchlist genommen, weil die Position jetzt läuft).
# Erst ab > 1 Handelstag seit dem Erstbefund feuert die Warnung.
#
# ID-Namensraum (Guardian-Finding, vor Ready eingearbeitet): ``id="WL1"``
# ist BEWUSST KEIN Mitglied der offiziellen S1–S14-State-Invariants-Serie
# (``docs/health_check_spec.md``) — dieser Checker läuft NICHT über
# ``evaluate_state_invariants()``/``run_and_record()`` und wird NICHT von
# ``aggregate_state_fails()``' Recency-Gating erfasst (siehe Modul-
# Kommentar bei ``position_watchlist_watchdog_lines`` unten). Ein
# ``S``-Präfix hätte fälschlich Mitgliedschaft in der S-Serie suggeriert.
POSITION_WATCHLIST_STATE_FILE = "position_watchlist_state.json"
WATCHLIST_PERSONAL_FILE_FOR_WATCHDOG = "watchlist_personal.json"
_WL_WATCHDOG_TICKER_RE = re.compile(r"^[A-Z0-9.]{1,12}$")


def _read_watchlist_tickers_for_watchdog(path: str | None = None) -> set[str] | None:
    """Liest Ticker aus ``watchlist_personal.json``. Liefert ``None`` NUR bei
    fehlender/kaputter Datei oder falschem Typ ("Unbekannt") — eine
    tatsächlich leere, aber valide Liste liefert ein leeres (nicht-None)
    Set ("ok, aktuell nichts auf der Watchlist"). Diese Unterscheidung ist
    der ganze Zweck dieser Funktion (Auftrags-Vorgabe "Unbekannt ≠ ok") —
    ``generate_report._load_personal_watchlist`` kann dafür NICHT
    wiederverwendet werden, weil sie beide Fälle auf ``[]`` kollabiert."""
    p = path if path is not None else WATCHLIST_PERSONAL_FILE_FOR_WATCHDOG
    try:
        with open(p, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None
    if not isinstance(raw, list):
        return None
    out: set[str] = set()
    for item in raw:
        if isinstance(item, str):
            t = item.strip().upper()
            if t and _WL_WATCHDOG_TICKER_RE.match(t):
                out.add(t)
    return out


def _read_position_watchlist_state(path: str | None = None) -> dict:
    """Fail-soft Read, analog ``_load_digest_state``-Pattern. ``{}`` bei
    fehlender/kaputter Datei — eine verlorene Uhr startet die Grace-
    Periode lediglich neu (self-healing, nie ein falscher Alarm rückwärts)."""
    p = path if path is not None else POSITION_WATCHLIST_STATE_FILE
    try:
        with open(p, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_position_watchlist_state(state: dict, path: str | None = None) -> None:
    """Atomarer Write (tmp + os.replace, Haus-Muster). Fail-soft — ein
    Schreibfehler darf den Digest nie crashen lassen."""
    p = path if path is not None else POSITION_WATCHLIST_STATE_FILE
    tmp = f"{p}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, p)
    except OSError as exc:
        log.warning("position_watchlist_watchdog: Schreibfehler — "
                    "übersprungen: %s", exc)
        try:
            os.remove(tmp)
        except OSError:
            pass


def check_position_watchlist_staleness(
    positions: dict | None,
    watchlist_tickers: set[str] | None,
    state: dict | None,
    now_utc: datetime | None = None,
) -> tuple[list[dict], dict]:
    """PURE (kein I/O). Vergleicht ``positions`` (Ticker → Payload, aus
    ``app_data.json["positions"]``) gegen ``watchlist_tickers``
    (``None`` = Watchlist nicht lesbar — "Unbekannt").

    Returnt ``(fails, new_state)``:
      - ``watchlist_tickers is None`` → EIN Fail mit ``detail`` zum
        Unbekannt-Zustand, ``state`` wird UNVERÄNDERT zurückgegeben
        (keine Uhr darf auf Basis einer nicht gelesenen Watchlist starten
        oder weiterlaufen).
      - sonst: pro Position ohne Watchlist-Eintrag wird die Grace-Periode
        (Mo–Fr-Handelstage seit Erstbefund, Feiertage vereinfacht
        ignoriert — analog ``_s10_trading_days_elapsed`` /
        ``_last_phase_run_age_workdays``, an Handelstag-Zählungen in
        diesem Modul etabliertes Muster) geprüft; > 1 Handelstag → Fail.
        Tickers, die (wieder) auf der Watchlist stehen oder gar keine
        Position mehr sind, werden aus dem State entfernt (Pruning).

    ``id="WL1"``, ``severity="warn"`` — rein anzeigend, NIE blockierend,
    keine automatische Löschung.
    """
    now_utc = now_utc or datetime.now(timezone.utc)
    today = now_utc.date()
    pos = {t: p for t, p in (positions or {}).items() if isinstance(p, dict)}
    new_state = dict(state or {})

    if watchlist_tickers is None:
        return (
            [{
                "id": "WL1", "severity": "warn",
                "detail": ("Watchlist (watchlist_personal.json) nicht lesbar "
                           "— Positions-Watchlist-Abgleich nicht möglich "
                           "(Unbekannt ≠ ok)"),
            }],
            dict(state or {}),
        )

    # Pruning: Ticker ohne (noch) offene Position raus aus dem State.
    for t in list(new_state.keys()):
        if t not in pos:
            del new_state[t]

    fails: list[dict] = []
    for ticker in sorted(pos):
        if ticker in watchlist_tickers:
            new_state.pop(ticker, None)
            continue
        first_seen_iso = new_state.get(ticker)
        first_seen: date | None = None
        if isinstance(first_seen_iso, str):
            try:
                first_seen = date.fromisoformat(first_seen_iso)
            except ValueError:
                first_seen = None
        if first_seen is None:
            # Erstbefund heute — Uhr starten, noch KEIN Fail (Grace-Tag 0).
            new_state[ticker] = today.isoformat()
            continue
        n_workdays = 0
        d = first_seen
        while d < today:
            d += timedelta(days=1)
            if d.weekday() < 5:
                n_workdays += 1
        if n_workdays > 1:
            fails.append({
                "id": "WL1", "severity": "warn",
                "detail": (f"Position {ticker} ohne Watchlist-Eintrag seit "
                           f"{n_workdays} Handelstagen (Erstbefund "
                           f"{first_seen_iso})"),
            })
    return fails, new_state


def position_watchlist_watchdog_lines(
    now_ts: datetime | None = None,
    *,
    app_data_path: str | None = None,
    watchlist_path: str | None = None,
    state_path: str | None = None,
    write_state: bool = True,
) -> list[str]:
    """I/O-Wrapper (fail-soft, nie Exception) für den Digest-Aufruf:
    liest ``app_data.json["positions"]`` + ``watchlist_personal.json`` +
    den persistierten State, ruft ``check_position_watchlist_staleness``
    (pure) und schreibt den aktualisierten State zurück. Returnt eine
    Zeilen-Liste für den Digest-Body (leer bei 0 Fails — kein
    "alles ok"-Dauer-Rauschen, analog ``due_items_lines``).

    Schreibt den State NICHT zurück im Unbekannt-Fall (watchlist nicht
    lesbar) — ``check_position_watchlist_staleness`` liefert dafür
    bereits den unveränderten State."""
    try:
        now_ts = now_ts or datetime.now(timezone.utc)
        try:
            with open(app_data_path or "app_data.json", "r", encoding="utf-8") as fh:
                app_data = json.load(fh) or {}
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            app_data = {}
        positions = app_data.get("positions") if isinstance(app_data, dict) else None
        watchlist_tickers = _read_watchlist_tickers_for_watchdog(watchlist_path)
        state = _read_position_watchlist_state(state_path)
        fails, new_state = check_position_watchlist_staleness(
            positions, watchlist_tickers, state, now_ts)
        if write_state and new_state != state:
            _write_position_watchlist_state(new_state, state_path)
        if not fails:
            return []
        return [f"👁 {f['detail']}" for f in fails]
    except Exception as exc:  # pragma: no cover — Digest darf nie crashen
        log.warning("position_watchlist_watchdog_lines unerwartet: %r", exc)
        return []


# ── OK-Digest: aktive warns sichtbar (07.11.2026) ────────────────────────────
# In der OK-Klasse (kein crit, < 3 warn) erscheint jede aktive warn als eigene
# Zeile. Detail je Zeile gekappt; passt der Body nicht mehr unter
# DIGEST_BODY_SAFE_BYTES, werden warn-Zeilen von hinten durch EINE
# Sammelzeile „+N weitere warn“ ersetzt (die erste bleibt immer stehen).
_OK_WARN_DETAIL_MAX = 240


def _ok_digest_warn_lines(active_state: list[dict],
                          provider_fails: list[dict]) -> list[str]:
    """Je aktive warn (State + Provider) eine Zeile ``🟡 <id>: <detail>``."""
    def _cut(txt: str) -> str:
        txt = str(txt or "").replace("\n", " ").strip()
        if len(txt) > _OK_WARN_DETAIL_MAX:
            txt = txt[:_OK_WARN_DETAIL_MAX - 1].rstrip() + "…"
        return txt
    out: list[str] = []
    for f in active_state:
        if f.get("severity") == "warn":
            out.append(f"🟡 {f.get('id', '?')}: {_cut(f.get('detail', ''))}")
    for f in provider_fails:
        if f.get("severity") == "warn":
            out.append(f"🟡 {f.get('provider', '?')} (Tier {f.get('tier', '?')}): "
                       f"{_cut(f.get('reason', ''))}")
    return out


def _fit_ok_warn_lines(body_lines: list[str], pos: int, n_warn: int) -> list[str]:
    """Kürzt die warn-Zeilen (ab ``pos``, Anzahl ``n_warn``), bis der Body
    ≤ ``DIGEST_BODY_SAFE_BYTES`` ist. Die erste warn-Zeile bleibt immer."""
    def _size(lines):
        return len("\n".join(lines).encode("utf-8"))
    if n_warn <= 0 or _size(body_lines) <= DIGEST_BODY_SAFE_BYTES:
        return body_lines
    head, warns, tail = (body_lines[:pos], body_lines[pos:pos + n_warn],
                         body_lines[pos + n_warn:])
    keep = len(warns)
    while keep > 1:
        keep -= 1
        cand = head + warns[:keep] + [f"🟡 +{len(warns) - keep} weitere warn "
                                      f"(Details: health_check_log.jsonl)"] + tail
        if _size(cand) <= DIGEST_BODY_SAFE_BYTES:
            return cand
    return head + warns[:1] + ([f"🟡 +{len(warns) - 1} weitere warn "
                                f"(Details: health_check_log.jsonl)"]
                               if len(warns) > 1 else []) + tail


# ── Push-Kurzfassung + vollständiger Digest als Datei (17.11.2026) ───────────
# Befund 16.11.2026: der Montags-Digest (Wochenblock) war 6189 Bytes lang; ntfy
# machte daraus den Anhang „attachment.txt“, der nach 3 h verfallen war — Easy
# konnte ihn nicht mehr lesen. Seitdem: die Push-Nachricht ist IMMER reiner
# Text unter DIGEST_PUSH_MAX_BYTES (in Bytes gezählt, UTF-8); der vollständige
# Digest liegt als Datei im Repo (health_check_digests/JJJJ-MM-TT.txt) und ist
# über einen festen raw-Link ohne Anmeldung lesbar (öffentliches Repo; die
# Datei wird nie überschrieben außer durch einen zweiten Lauf am selben Tag).
NTFY_MESSAGE_LIMIT_BYTES = 4096          # ntfy.sh message-size-limit (Doku)
DIGEST_PUSH_MARGIN_BYTES = 596           # Abstand zur Grenze
DIGEST_PUSH_MAX_BYTES = NTFY_MESSAGE_LIMIT_BYTES - DIGEST_PUSH_MARGIN_BYTES  # 3500
DIGEST_ARCHIVE_DIR = "health_check_digests"
DIGEST_ARCHIVE_URL_BASE = ("https://raw.githubusercontent.com/easywebb911/"
                           "Aktien-Update/main/health_check_digests")
_DIGEST_LINK_PREFIX = "vollständiger Digest: "
_DIGEST_LINE_CUT_SUFFIX = " … (vollständig im Link)"


def _nbytes(text: str) -> int:
    return len(text.encode("utf-8"))


def _cut_bytes(text: str, max_bytes: int) -> str:
    """Kürzt ``text`` auf höchstens ``max_bytes`` UTF-8-Bytes, nie mitten in
    einem Mehrbyte-Zeichen."""
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text
    return raw[:max(0, max_bytes)].decode("utf-8", "ignore")


def digest_archive_url(digest_date: str) -> str:
    return f"{DIGEST_ARCHIVE_URL_BASE}/{digest_date}.txt"


def digest_link_line(digest_date: str, published: bool | None) -> str:
    """Letzte Zeile der Kurzfassung. Nur wenn die Datei nachweislich nach main
    gepusht wurde (``published is True``) steht der Link da — sonst ein
    Hinweis statt eines toten Links."""
    if published is True:
        return _DIGEST_LINK_PREFIX + digest_archive_url(digest_date)
    why = "Ablage fehlgeschlagen" if published is False else "Lauf ohne Ablage"
    return (_DIGEST_LINK_PREFIX + f"nicht abgelegt ({why}) — "
            "Volltext im Log des Digest-Laufs")


def digest_alarm_lines(state_fails: list[dict], provider_fails: list[dict],
                       extra_warn_lines: list[str] | None = None) -> list[str]:
    """Alle aktiven crit- und warn-Zeilen VOLLSTÄNDIG, feste Reihenfolge:
    crit State · crit Provider · warn State · warn Provider · weitere
    Warnzeilen (Abdeckung, Watchdog) in Eingabe-Reihenfolge. Erholte
    State-Fails sind kein Alarm (stehen im vollständigen Digest)."""
    def _flat(txt) -> str:
        return " ".join(str(txt or "").split())
    active = [f for f in state_fails if not f.get("recovered")]
    out: list[str] = []
    for sev, mark in (("crit", "🔴"), ("warn", "🟡")):
        for f in active:
            if f.get("severity") == sev:
                tail = (f" ({f['count']}× im 24h-Fenster)"
                        if f.get("count", 1) > 1 else "")
                out.append(f"{mark} {f.get('id', '?')}: {_flat(f.get('detail'))}{tail}")
        for f in provider_fails:
            if f.get("severity") == sev:
                tail = (f" ({f['consecutive']} Runs in Folge)"
                        if f.get("consecutive", 0) > 1 else "")
                out.append(f"{mark} {f.get('provider', '?')} (Tier {f.get('tier', '?')}): "
                           f"{_flat(f.get('reason'))}{tail}")
    for line in extra_warn_lines or []:
        if line:
            out.append(_flat(line))
    return out


def compose_digest_push(head_lines: list[str], alarm_lines: list[str],
                        counter_lines: list[str], link_line: str, *,
                        prompt_tail: str | None = None,
                        max_bytes: int = DIGEST_PUSH_MAX_BYTES) -> str:
    """Kurzfassung für ntfy — pure, deterministisch, immer ≤ ``max_bytes``.

    Rangfolge: Status (``head_lines``) · alle Alarme vollständig · Zähler ·
    (bei crit) Diagnose-Prompt · Link als letzte Zeile. Passen nicht alle
    Alarme hinein, steht „… und N weitere Alarme, siehe Link“ da — nie
    stilles Kürzen. Ein einzelner Alarm, der allein nicht passt, wird
    sichtbar mit „… (vollständig im Link)“ gekürzt. Zähler, die nicht mehr
    passen, entfallen (stehen im vollständigen Digest)."""
    head = [str(h) for h in head_lines if h is not None]
    alarms = [str(a) for a in alarm_lines if a]

    def _size(lines: list[str]) -> int:
        return _nbytes("\n".join(lines))

    def _more(n: int) -> str:
        return f"… und {n} weitere Alarme, siehe Link"

    lines = list(head)
    if _size(lines + alarms + [link_line]) <= max_bytes:
        lines += alarms
    else:
        k = len(alarms)
        while k > 0 and _size(lines + alarms[:k] + [_more(len(alarms) - k), link_line]) > max_bytes:
            k -= 1
        if k > 0:
            lines += alarms[:k] + [_more(len(alarms) - k)]
        elif alarms:
            rest = len(alarms) - 1
            fixed = lines + ([_more(rest)] if rest else []) + [link_line]
            room = max_bytes - _size(fixed) - 1 - _nbytes(_DIGEST_LINE_CUT_SUFFIX)
            first = _cut_bytes(alarms[0], room) + _DIGEST_LINE_CUT_SUFFIX
            lines += [first] + ([_more(rest)] if rest else [])
    for c in counter_lines:
        if c and _size(lines + [str(c), link_line]) <= max_bytes:
            lines.append(str(c))
        elif c:
            break
    if prompt_tail:
        cand = lines + ["", prompt_tail.strip()]
        if _size(cand + [link_line]) <= max_bytes:
            lines = cand
        else:
            note = "Diagnose-Prompt: im vollständigen Digest"
            if _size(lines + [note, link_line]) <= max_bytes:
                lines.append(note)
    lines.append(link_line)
    text = "\n".join(lines)
    if _nbytes(text) > max_bytes:  # letzte Sicherung (z. B. überlanger Kopf)
        note = f"… {len(alarms)} Alarme, siehe Link" if alarms else ""
        tail = ([note] if note else []) + [link_line]
        room = max_bytes - _nbytes("\n".join(tail)) - 1
        text = _cut_bytes("\n".join(head), room) + "\n" + "\n".join(tail)
    return text


def mask_tickers(text: str, tickers) -> str:
    """Ersetzt die übergebenen Ticker (ganze Wörter) durch „[Position]“ —
    für den öffentlich abgelegten Volltext und das Workflow-Log (Positionen
    sind privat). Fail-soft: unbrauchbare Einträge werden übersprungen."""
    import re as _re
    out = text
    for t in sorted({str(x).strip().upper() for x in tickers or [] if str(x).strip()},
                    key=len, reverse=True):
        if not _re.fullmatch(r"[A-Z0-9.\-]{1,12}", t):
            continue
        out = _re.sub(rf"(?<![A-Za-z0-9]){_re.escape(t)}(?![A-Za-z0-9])", "[Position]", out)
    return out


def digest_archive_text(body: str, *, digest_date: str, created_utc: str) -> str:
    """Inhalt der abgelegten Datei: vollständiger Digest + Kopfzeile. Enthält
    nur den Body (kein Topic, keine Secrets)."""
    return (f"Health-Check-Digest {digest_date} — vollständig "
            f"(erstellt {created_utc} UTC)\n\n{body.rstrip()}\n")


APEWISDOM_SHADOW_TARGET_N = 500          # Wiedervorlage apewisdom-abdeckung


def apewisdom_shadow_counter_line(apewisdom_path=None, backtest_path=None) -> str:
    """Zähler für die Wiedervorlage ``apewisdom-abdeckung`` (Easy-Entscheid
    17.11.2026: weiter sammeln, kein Test bis 500): Top-10-Einstiege
    (backtest_history, ohne Bootstrap) mit Abdeckungs-Angabe, d. h. mit einer
    ApeWisdom-Zeile desselben Tickers und Tages, deren ``found`` gesetzt ist
    (True/False). Nur eine Zählung — kein Treffer-Anteil, kein Ergebnisbezug.
    Fail-soft."""
    label = "🗣 ApeWisdom-Schatten"
    try:
        ap_p = apewisdom_path if apewisdom_path is not None else APEWISDOM_ATTENTION_LOG_FILE
        bt_p = backtest_path if backtest_path is not None else BACKTEST_FILE
        known: set[tuple[str, str]] = set()
        with open(ap_p, encoding="utf-8") as fh:
            for raw in fh:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    r = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(r, dict) and isinstance(r.get("found"), bool):
                    known.add((str(r.get("ticker")), str(r.get("date"))))
        with open(bt_p, encoding="utf-8") as fh:
            bt = json.load(fh)
        if isinstance(bt, dict):
            bt = bt.get("entries", [])
        n = 0
        seen: set[tuple[str, str]] = set()
        for e in bt if isinstance(bt, list) else []:
            if not isinstance(e, dict) or e.get("source") == "bootstrap":
                continue
            d = str(e.get("date") or "")
            parts = d.split(".")
            if len(parts) != 3:
                continue
            key = (str(e.get("ticker")), f"{parts[2]}-{parts[1]}-{parts[0]}")
            if key in seen:
                continue
            seen.add(key)
            if key in known:
                n += 1
        return (f"{label}: {n}/{APEWISDOM_SHADOW_TARGET_N} Top-10-Einstiege "
                f"mit Abdeckungs-Angabe (Wiedervorlage bei {APEWISDOM_SHADOW_TARGET_N})")
    except FileNotFoundError:
        return f"{label}: noch keine Daten"
    except Exception:  # pragma: no cover — nie den Digest brechen
        return f"{label}: Zähler nicht ermittelbar"



# ── Kursverlauf ab Einstieg (outcome_path.jsonl, 12.11.2026) ─────────────────
# Liveness für den Digest: NUR Zählungen (Zeilen, jüngster Einstieg, letzter
# Lauf) — nie eine Kennzahl (Blindheit, Freeze „Paper C handelbar“). Frische
# aus dem Heartbeat ``last_run_utc`` in ``outcome_path_state.json``.
OUTCOME_PATH_FILE = config.OUTCOME_PATH_FILE
OUTCOME_PATH_STATE_FILE = config.OUTCOME_PATH_STATE_FILE


def outcome_path_liveness_line(data_path=None, state_path=None, *, now_ts=None) -> str:
    """Eine Zeile, drei Zustände (fail-soft, nie Exception):
      a) **läuft** — State frisch → „läuft · N Zeilen · jüngster Einstieg D ·
         letzter Lauf …“ (Zusatz „Rate-Limit-Abbruch“, falls der Lauf abbrach).
      b) **noch nie gelaufen** — State fehlt → „sammelt ab dem ersten Lauf“.
      c) **kaputt** — State/Datei unlesbar oder letzter Lauf überfällig."""
    try:
        dp = data_path if data_path is not None else OUTCOME_PATH_FILE
        sp = state_path if state_path is not None else OUTCOME_PATH_STATE_FILE
        try:
            with open(sp, "r", encoding="utf-8") as fh:
                st = json.load(fh)
        except FileNotFoundError:
            return "📈 Kursverlauf: sammelt ab dem ersten Lauf (noch kein State)"
        except (json.JSONDecodeError, OSError, UnicodeDecodeError, ValueError):
            return "📈 Kursverlauf: State unlesbar/kaputt"
        if not isinstance(st, dict) or not st.get("last_run_utc"):
            return "📈 Kursverlauf: State unlesbar/kaputt"
        n_rows = 0
        newest = None
        try:
            with open(dp, "r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        return "📈 Kursverlauf: Datei unlesbar/kaputt"
                    n_rows += 1
                    try:
                        dd = datetime.strptime(str(rec.get("date")), "%d.%m.%Y").date()
                    except (ValueError, TypeError):
                        continue
                    if newest is None or dd > newest:
                        newest = dd
        except FileNotFoundError:
            n_rows = 0
        except (OSError, UnicodeDecodeError):
            return "📈 Kursverlauf: Datei unlesbar/kaputt"
        last = str(st["last_run_utc"])
        try:
            last_dt = datetime.fromisoformat(last.replace("Z", "+00:00"))
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return "📈 Kursverlauf: State unlesbar/kaputt"
        now = now_ts or datetime.now(timezone.utc)
        age_days = (now - last_dt).total_seconds() / 86400.0
        newest_txt = newest.strftime("%d.%m.%Y") if newest else "—"
        if age_days > config.OUTCOME_PATH_STALE_DAYS:
            return (f"📈 Kursverlauf: Sammler-Lauf überfällig (letzter Lauf "
                    f"{last_dt.strftime('%d.%m.%Y')}, >{config.OUTCOME_PATH_STALE_DAYS}d) · "
                    f"{n_rows} Zeilen")
        extra = " · Rate-Limit-Abbruch" if st.get("rate_limit_abbruch") else ""
        return (f"📈 Kursverlauf: läuft · {n_rows} Zeilen · jüngster Einstieg "
                f"{newest_txt} · letzter Lauf {last_dt.strftime('%d.%m.%Y')}{extra}")
    except Exception:  # pragma: no cover — nie den Digest brechen
        return "📈 Kursverlauf: Status nicht ermittelbar"


# ── Minutenkurse Tag 1 (minute_bars/, 13.11.2026) ────────────────────────────
# Liveness für den Digest: NUR Zählungen (Zeilen, jüngster Tag 1, letzter Lauf)
# — nie ein Kurs, keine Auswertung. Frische aus ``minute_bars_state.json``.
MINUTE_BARS_DIR = config.MINUTE_BARS_DIR
MINUTE_BARS_STATE_FILE = config.MINUTE_BARS_STATE_FILE


def earnings_fields_digest_line(bh_path=None) -> str:
    """Digest-Abdeckungszeile der Gewinn-Felder (14.11.2026): nur Zählungen
    über die Einträge des JÜNGSTEN Berichtstags, der die Felder trägt
    (Feldnamen aus ``config.EARNINGS_FIELDS_DIGEST_KEYS``). Keine Werte.
    Raise nie."""
    try:
        path = bh_path or BACKTEST_FILE
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except FileNotFoundError:
            return "🧾 Gewinn-Felder: Datei fehlt"
        # Feldnamen aus config (kein Feldname-Literal hier — Look-Ahead-
        # Isolations-Wächter H1 in mock_test_material_8k, Präzedenz
        # MATERIAL_8K_STATUS_ROW).
        k_pit, k_14d = EARNINGS_FIELDS_DIGEST_KEYS
        rows = [e for e in (data if isinstance(data, list) else [])
                if isinstance(e, dict) and k_pit in e]
        if not rows:
            return "🧾 Gewinn-Felder: sammelt ab dem nächsten Postclose (noch kein Eintrag)"

        def _k(e):
            try:
                d, m, y = str(e.get("date", "")).split(".")
                return (int(y), int(m), int(d))
            except Exception:
                return (0, 0, 0)
        last = max(_k(e) for e in rows)
        day = [e for e in rows if _k(e) == last]
        n = len(day)
        n_sp = sum(1 for e in day
                   if (e.get(k_pit) or {}).get("surprise_pct") is not None)
        n_lt = sum(1 for e in day
                   if (e.get(k_pit) or {}).get("letzter_termin_8k"))
        n_w = sum(1 for e in day
                  if (e.get(k_14d) or {}).get("collected"))
        return (f"🧾 Gewinn-Felder (letzter Bericht {last[2]:02d}.{last[1]:02d}.): "
                f"Überraschung {n_sp}/{n} · letzter 8-K-Termin {n_lt}/{n} · "
                f"8-K 14 Tage {n_w}/{n}")
    except Exception:
        return "🧾 Gewinn-Felder: Status nicht ermittelbar"


def minute_bars_liveness_line(data_dir=None, state_path=None, *, now_ts=None) -> str:
    """Eine Zeile, drei Zustände (fail-soft, nie Exception):
      a) **läuft** — State frisch → „läuft · N Einstiege · jüngster Tag 1 … ·
         letzter Lauf …“ (Zusatz „Rate-Limit-Abbruch“ bzw. „N null“).
      b) **noch nie gelaufen** — State fehlt.
      c) **kaputt** — State/Datei unlesbar oder letzter Lauf überfällig."""
    import gzip as _gzip
    import pathlib
    try:
        dd = pathlib.Path(data_dir if data_dir is not None else MINUTE_BARS_DIR)
        sp = state_path if state_path is not None else MINUTE_BARS_STATE_FILE
        try:
            with open(sp, "r", encoding="utf-8") as fh:
                st = json.load(fh)
        except FileNotFoundError:
            return "🕐 Minutenkurse: sammelt ab dem ersten Lauf (noch kein State)"
        except (json.JSONDecodeError, OSError, UnicodeDecodeError, ValueError):
            return "🕐 Minutenkurse: State unlesbar/kaputt"
        if not isinstance(st, dict) or not st.get("last_run_utc") or st.get("datei_kaputt"):
            return "🕐 Minutenkurse: State/Datei unlesbar/kaputt"
        n_rows, n_null, newest = 0, 0, None
        if dd.exists():
            for f in sorted(dd.glob("*.jsonl.gz")):
                try:
                    with _gzip.open(f, "rt", encoding="utf-8") as fh:
                        for line in fh:
                            line = line.strip()
                            if not line:
                                continue
                            rec = json.loads(line)
                            n_rows += 1
                            if rec.get("grund"):
                                n_null += 1
                            t1 = str(rec.get("tag1") or "")
                            if t1 and (newest is None or t1 > newest):
                                newest = t1
                except (OSError, EOFError, ValueError, UnicodeDecodeError):
                    return "🕐 Minutenkurse: Datei unlesbar/kaputt"
        try:
            last_dt = datetime.fromisoformat(str(st["last_run_utc"]).replace("Z", "+00:00"))
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return "🕐 Minutenkurse: State unlesbar/kaputt"
        now = now_ts or datetime.now(timezone.utc)
        if (now - last_dt).total_seconds() / 86400.0 > config.MINUTE_BARS_STALE_DAYS:
            return (f"🕐 Minutenkurse: Sammler-Lauf überfällig (letzter Lauf "
                    f"{last_dt.strftime('%d.%m.%Y')}, >{config.MINUTE_BARS_STALE_DAYS}d) · "
                    f"{n_rows} Einstiege")
        newest_txt = (datetime.strptime(newest, "%Y-%m-%d").strftime("%d.%m.%Y")
                      if newest else "—")
        extra = f" · {n_null} ohne Minuten" if n_null else ""
        if st.get("rate_limit_abbruch"):
            extra += " · Rate-Limit-Abbruch"
        return (f"🕐 Minutenkurse: läuft · {n_rows} Einstiege · jüngster Tag 1 "
                f"{newest_txt} · letzter Lauf {last_dt.strftime('%d.%m.%Y')}{extra}")
    except Exception:  # pragma: no cover — nie den Digest brechen
        return "🕐 Minutenkurse: Status nicht ermittelbar"


def unfillable_entries_line(path=None, *, now_ts=None) -> str:
    """Digest-Zeile (Fix B, Easy 14.11.2026): wie viele Backtest-Einträge
    entfallen sind, weil die letzte Tageszeile nicht füllbar war — 24 h und
    7 Tage, damit ein Anstieg auffällt. Fail-soft, nie Exception."""
    try:
        now = now_ts or datetime.now(timezone.utc)
        p = path if path is not None else "vintage_guard_log.jsonl"
        d1 = _postclose_vintage_time_skips(p, now, 24, (_S15_UNFILLABLE_REASON,))
        d7 = _postclose_vintage_time_skips(p, now, 24 * 7, (_S15_UNFILLABLE_REASON,))
        n1 = sum(int(r.get("ticker_count") or 0) for r in d1)
        n7 = sum(int(r.get("ticker_count") or 0) for r in d7)
        return (f"🧩 {n1} Einträge entfallen: Zeile nicht füllbar (24 h) · "
                f"{n7} in 7 Tagen")
    except Exception:  # pragma: no cover
        return "🧩 Einträge entfallen (Zeile nicht füllbar): nicht ermittelbar"


def batch_halfrow_line(provider_entries) -> str:
    """Eine Hinweis-Zeile zum Halbzeilen-Anteil des Kurs-Batches (Schritt 2,
    14.11.2026; open_item ``provider-health-nan-pct-fehlt``).

    Liest aus den übergebenen ``provider_health``-Einträgen (Digest-Fenster)
    je Lauf-Phase den jüngsten ``yfinance_batch``-Eintrag mit ``nan_pct``
    (= Anteil Ticker, deren letzte Batch-Zeile keinen Schlusskurs hat).
    REIN ANZEIGE — kein Alarm, keine Schwelle (Halbzeilen sind im Postclose
    vor ~21:30 ET bekannt und Gegenstand von Fix B). Fail-soft, nie Exception."""
    try:
        latest: dict[str, dict] = {}
        for e in provider_entries or []:
            if not isinstance(e, dict) or e.get("provider") != "yfinance_batch":
                continue
            v = e.get("nan_pct")
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
                continue
            ph = str(e.get("run_phase") or "?")
            ts = str(e.get("run_ts") or "")
            if ph not in latest or ts > str(latest[ph].get("run_ts") or ""):
                latest[ph] = e
        if not latest:
            return "🕳 Halbzeilen (Kurs-Batch): keine Messung im Fenster"
        parts = []
        for ph in ("postclose", "premarket"):
            e = latest.pop(ph, None)
            if e is None:
                continue
            ts = str(e.get("run_ts") or "")
            when = ts[8:10] + "." + ts[5:7] + ". " + ts[11:16] + " UTC" if len(ts) >= 16 else "?"
            name = "Postclose" if ph == "postclose" else "Premarket"
            parts.append(f"{name} {when} {_de_pct(e['nan_pct'])}")
        for ph, e in sorted(latest.items()):
            parts.append(f"{ph} {_de_pct(e['nan_pct'])}")
        return ("🕳 Halbzeilen (Kurs-Batch, letzte Zeile ohne Schluss): "
                + " · ".join(parts) + " — Hinweis, kein Alarm")
    except Exception:  # pragma: no cover — nie den Digest brechen
        return "🕳 Halbzeilen (Kurs-Batch): Status nicht ermittelbar"


def _de_pct(v) -> str:
    """12.5 → „12,5 %“."""
    return f"{float(v):.1f}".replace(".", ",") + "\u00a0%"


def format_digest_body(state_fails: list[dict],
                       provider_fails: list[dict],
                       *,
                       n_runs: int,
                       last_run_iso: str | None,
                       digest_date: str,
                       retest_line: str | None = None,
                       freeze_line: str | None = None,
                       inst_own_line: str | None = None,
                       options_oi_line: str | None = None,
                       chain_raw_line: str | None = None,
                       outcome_path_line: str | None = None,
                       minute_bars_line: str | None = None,
                       earnings_fields_line: str | None = None,
                       halfrow_line: str | None = None,
                       unfillable_line: str | None = None,
                       ftd_line: str | None = None,
                       reg_sho_line: str | None = None,
                       news_coverage_line: str | None = None,
                       news_coverage_warn: str | None = None,
                       apewisdom_line: str | None = None,
                       coverage_lines: list[str] | None = None,
                       coverage_warns: list[str] | None = None,
                       coverage_silent_empty_warns: list[str] | None = None,
                       coverage_overview: str | None = None,
                       due_items_lines_: list[str] | None = None,
                       eval_lines: list[str] | None = None,
                       weekly_lines: list[str] | None = None,
                       watchdog_lines: list[str] | None = None,
                       truth_check_line: str | None = None,
                       ) -> tuple[str, str, str, str | None]:
    """Komponiert den ntfy-Body laut Spec Z. 175–211.

    Returnt ``(body, title, priority, tags)``.

    Drei Klassen:
      - „📭 Health-Check ohne Daten"  (leere JSONL → Frischbild oder
                                       Run-Ausfall) — high
      - „⚠️ Health-Check-Digest"      (≥ 1 crit ODER ≥ 3 warn) — high
      - „✅ Health-Check OK"          (sonst) — default

    ``weekly_lines`` (25.09.2026, ``weekly_summary_lines``): optionaler
    Montags-Zusatzblock (§4-Zähler-Delta + Open-Items-Diff), erscheint in
    ALLEN drei Klassen wenn vorhanden — analog ``retest_line`` etc., ist
    unabhängig von ``n_runs``/Fail-Status (eigene Datenquellen).
    """
    if n_runs == 0:
        body = (
            f"📭 Health-Check ohne Daten {digest_date}\n"
            f"0 Runs in den letzten 24h gefunden. Daily-Run oder "
            f"ki_agent liefen nicht — JSONL-Files leer."
        )
        # Anstoß-Alarm (17.11.2026): ein synthetischer crit (z. B. Postclose
        # fehlgeschlagen) muss auch ohne Lauf-Daten im Volltext stehen.
        for f in state_fails:
            if f.get("severity") == "crit" and not f.get("recovered"):
                body += f"\n🔴 {f.get('id', '?')}: {f.get('detail', '')}"
        if retest_line:
            body += f"\n{retest_line}"
        if freeze_line:
            body += f"\n{freeze_line}"
        if truth_check_line:
            body += f"\n{truth_check_line}"
        if inst_own_line:
            body += f"\n{inst_own_line}"
        if options_oi_line:
            body += f"\n{options_oi_line}"
        if chain_raw_line:
            body += f"\n{chain_raw_line}"
        if outcome_path_line:
            body += f"\n{outcome_path_line}"
        if minute_bars_line:
            body += f"\n{minute_bars_line}"
        if earnings_fields_line:
            body += f"\n{earnings_fields_line}"
        if halfrow_line:
            body += f"\n{halfrow_line}"
        if unfillable_line:
            body += f"\n{unfillable_line}"
        if ftd_line:
            body += f"\n{ftd_line}"
        if reg_sho_line:
            body += f"\n{reg_sho_line}"
        if news_coverage_line:
            body += f"\n{news_coverage_line}"
        if news_coverage_warn:
            body += f"\n{news_coverage_warn}"
        if apewisdom_line:
            body += f"\n{apewisdom_line}"
        if coverage_lines:
            body += "\n" + "\n".join(coverage_lines)
        if coverage_warns:
            body += "\n" + "\n".join(coverage_warns)
        if coverage_silent_empty_warns:
            body += "\n" + "\n".join(coverage_silent_empty_warns)
        if coverage_overview:
            body += f"\n{coverage_overview}"
        if due_items_lines_:
            body += "\n" + "\n".join(due_items_lines_)
        if eval_lines:
            body += "\n" + "\n".join(eval_lines)
        if weekly_lines:
            body += "\n" + "\n".join(weekly_lines)
        if watchdog_lines:
            body += "\n" + "\n".join(watchdog_lines)
        return body, "📭 Health-Check ohne Daten", "high", "warning"

    # Recency-Gating (28.07.2026): erholte State-Fails („war kaputt, ist
    # erholt", via aggregate_state_fails) zählen NICHT als akuter Alarm —
    # nur als Hinweis. Ein LAUFENDER Vorfall (recovered=False) bleibt
    # unverändert crit/warn. Provider-Fails haben ihren eigenen Konsekutiv-
    # Counter und sind vom Gating nicht betroffen.
    active_state    = [f for f in state_fails if not f.get("recovered")]
    recovered_state = [f for f in state_fails if f.get("recovered")]

    n_crit = sum(1 for f in active_state if f["severity"] == "crit")
    n_crit += sum(1 for f in provider_fails if f["severity"] == "crit")
    n_warn = sum(1 for f in active_state if f["severity"] == "warn")
    n_warn += sum(1 for f in provider_fails if f["severity"] == "warn")

    fails_present = (n_crit >= 1) or (n_warn >= 3)

    if not fails_present:
        # Kein akuter Fail → OK-Klasse. Erholte Fails werden dezent als
        # Hinweis genannt (kein Alarm), damit der behobene Vorfall sichtbar
        # bleibt ohne crit zu triggern.
        head = ("24h ohne akute Fails" if recovered_state else "24h ohne Fails")
        body_lines = [
            f"✅ Health-Check OK {digest_date}",
            f"{head}. {n_runs} Runs geprüft (Daily-Run + ki_agent).",
        ]
        for f in recovered_state:
            body_lines.append(
                f"↩︎ {f['id']} erholt seit {f.get('recovered_since') or '—'} "
                f"(kein Alarm, {f.get('count', 1)}× im 24h-Fenster)")
        # Aktive warns (07.11.2026): bis zur Schwelle (≥ 3 warn → warn-Klasse)
        # tauchten einzelne warns in der OK-Klasse gar nicht auf (Beleg:
        # S8 an 12.10./19.10./01.11.2026 unsichtbar). Jetzt je aktive warn
        # (State + Provider) eine Hinweis-Zeile; OK-Titel und Priorität
        # bleiben. Ersetzt den S15-Sonderweg vom 06.11.2026.
        warn_lines = _ok_digest_warn_lines(active_state, provider_fails)
        warn_pos = len(body_lines)
        body_lines.extend(warn_lines)
        if retest_line:
            body_lines.append(retest_line)
        if freeze_line:
            body_lines.append(freeze_line)
        if truth_check_line:
            body_lines.append(truth_check_line)
        if inst_own_line:
            body_lines.append(inst_own_line)
        if options_oi_line:
            body_lines.append(options_oi_line)
        if chain_raw_line:
            body_lines.append(chain_raw_line)
        if outcome_path_line:
            body_lines.append(outcome_path_line)
        if minute_bars_line:
            body_lines.append(minute_bars_line)
        if earnings_fields_line:
            body_lines.append(earnings_fields_line)
        if halfrow_line:
            body_lines.append(halfrow_line)
        if unfillable_line:
            body_lines.append(unfillable_line)
        if ftd_line:
            body_lines.append(ftd_line)
        if reg_sho_line:
            body_lines.append(reg_sho_line)
        if news_coverage_line:
            body_lines.append(news_coverage_line)
        if news_coverage_warn:
            body_lines.append(news_coverage_warn)
        if apewisdom_line:
            body_lines.append(apewisdom_line)
        if coverage_lines:
            body_lines.extend(coverage_lines)
        if coverage_warns:
            body_lines.extend(coverage_warns)
        if coverage_silent_empty_warns:
            body_lines.extend(coverage_silent_empty_warns)
        if coverage_overview:
            body_lines.append(coverage_overview)
        if due_items_lines_:
            body_lines.extend(due_items_lines_)
        if eval_lines:
            body_lines.extend(eval_lines)
        if weekly_lines:
            body_lines.extend(weekly_lines)
        if watchdog_lines:
            body_lines.extend(watchdog_lines)
        body_lines.append(f"Letzter Run: {last_run_iso or '—'}")
        body_lines = _fit_ok_warn_lines(body_lines, warn_pos, len(warn_lines))
        return "\n".join(body_lines), "✅ Health-Check OK", "default", None

    n_ok = max(0, n_runs - n_crit - n_warn)
    lines = [
        f"⚠️ Health-Check-Digest {digest_date}",
        f"🔴 {n_crit} crit · 🟡 {n_warn} warn · ✅ {n_ok} ok",
        "",
    ]
    if active_state:
        lines.append("State-Fails:")
        for f in active_state:
            # OCCURRENCE-Count im Fenster (NICHT „konsekutiv bis jetzt" —
            # der alte Wortlaut „X Runs in Folge" war ein Fehlname).
            tail = (f" ({f['count']}× im 24h-Fenster)"
                    if f.get("count", 1) > 1 else "")
            lines.append(f"  • {f['id']}: {f.get('detail','')}{tail}")
        lines.append("")
    if recovered_state:
        lines.append("Erholt (kein Alarm):")
        for f in recovered_state:
            lines.append(
                f"  • {f['id']}: erholt seit {f.get('recovered_since') or '—'} "
                f"({f.get('count', 1)}× im Fenster, zuletzt "
                f"{f.get('youngest_ts') or '—'})")
        lines.append("")
    if provider_fails:
        lines.append("Provider-Fails:")
        for f in provider_fails:
            tail = (f" ({f['consecutive']} Runs in Folge)"
                    if f.get("consecutive", 0) > 1 else "")
            lines.append(f"  • {f['provider']} (Tier {f['tier']}): "
                         f"{f.get('reason','')}{tail}")
        lines.append("")
    if retest_line:
        lines.append(retest_line)
    if freeze_line:
        lines.append(freeze_line)
    if truth_check_line:
        lines.append(truth_check_line)
    if inst_own_line:
        lines.append(inst_own_line)
    if options_oi_line:
        lines.append(options_oi_line)
    if chain_raw_line:
        lines.append(chain_raw_line)
    if outcome_path_line:
        lines.append(outcome_path_line)
    if minute_bars_line:
        lines.append(minute_bars_line)
    if earnings_fields_line:
        lines.append(earnings_fields_line)
    if halfrow_line:
        lines.append(halfrow_line)
    if unfillable_line:
        lines.append(unfillable_line)
    if ftd_line:
        lines.append(ftd_line)
    if reg_sho_line:
        lines.append(reg_sho_line)
    if news_coverage_line:
        lines.append(news_coverage_line)
    if news_coverage_warn:
        lines.append(news_coverage_warn)
    if apewisdom_line:
        lines.append(apewisdom_line)
    if coverage_lines:
        lines.extend(coverage_lines)
    if coverage_warns:
        lines.extend(coverage_warns)
    if coverage_silent_empty_warns:
        lines.extend(coverage_silent_empty_warns)
    if coverage_overview:
        lines.append(coverage_overview)
    if due_items_lines_:
        lines.extend(due_items_lines_)
    if eval_lines:
        lines.extend(eval_lines)
    if weekly_lines:
        lines.extend(weekly_lines)
    if watchdog_lines:
        lines.extend(watchdog_lines)
    lines.append(f"Letzter erfolgreicher Run: {last_run_iso or '—'}")
    body = "\n".join(lines).rstrip() + "\n"

    # ── Diagnose-Prompt anhängen (09.08.2026, NUR crit) ──────────────────────
    # Die bisherige crit-Zeile bleibt UNVERÄNDERT — der Prompt wird abgesetzt
    # angehängt. Fail-soft (nicht verhandelbar): Prompt-Crash ODER Body-über-
    # Limit → base-Body bleibt unverändert (crit-Push geht raus wie heute). Ein
    # crit ohne Prompt ist okay, ein verschluckter/abgewiesener crit nicht.
    try:
        crit_fails = ([f for f in active_state if f.get("severity") == "crit"]
                      + [f for f in provider_fails if f.get("severity") == "crit"])
        prompt = build_diagnose_prompt(crit_fails, digest_date=digest_date)
        if prompt:
            candidate = f"{body}\n{_DIAGNOSE_PROMPT_SEP}\n{prompt}\n"
            if len(candidate.encode("utf-8")) <= DIGEST_BODY_SAFE_BYTES:
                body = candidate
            # sonst: Prompt weglassen — base-crit-Push bleibt vollständig.
    except Exception:  # noqa: BLE001 — Alarm-Kette NIE wegen Prompt schwächen
        pass

    return body, "⚠️ Health-Check-Digest", "high", "warning"
