"""Backtest-History-Persistenz — aus generate_report.py extrahiert (Helper-Refactor 23.05.2026).

Reine Verschiebung der 12 Backtest-History-Funktionen (vormals generate_report.py
Z. 13463-13916). KEINE Logik-Aenderung.

Zwei generate_report-interne Abhaengigkeiten werden als Callable-Parameter
INJIZIERT statt importiert — vermeidet Zirkular-Import (generate_report
importiert dieses Modul), analog score_inflation_log.record_top10_inflation:
  * compute_sub_scores_fn  (= generate_report._compute_sub_scores)
  * safe_float_fn          (= generate_report._safe_float)
Beide werden nur von _build_backtest_extension gebraucht und von
_append_backtest_entries durchgereicht.

compute_score_confidence bleibt bewusst in generate_report.py (haengt an der
_SCORE_CONFIDENCE-globals()-Thematik) — NICHT Teil dieses Moduls.
"""
from __future__ import annotations

import json
import logging
import math
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import yfinance as yf

from config import (
    BACKTEST_ENABLED,
    BACKTEST_FILE,
    BACKTEST_MAX_DAYS,
    COMBO_BONUS,
    EARLINESS_TREND_LOG_WINDOW_DAYS,
    EARLINESS_TREND_MIN_FINRA_POINTS,
    EARLINESS_TREND_SI_SLOPE_CAP,
    EARLINESS_TREND_VOL_STAB_CAP,
    HAIRCUT_ROUND_TRIP_PCT,
    MATERIAL_8K_ENABLED,
    ROLLING_WINDOW_GRACE_DAYS,
    ROLLING_WINDOW_TRADING_DAYS,
    SCORE_NORMALIZATION_VERSION,
    SI_VELOCITY_PUB_N_REPORTS,
    SSR_RESTRICTION_ENABLED,
    US_MARKET_HOLIDAYS,
    WIKI_ATTENTION_BACKFILL_WINDOW_DAYS,
    WIKI_ATTENTION_ENABLED,
    WIKI_ATTENTION_MAP_FILE,
)
import entry_score as entry_score_module  # Entry-Timing-Score (Shadow, pure)
import trading_date  # finale Schlusskurse (last_final_close_date, Fix 03.11.2026)
from aktienbasis_check import FIELD as _AKTIENBASIS_FIELD  # PR C 17.11.2026
import material_8k as material_8k_module   # §6c FDA-/materielle-8-K-Sammlung
import verwaesserung as verwaesserung_module  # Verwässerung (Sammlung, 22.11.2026)
import ssr_restriction as ssr_restriction_module                   # Rule-201 SSR-Status (forward-only)
import wiki_attention as wiki_attention_module  # Wikipedia-Attention-Feed

log = logging.getLogger(__name__)


def _finite(v) -> bool:
    """PRÄDIKAT: ist ``v`` eine echte, endliche Zahl (kein None/NaN/Inf/bool)?

    Lokale Kopie von ``generate_report._finite`` (gleicher Vertrag,
    gleiche Implementierung) — bewusst dupliziert statt importiert, um
    den in diesem Modul dokumentierten Zirkular-Import zu vermeiden
    (generate_report importiert backtest_history). NaN-Härtung
    15.08.2026: die Trend-Logging-Helper unten (``_compute_rvol_
    buildup_5d`` / ``_compute_vol_stability_5d`` / ``_compute_
    coiled_spring_score``) prüften bisher nur ``<= 0`` bzw. ``is None``
    — beide Formen lassen NaN durch (``nan <= 0`` und ``nan is None``
    sind beide ``False``). ``_finite`` macht die Guard-Form irrelevant.
    """
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    return math.isfinite(v)


def _load_backtest_history() -> list[dict]:
    """Lädt backtest_history.json als Liste. Silently [] bei fehlend/corrupt."""
    try:
        with open(BACKTEST_FILE, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        return raw if isinstance(raw, list) else []
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _sanitize_backtest_entries_for_write(entries: list[dict]) -> list[dict]:
    """LAUTES zweites Sicherheitsnetz: NaN/Inf → ``null`` unmittelbar vor
    dem Schreiben, mit Pflicht-Log pro Treffer.

    Der Wurzel-Fix (``_extract_hist_5d`` in generate_report.py + die drei
    ``_compute_rvol_buildup_5d``/``_compute_vol_stability_5d``/``_compute_
    coiled_spring_score``-Guards oben) verhindert NaN bereits an der
    Quelle — dieser Sanitizer ist die LETZTE Verteidigungslinie für den
    Daily-Run-Append-Pfad (``_append_backtest_entries`` → hier), falls
    trotzdem einmal ein nicht-endlicher Wert durchrutscht (z.B. ein
    künftiger, noch unentdeckter Geschwister-Bug an anderer Stelle in
    DIESEM Pfad). Er deckt NICHT die separaten Backfill-Skripte ab
    (``scripts/backfill_max_gain_pct.py``, ``scripts/backfill_entry_
    past_return_5d.py``), die eigene Write-Helper nutzen — Guardian-
    Finding 15.08.2026, bewusst nicht in dieser PR mitgezogen (anderer
    Schreibpfad, andere Felder, kein akutes NaN-Risiko dort).

    Bewusst NICHT still: die 15.08.2026-Diagnose zeigte, dass der laute
    Browser-JSON.parse-Crash das EINZIGE Warnsignal für den zugrunde
    liegenden Datenfehler war (S10 ist strukturell blind für NaN, siehe
    ``is None``-Checks in health_check.py). Ein still reparierender
    Sanitizer hätte das Symptom getilgt, ohne dass der Datenfehler
    irgendwo sichtbar geworden wäre — genau das würde die nächste
    Bug-Klasse dieser Art unsichtbar machen. Jeder Treffer wird deshalb
    mit Ticker, Datum und Feldpfad geloggt.

    Rekursion deckt dict/list/tuple ab (Guardian-Finding 15.08.2026:
    Tupel fielen vorher durch alle isinstance-Checks unverändert durch —
    kein aktuelles Live-Risiko im heutigen Datenmodell, aber ein
    generisches "letztes Netz" soll keine strukturelle Lücke haben).
    Tupel werden als Liste zurückgegeben (JSON kennt ohnehin keine
    Tupel — ``json.dump`` serialisiert beide als Array, kein
    Informationsverlust).
    """
    def _walk(obj, ticker, entry_date, path):
        if isinstance(obj, dict):
            return {
                k: _walk(v, ticker, entry_date, f"{path}.{k}" if path else k)
                for k, v in obj.items()
            }
        if isinstance(obj, (list, tuple)):
            return [
                _walk(v, ticker, entry_date, f"{path}[{i}]")
                for i, v in enumerate(obj)
            ]
        if isinstance(obj, float) and not math.isfinite(obj):
            log.warning(
                "[backtest_history] NaN/Inf sanitized to null before write: "
                "ticker=%s date=%s field=%s value=%r",
                ticker, entry_date, path, obj,
            )
            return None
        return obj

    return [
        _walk(e, e.get("ticker", "?"), e.get("date", "?"), "")
        for e in entries
    ]


def _save_backtest_history(entries: list[dict]) -> None:
    """Schreibt backtest_history.json atomar (tmp + os.replace, analog
    ``_save_wiki_ticker_map`` / ``inst_ownership_history`` / ``options_oi_
    history`` / ``ftd_history`` / ``reg_sho_history``), sortiert nach
    (Datum, Ticker) für deterministische Git-Diffs. Pruning auf
    ``BACKTEST_MAX_DAYS`` erfolgt bereits beim Aufruf — hier nur
    NaN/Inf-Sanitizing (zweites Netz, siehe
    ``_sanitize_backtest_entries_for_write``) + Serialisierung.
    """
    import os
    sanitized = _sanitize_backtest_entries_for_write(entries)
    tmp = f"{BACKTEST_FILE}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(sanitized, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, BACKTEST_FILE)


def _load_wiki_ticker_map() -> dict:
    """Lädt die eingefrorene Ticker→QID-Auflösungs-Map. Silently {} bei
    fehlend/corrupt (fail-soft: dann werden die Ticker neu aufgelöst)."""
    try:
        with open(WIKI_ATTENTION_MAP_FILE, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        return raw if isinstance(raw, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_wiki_ticker_map(tmap: dict) -> None:
    """Schreibt die Auflösungs-Map atomar (tmp + os.replace, analog
    si_position_history), Keys sortiert für deterministische Git-Diffs."""
    import os
    ordered = {k: tmap[k] for k in sorted(tmap)}
    tmp = f"{WIKI_ATTENTION_MAP_FILE}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(ordered, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, WIKI_ATTENTION_MAP_FILE)


def _prune_backtest_history(entries: list[dict], max_days: int = None) -> list[dict]:
    """Entfernt Einträge älter als max_days Kalendertage (default BACKTEST_MAX_DAYS).

    Date-Format in entries: "DD.MM.YYYY" (matching generate_report's report_date).
    Unparsable dates werden belassen (defensiv) — keine Datenverluste durch
    Format-Wechsel. Bootstrap-Einträge (source == "bootstrap") sind
    prune-immun, damit backtest_bootstrap.py eingepflegte 365-Tage-Historie
    nicht nach 90 Tagen wieder gelöscht wird.
    """
    from datetime import date, timedelta
    cutoff = date.today() - timedelta(days=max_days or BACKTEST_MAX_DAYS)
    kept: list[dict] = []
    for e in entries:
        if e.get("source") == "bootstrap":
            kept.append(e)
            continue
        d_str = e.get("date", "")
        try:
            ed = datetime.strptime(d_str, "%d.%m.%Y").date()
            if ed >= cutoff:
                kept.append(e)
        except (ValueError, TypeError):
            kept.append(e)   # keep unparseable entries to avoid data loss
    return kept


def _market_regime_from_spy(spy_hist=None) -> str:
    """SPY 50-Trading-Day-Trend → ``bull`` / ``bear`` / ``neutral``.

    Schwelle: ±5 % über die letzten 50 Handelstage. yfinance ``period="3mo"``
    liefert ~63 Handelstage; ``Close.iloc[-51]`` ist genau 50 Handelstage
    vor dem letzten Schlusskurs. Bei Daten- oder Fetch-Fehler → "neutral".
    """
    try:
        if spy_hist is None:
            spy_hist = yf.download("SPY", period="3mo",
                                   progress=False, threads=False)
        if spy_hist is None or spy_hist.empty:
            return "neutral"
        close = spy_hist["Close"].squeeze().dropna()
        if len(close) < 51:
            return "neutral"
        cur = float(close.iloc[-1])
        ref = float(close.iloc[-51])
        if ref <= 0:
            return "neutral"
        delta_pct = (cur - ref) / ref * 100.0
        if delta_pct >  5.0: return "bull"
        if delta_pct < -5.0: return "bear"
        return "neutral"
    except Exception as exc:
        log.debug("SPY market-regime fetch failed: %s", exc)
        return "neutral"


def _vix_close() -> float | None:
    """Letzter VIX-Schlusskurs (yfinance ^VIX). None bei Fetch-Fehler."""
    try:
        h = yf.download("^VIX", period="5d", progress=False, threads=False)
        if h is not None and not h.empty:
            return round(float(h["Close"].squeeze().dropna().iloc[-1]), 2)
    except Exception as exc:
        log.debug("^VIX fetch failed: %s", exc)
    return None


def _compute_max_drawdown(df_window) -> float | None:
    """Max-Drawdown vom rolling-Peak (Cummax-High) zur Tagestief (Low) im Fenster.

    Args:
        df_window: DataFrame mit Spalten ``High``/``Low`` für die ersten ≤10
                   Handelstage seit Entry (inklusive Entry-Tag als Index 0).
    Returns negativster %-Drop, oder ``None`` bei zu wenig Daten (< 2 finale
    Zeilen, leeres/None-Fenster) oder Exception. ``None`` heißt „noch nicht /
    nicht berechenbar" — seit 05.11.2026 (open_item daily-maxgain-null-statt-0)
    nie mehr ``0.0`` als Platzhalter für „unbekannt".
    """
    try:
        if df_window is None or df_window.empty or len(df_window) < 2:
            return None
        roll_peak = df_window["High"].cummax()
        dd = (df_window["Low"] - roll_peak) / roll_peak * 100.0
        return round(float(dd.min()), 2)
    except Exception:
        return None


def _compute_entry_past_return_5d(
    close_at_entry: float | None,
    close_5td_before: float | None,
) -> float | None:
    """5-Trading-Day-Past-Return VOR Entry (Hypothese-A-Vorbau, 05.07.2026).

    Formel: ``(close_at_entry / close_5td_before − 1) × 100`` (in %).

    **Split-Konsistenz-Pflicht:** BEIDE Eingaben MÜSSEN Adj-Close aus DERSELBEN
    yfinance-Fetch mit ``auto_adjust=True`` sein (analog zur ``_hist_stats``-
    yf.download-Fetch in ``generate_report.py:980-982``). Der Backtest-Record
    trägt zwar ein ``entry_price`` (roher Live-Snapshot zum Report-Zeitpunkt),
    aber das darf hier NICHT als Zähler verwendet werden — sonst mischt der
    Zähler eine andere Adjust-Epoche als der Nenner, und ein Reverse-Split
    zwischen ``entry_date - 5td`` und ``entry_date`` erzeugt einen künstlichen
    Return-Sprung. Reverse-Splits sind bei Squeeze-Small-Caps häufig — daher
    zwingend Adj-Close beidseitig.

    **Look-Ahead-Konvention (KRITISCH, Docstring einfriert):**
    Dieses Feld ist REINE Analyse-/Outcome-Persistenz für die Hypothese-A-
    Auswertung („trennt schwacher Past-Return bessere Forward-Returns?"). Es
    darf NIEMALS als Score-Feature oder Filter-Kriterium in ``score()`` /
    ``_compute_sub_scores`` / ``score_bonus`` / Push-Gating gelesen werden.
    Falls je live-scharfgeschaltet: der Score-Input MUSS aus dem Live-Enrichment-
    Dict (``stock["close_5td_before_entry"]``, live in ``_process_ticker``
    gesetzt) gelesen werden, NICHT aus dem Backtest-``entry_past_return_5d``.
    Sonst entsteht Trainings-/Test-Overlap bei rückwärts backgefüllten Alt-
    Records (Overfitting auf das Backfill-Sample).

    Args:
        close_at_entry: Adj-Close am Entry-Tag (aus yfinance auto_adjust=True).
        close_5td_before: Adj-Close 5 Trading-Days vor Entry (dito).

    Returns:
        Prozent-Return, gerundet auf 2 Dezimalen. ``None`` bei:
          - fehlendem/nicht-positivem ``close_5td_before`` (IPO wenige Tage
            vor Entry → keine 5-Bar-Historie verfügbar)
          - fehlendem ``close_at_entry`` (Delisting am Entry-Tag; sehr rar)
          - nicht-endlichem ``close_at_entry``/``close_5td_before`` (NaN/Inf
            aus der Quelle — Härtung analog PR #557/#578, siehe unten)

    **`None`-Semantik (keine 0.0-Overload wie bei max_gain):** ``None`` heißt
    hier IMMER „Datenlücke" (nicht „echter 0-Return"), weil eine echte
    Null-Bewegung numerisch ``0.0`` liefert (Zähler = Nenner). ``None`` ist
    also strikt „nicht ableitbar" — Auswertung filtert.

    NaN-Härtung (08.10.2026, analog PR #557/#578): der Guard war vorher nur
    ``den <= 0`` — ``nan <= 0`` ist ``False``, eine NaN in Zähler ODER
    Nenner (beide kommen aus ungeschütztem ``float(df["Close"].iloc[...])``
    in ``generate_report.py``, siehe dortiger offener Diagnose-Punkt) lief
    bisher bis in ``round(nan, 2)`` = ``nan`` statt des dokumentierten
    ``None``. ``_finite()`` prüft BEIDE Operanden vor der Division — für
    endliche Werte ist das Verhalten byte-identisch zu vorher.
    """
    if close_at_entry is None or close_5td_before is None:
        return None
    try:
        num = float(close_at_entry)
        den = float(close_5td_before)
    except (TypeError, ValueError):
        return None
    if not _finite(num) or not _finite(den) or den <= 0:
        return None
    try:
        return round((num / den - 1.0) * 100.0, 2)
    except (ZeroDivisionError, ValueError):
        return None


def _compute_max_gain_pct(df_window) -> float | None:
    """Max-Gain vom rolling-Tief (Cummin-Low) zum Tageshoch (High) im Fenster.

    Spiegel zu ``_compute_max_drawdown``: identische Bar-Quelle (dieselbe
    High/Low-Slice), identisches ≤10-Handelstage-Fenster, identische
    Rolling-Window-Mechanik. Reine Outcome-Persistenz — kein Score-/Filter-/
    Push-Konsument (Look-Ahead strukturell ausgeschlossen, wie Drawdown).

    Args:
        df_window: DataFrame mit Spalten ``High``/``Low`` für die ersten ≤10
                   Handelstage seit Entry (inklusive Entry-Tag als Index 0).
    Returns höchsten %-Anstieg vom rolling-Tief zum Tageshoch, oder ``None``
    bei zu wenig Daten (< 2 finale Zeilen, leeres/None-Fenster) oder
    Exception.

    HINWEIS zur Semantik (seit 05.11.2026, open_item daily-maxgain-null-
    statt-0): ``None`` = „noch nicht / nicht berechenbar"; ``0.0`` bedeutet
    nur noch „wirklich kein Gewinn im Fenster" (≥ 2 finale Zeilen). Vorher
    war ``0.0`` doppeldeutig. Ein Fenster ist erst nach ≥ 10 Handelstagen
    vollständig — Auswertung braucht weiter den Reifegrad-Filter.
    """
    try:
        if df_window is None or df_window.empty or len(df_window) < 2:
            return None
        roll_low = df_window["Low"].cummin()
        up = (df_window["High"] - roll_low) / roll_low * 100.0
        return round(float(up.max()), 2)
    except Exception:
        return None


def apply_round_trip_haircut(
    gross_pct: float | None,
    haircut_pct: float = HAIRCUT_ROUND_TRIP_PCT,
) -> float | None:
    """Reduziert einen Brutto-Prozent-Return um einen Round-Trip-Ausführungs-
    kosten-Haircut (Spread + Slippage) — siehe ``HAIRCUT_ROUND_TRIP_PCT`` in
    ``config.py`` für die (konservative, literaturgeschätzte) Herleitung.

    Verteilt den Haircut HÄLFTIG auf Entry und Exit — multiplikativ auf den
    Preisfaktor, NICHT als flache Prozentpunkt-Subtraktion:

        net = (1 + gross/100) * (1 - h/2) / (1 + h/2) - 1     [× 100]

    mit ``h = |haircut_pct| / 100``. Begründung für multiplikativ statt
    subtraktiv (Diagnose 12.09.2026): ein Round-Trip-Kostensatz wird
    ökonomisch auf BEIDEN Preis-Beinen bezahlt (teurer eingekauft, günstiger
    verkauft) — das skaliert mit der Größe des Kursausschlags. Bei sehr
    großen Squeeze-Returns (dieses Tools Zielgröße) ist die multiplikative
    Variante SYSTEMATISCH konservativer als eine flache Subtraktion (Bsp.
    h=4%: Brutto +1000% → multiplikativ netto ≈ +957% vs. subtraktiv naiv
    +996%) — passend zur Auffanglinien-Philosophie „lieber Edge
    unterschätzen". Bei Verlusten ist die multiplikative Variante leicht
    WENIGER konservativ als eine flache Subtraktion — akzeptiert, da die
    Auffanglinie sich gegen überschätzte GEWINNE richtet, nicht gegen
    überschätzte Verluste.

    ``None`` bei ``gross_pct is None`` (Brutto-Wert noch nicht gereift/
    berechnet — kein synthetischer Platzhalter). Pure Funktion, kein State,
    kein I/O.
    """
    if gross_pct is None:
        return None
    try:
        h = abs(float(haircut_pct)) / 100.0
        half = h / 2.0
        gross_factor = 1.0 + float(gross_pct) / 100.0
        net_factor = gross_factor * (1.0 - half) / (1.0 + half)
        return round((net_factor - 1.0) * 100.0, 2)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


# ── Earliness-Trend-Logging Helpers (pure, kein Side-Effect) ───────────────
# Prospektives Logging für die spätere AUC-Validierung der drei Sub-Signale,
# die aus dem heutigen backtest_history.json nicht rückwirkbar berechenbar
# sind (siehe Diagnose 13.05.2026, PR-Bericht „Trennschärfe Earliness").
# Reine Datensammlung — keine Conviction-Effekte, keine Score-Effekte.

def _compute_si_slope_5d(finra_history: list | None) -> float | None:
    """Relative Änderung short_interest neuester vs. ältester Wert im
    ersten 5-Punkte-Fenster.

    ``finra_history`` ist sortiert neueste → älteste (siehe
    ``get_finra_short_interest``). Liefert ``None`` wenn < 5 Punkte
    vorhanden, ein short_interest-Wert fehlt/nicht-endlich ist, oder der
    älteste Wert nicht-positiv ist.

    NaN-Härtung (21.09.2026, analog Trend-Logging-Geschwister 15.08.2026):
    ``or 0`` liess ein numerisches NaN UND ein fehlendes short_interest-
    Feld gleichermassen unbemerkt als 0 durch (NaN ist truthy, ``si_old
    <= 0`` ist bei NaN ausserdem ``False`` — der Guard griff also gar
    nicht). ``_finite()`` (lokale Kopie oben, siehe deren Docstring)
    schliesst beide Fälle sauber auf ``None``.
    """
    if not finra_history or len(finra_history) < EARLINESS_TREND_MIN_FINRA_POINTS:
        return None
    pts = finra_history[:EARLINESS_TREND_MIN_FINRA_POINTS]
    si_new = pts[0].get("short_interest")
    si_old = pts[-1].get("short_interest")
    if not _finite(si_new) or not _finite(si_old) or si_old <= 0:
        return None
    return round((si_new - si_old) / si_old, 4)


def _compute_si_velocity_pub(finra_history: list | None,
                             entry_date: "date | None",
                             n_reports: int | None = None) -> float | None:
    """Look-Ahead-freie SI-Änderungsrate über die letzten N PUBLIZIERTEN Reports.

    Namensgebung: der ``_pub``-Suffix grenzt bewusst gegen das ältere
    Displayfeld ``finra_data.si_shares_per_day`` in ``generate_report.py`` ab
    (dort: absolute Shares/Tag über die volle FINRA-History, kein pub_date-
    Filter, rein Anzeige + KI-Boost). Beide Größen koexistieren; verschiedene
    Zwecke, verschiedene Formel, verschiedene Look-Ahead-Eigenschaften.

    Look-Ahead-KERNFILTER (Pflicht): berücksichtigt AUSSCHLIESSLICH Reports mit
    ``pub_date <= entry_date``. Ein Report, dessen ``pub_date`` NACH
    ``entry_date`` liegt, wird verworfen — auch wenn sein ``settlement_date``
    davor lag. Das ist der Zweck des ``finra_publication_date``-Fundaments
    (#408): FINRA-Reports werden ~7 Handelstage NACH Settlement öffentlich
    (Rule 4560), ein Backtest zum Entry-Datum darf nur nutzen, was zu
    diesem Zeitpunkt PUBLIZIERT war.

    ``finra_history`` ist sortiert neueste → älteste (siehe
    ``generate_report.get_finra_short_interest``). Jeder Eintrag trägt
    ``pub_date`` (ISO-String) neben ``settlement_date``. Alt-Einträge ohne
    ``pub_date``-Feld werden als NICHT eligible gewertet (konservativ, keine
    Guess-Rekonstruktion).

    Formel: relative Änderung ``(si_newest - si_oldest) / si_oldest`` über
    das N-Report-Fenster (default ``SI_VELOCITY_PUB_N_REPORTS`` aus config.py).
    Gerundet auf 4 Nachkommastellen (analog ``_compute_si_slope_5d``).

    None-Semantik STRIKT (keine 0.0-Overload — im Gegensatz zu
    ``max_gain_pct``/``max_drawdown_pct``):
      • ``finra_history`` fehlt/leer                           → None
      • ``entry_date`` ist None                                 → None
      • ``n_reports < 2`` (kein Rate berechenbar)               → None
      • < ``n_reports`` Einträge mit ``pub_date <= entry_date`` → None
      • ``si_newest``/``si_oldest`` fehlt oder nicht-endlich (NaN/Inf,
        Härtung 21.09.2026, analog ``_compute_si_slope_5d``)     → None
      • ``si_oldest <= 0`` (Division-Guard)                     → None

    LOOK-AHEAD-KONVENTION EINFROREN (analog ``entry_past_return_5d`` #402,
    ``days_to_earnings`` #404): dieses Feld ist REINE Analyse-/Outcome-
    Persistenz für die spätere si_velocity_pub-Edge-Auswertung. Es darf
    NIEMALS als Score-Feature/Filter-Kriterium aus dem Backtest-Field
    gelesen werden. Falls je live-scharfgeschaltet, MUSS der Score-Input
    aus dem Live-Enrichment-Dict ``s["finra_data"]["history"]`` berechnet
    werden — sonst Trainings-/Test-Overlap bei backgefüllten Alt-Records.
    """
    if n_reports is None:
        n_reports = SI_VELOCITY_PUB_N_REPORTS
    if entry_date is None or not finra_history or n_reports < 2:
        return None
    eligible: list[dict] = []
    for entry in finra_history:
        pub_iso = entry.get("pub_date")
        if not pub_iso:
            continue
        try:
            pub_d = datetime.strptime(pub_iso, "%Y-%m-%d").date()
        except (TypeError, ValueError):
            continue
        if pub_d <= entry_date:
            eligible.append(entry)
        if len(eligible) >= n_reports:
            break
    if len(eligible) < n_reports:
        return None
    si_new = eligible[0].get("short_interest")
    si_old = eligible[n_reports - 1].get("short_interest")
    if not _finite(si_new) or not _finite(si_old) or si_old <= 0:
        return None
    return round((si_new - si_old) / si_old, 4)


def _compute_rvol_buildup_5d(volumes_5d: list, avg_vol_20d: float | None) -> float | None:
    """Verhältnis Mittelwert-RVOL letzte 3 Tage / Mittelwert-RVOL erste 2 Tage.

    ``volumes_5d`` ist eine Liste der 5 Tagesvolumen (ältester → neuester).
    > 1 = Volumen baut auf (Earliness-Substrat), < 1 = abnehmend.
    ``None`` bei < 5 Werten, fehlendem/nicht-endlichem ``avg_vol_20d``,
    einem nicht-endlichen Element in ``volumes_5d`` oder Division-by-zero.

    NaN-Härtung (15.08.2026): der Guard war vorher ``avg_vol_20d <= 0``
    (positive Form) bzw. gar keine Prüfung auf die Listen-Elemente —
    ``nan <= 0`` ist ``False``, eine NaN im 20d-Schnitt oder in EINEM der
    5 Tagesvolumen lief also durch bis in ``round(nan, 3)`` = ``nan``
    statt des dokumentierten ``None``. ``_extract_hist_5d`` verwirft seit
    demselben Fix bereits jeden Tag mit NaN-Zelle — dieser Guard bleibt
    zusätzlich hart, falls der Helfer künftig mit anderen/dirty Inputs
    aufgerufen wird (Vertrags-Erfüllung unabhängig vom Aufrufer).
    """
    if (not volumes_5d
            or len(volumes_5d) < EARLINESS_TREND_LOG_WINDOW_DAYS
            or not _finite(avg_vol_20d)
            or avg_vol_20d <= 0
            or not all(_finite(v) for v in volumes_5d)):
        return None
    try:
        early_avg = sum(volumes_5d[:2]) / 2
        late_avg  = sum(volumes_5d[2:]) / 3
    except (TypeError, ValueError):
        return None
    rvol_early = early_avg / avg_vol_20d
    rvol_late  = late_avg / avg_vol_20d
    if not _finite(rvol_early) or rvol_early <= 0:
        return None
    result = rvol_late / rvol_early
    return round(result, 3) if _finite(result) else None


def _compute_vol_stability_5d(highs_5d: list, lows_5d: list,
                              closes_5d: list) -> float | None:
    """ATR-Range / Mittelwert-Close der letzten 5 Tage.

    Niedrig = stabile Preisrange (Coiled-Spring-Substrat). Niedrige Werte
    (z.B. 0.02 = 2 % Range) deuten auf Volatility-Compression hin.
    ``None`` bei unzureichenden Daten, einem nicht-endlichen Element
    in einer der drei Listen oder Division-by-zero.

    NaN-Härtung (15.08.2026): der Guard war vorher nur ``avg_close <= 0``
    (positive Form, ``nan <= 0`` ist ``False``) und prüfte die Listen-
    Elemente selbst gar nicht — eine NaN in ``highs_5d``/``lows_5d``/
    ``closes_5d`` (z.B. aus einer Datenlücke) lief bis in ``round(nan,
    4)`` = ``nan`` statt des dokumentierten ``None``.
    """
    w = EARLINESS_TREND_LOG_WINDOW_DAYS
    if (not highs_5d or not lows_5d or not closes_5d
            or len(highs_5d) < w or len(lows_5d) < w or len(closes_5d) < w
            or not all(_finite(v) for v in highs_5d)
            or not all(_finite(v) for v in lows_5d)
            or not all(_finite(v) for v in closes_5d)):
        return None
    try:
        ranges = [h - l for h, l in zip(highs_5d, lows_5d)]
        atr = sum(ranges) / w
        avg_close = sum(closes_5d) / w
    except (TypeError, ValueError):
        return None
    if not _finite(avg_close) or avg_close <= 0:
        return None
    result = atr / avg_close
    return round(result, 4) if _finite(result) else None


def _compute_coiled_spring_score(vol_stability: float | None,
                                 si_slope: float | None) -> float | None:
    """0..100 — Kombination niedrige Volatilität + positiver SI-Slope.

    Heuristische Kalibrierung (Caps via EARLINESS_TREND_*_CAP-Konstanten).
    Wird nach 14–30 Tagen Live-Daten neu kalibriert, sobald AUC-Vergleich
    gegen ``return_10d`` möglich. ``None`` bei fehlenden ODER nicht-
    endlichen Eingaben.

    NaN-Härtung (15.08.2026) — WICHTIGSTER Fix dieses PRs: der alte Guard
    ``vol_stability is None or si_slope is None`` lässt NaN durch
    (``nan is None`` ist ``False``). Das Symptom war NICHT der laute
    JSON-Crash, sondern ein STILLER Fake-Wert: ``max(0.0, 1.0 - min(nan,
    cap)/cap)`` löst sich wegen Pythons NaN-Vergleichslogik zu ``0.0``
    auf — ein Record, der laut Vertrag ``None`` (= „unbekannt") zeigen
    sollte, zeigte stattdessen einen plausibel aussehenden, aber
    erfundenen ``0.0``. ``_finite()`` (statt ``is None``) fängt NaN und
    Inf gleichermaßen ab, bevor die Arithmetik sie in eine falsche Zahl
    verwandeln kann.
    """
    if not _finite(vol_stability) or not _finite(si_slope):
        return None
    # Stability invertieren (niedrig = gut). Cap bei VOL_STAB_CAP (10 %),
    # darüber → 0 Punkte für die Stability-Komponente.
    stab_cap = EARLINESS_TREND_VOL_STAB_CAP
    stability_inv = max(0.0, 1.0 - min(vol_stability, stab_cap) / stab_cap)
    # Slope: nur positiv zählt. Cap bei SLOPE_CAP (20 %).
    slope_cap = EARLINESS_TREND_SI_SLOPE_CAP
    slope_norm = max(0.0, min(si_slope, slope_cap) / slope_cap) if si_slope > 0 else 0.0
    return round(stability_inv * slope_norm * 100, 1)


def _compute_score_delta_t1(scores) -> float | None:
    """``last − prev`` aus den Sparkline-Setup-Scores (raw, oldest→newest),
    geclampt auf ±15. ``None`` bei < 2 Werten oder nicht-konvertierbar.

    Entry-Modul-Vorarbeit (Shadow-Persist) — kein Score-/Push-Effekt.
    """
    if not scores or len(scores) < 2:
        return None
    try:
        delta = float(scores[-1]) - float(scores[-2])
    except (TypeError, ValueError):
        return None
    return round(max(-15.0, min(15.0, delta)), 2)


def _compute_anomaly_freshness(latest_ts_iso, now_dt) -> float | None:
    """``max(1 − age_h/72, 0)`` aus dem jüngsten Push-Timestamp eines Tickers.

    ``None`` nur wenn gar kein (parsebarer) Timestamp vorliegt (Ticker nie
    gepusht). Push älter als 72 h → ``0.0`` (legit-leer, kein None) — das ist
    das echte Gegenargument-Signal „kein frischer Anomalie-Push".

    Entry-Modul-Vorarbeit (Shadow-Persist) — kein Score-/Push-Effekt.
    """
    if not latest_ts_iso:
        return None
    try:
        ts = datetime.fromisoformat(latest_ts_iso)
    except (TypeError, ValueError):
        return None
    age_h = (now_dt - ts).total_seconds() / 3600.0
    return round(max(1.0 - age_h / 72.0, 0.0), 4)


def _compute_score_delta_t1_raw(scores) -> float | None:
    """UNGECAPPTE ``last − prev`` aus den Sparkline-Setup-Scores (raw,
    oldest→newest). ``None`` bei < 2 Werten oder nicht-konvertierbar.

    Twin-Feld zu ``_compute_score_delta_t1`` (29.05.2026): identische
    Quelle + Guard-Logik, aber OHNE ±15-Clamp. Grund: das geclampte
    ``score_delta_t1`` zensiert die rohe Verteilung (raw-Range −57…+30
    laut CLAUDE.md) und ist retroaktiv nicht rekonstruierbar
    (score_history pruned + Sparkline-Index-Drift). Dieses Roh-Feld
    macht die Cap-vs-Perzentil-Entscheidung ~30.06. ehrlich. Shadow-
    Persist — kein Score-/Push-Effekt.
    """
    if not scores or len(scores) < 2:
        return None
    try:
        delta = float(scores[-1]) - float(scores[-2])
    except (TypeError, ValueError):
        return None
    return round(delta, 2)


def _compute_anomaly_push_age_h(latest_ts_iso, now_dt) -> float | None:
    """ROHES Push-Alter in Stunden VOR der Decay-Transform.

    ``None`` nur wenn gar kein (parsebarer) Timestamp vorliegt — identische
    Guard-Logik wie ``_compute_anomaly_freshness``, aber ohne
    ``max(1 − age_h/72, 0)``-Decay + 0-Floor. Grund: das transformierte
    ``anomaly_freshness`` quetscht alles > 72 h auf 0.0 (ununterscheidbar
    von „exakt 72 h"); die push_history-FIFO (Cap 100) macht das rohe
    age_h retroaktiv unrekonstruierbar. Dieses Feld erhält den Rohwert
    für eine spätere Decay-Steilheit-Kalibrierung (~30.06.). Shadow-
    Persist — kein Score-/Push-Effekt.
    """
    if not latest_ts_iso:
        return None
    try:
        ts = datetime.fromisoformat(latest_ts_iso)
    except (TypeError, ValueError):
        return None
    age_h = (now_dt - ts).total_seconds() / 3600.0
    return round(age_h, 2)


def _build_backtest_extension(s: dict, pool_position: int, pool_size: int,
                              agent_signals: dict, *,
                              compute_sub_scores_fn, safe_float_fn,
                              latest_push_ts_by_ticker: dict | None = None,
                              now_dt=None,
                              material_8k: dict | None = None,
                              attention_wiki: dict | None = None,
                              ssr_restriction: dict | None = None,
                              entry_date: "date | None" = None,
                              fresh_ki: dict | None = None) -> dict:
    """Liefert das Schema-Erweiterungs-Dict (Bahn B) für einen Top-10-Eintrag.

    Felder, die retroaktiv NICHT rekonstruierbar sind:
      • Score-Komponenten + roher Pre-Smoothing-Score
      • Boni-Breakdown (combo, score-trend, agent-boost, perfect-storm, finra)
      • Pool-Kontext (Position + Größe — pool_member ist immer True für Top-10)
      • Source-Tracking aus den Fallback-Ketten

    Defaults:
      • Boni nicht aktiv  → 0.0  (Faktoren default 1.0)
      • Komponente nicht berechenbar → None  (NICHT 0)
      • Source unbekannt → "unknown"
    """
    sub = compute_sub_scores_fn(s) if s.get("short_float") is not None else None
    # KI-Score-Coverage-Fix (11.10.2026): fresh_ki hat Vorrang vor dem
    # (ggf. stale) s["ki_signal_score"]/s["ki_sentiment_source"] aus
    # apply_agent_boost — siehe Docstring-Absatz oben. Bei fresh_ki=None
    # (kein Fix-Lauf dieses Mal, oder Alt-Code-Pfad) exakt die alte Quelle.
    if fresh_ki is not None:
        _fresh_ki_score = fresh_ki.get("score")
        _fresh_ki_sentiment_source = fresh_ki.get("sentiment_source")
    else:
        _fresh_ki_score = s.get("ki_signal_score")
        _fresh_ki_sentiment_source = s.get("ki_sentiment_source")
    # Combo-Bonus aus den Bedingungen in score() rekonstruieren — Recompute
    # statt Refactor des autoritativen score()-Pfads.
    sf_val = safe_float_fn(s.get("short_float", 0))
    sr_val = safe_float_fn(s.get("short_ratio", 0))
    rv_val = safe_float_fn(s.get("rel_volume", 0))
    fd     = s.get("finra_data") or {}
    n_combo = sum([
        sf_val >= 30,
        sr_val >= 5,
        rv_val >= 2.0,
        fd.get("trend") == "up",
    ])
    combo_bonus = float(COMBO_BONUS) if n_combo >= 3 else 0.0
    # Perfect-Storm-Multiplikator: aus agent_signals.json pro Ticker (vom
    # KI-Agent persistiert in Bahn B). Default 1.0 wenn kein Signal vorhanden.
    sig = (agent_signals or {}).get(s["ticker"]) or {}

    # Earliness-Trend-Logging (prospektiv, KEIN Conviction-/Score-Effekt).
    # Vier optionale Felder + schema_version=4-Marker. Alle Werte None bei
    # unzureichenden Daten (< 5 FINRA-Punkte oder < 5 Trading-Tage).
    finra_hist = fd.get("history") or []
    hist_5d    = s.get("hist_5d") or []
    avg_vol_20 = s.get("avg_vol_20d") or 0
    volumes_5d = [d.get("volume", 0) for d in hist_5d]
    highs_5d   = [d.get("high",   0) for d in hist_5d]
    lows_5d    = [d.get("low",    0) for d in hist_5d]
    closes_5d  = [d.get("close",  0) for d in hist_5d]
    si_slope_5d   = _compute_si_slope_5d(finra_hist)
    rvol_buildup  = _compute_rvol_buildup_5d(volumes_5d, avg_vol_20)
    vol_stability = _compute_vol_stability_5d(highs_5d, lows_5d, closes_5d)
    coiled_spring = _compute_coiled_spring_score(vol_stability, si_slope_5d)

    # Entry-Score-Vorarbeit (PR vom 21.05.2026): zwei zusätzliche Felder fürs
    # spätere Entry-Timing-Modul (10.06.) — JETZT persistieren statt am
    # ~07.06., damit r10d-Outcomes bis zur Entry-AUC-Diagnose ~30.06. genug
    # Lag haben. Beide Felder sind LEGITIM-leer-tolerant (None möglich) und
    # bewusst NICHT in S10_MUSS_FIELDS — nur in S10_OBSERVED_FIELDS.
    _rv      = safe_float_fn(s.get("rel_volume"))
    _rv_yest = safe_float_fn(s.get("rel_volume_yesterday"))
    # Division-Guard analog _compute_rvol_buildup_5d. None bei fehlendem
    # Vortagswert ODER 0er-Nenner (frischer Ticker, kein Vortag).
    rvol_acceleration = (
        round(_rv / _rv_yest, 3)
        if (_rv > 0 and _rv_yest > 0)
        else None
    )

    # Entry-Modul-Vorarbeit (Shadow-Persist 25.05.2026) — kein Score-/Push-
    # Effekt, nur frühe Datensammlung. score_delta_t1 aus dem bereits am
    # Stock-Dict liegenden Score-Verlauf ``sparkline_view`` (apply_score_
    # smoothing läuft VOR dem Backtest-Append; chronologisch nach geparstem
    # Datum, [-1] = heute, [-2] = jüngster Vorlauf — Fix 11.11.2026, vorher
    # text-sortiert, open_item backtest-score-delta-t1-textsortierung).
    # anomaly_freshness aus dem per-Ticker durchgereichten jüngsten Push-
    # Timestamp (Snapshot zur Report-Zeit).
    _spark = s.get("sparkline_view") or {}
    score_delta_t1 = _compute_score_delta_t1(_spark.get("scores"))
    # Twin-Roh-Feld (29.05.2026): ungecappt, gleiche Quelle/Guard.
    score_delta_t1_raw = _compute_score_delta_t1_raw(_spark.get("scores"))
    _now = now_dt or datetime.now(timezone.utc)
    _latest_push_ts = (latest_push_ts_by_ticker or {}).get(s["ticker"])
    anomaly_freshness = _compute_anomaly_freshness(_latest_push_ts, _now)
    # Twin-Roh-Feld (29.05.2026): rohes Push-Alter h, vor Decay/0-Floor.
    anomaly_push_age_h = _compute_anomaly_push_age_h(_latest_push_ts, _now)

    # Entry-Timing-Score (Shadow-Mode, 06.06.2026) — rechnet + persistiert,
    # KEIN Push/KEINE Anzeige/KEIN Score-/Filter-Effekt. Logik in entry_score.py
    # (pure, stdlib). push_history_available = Map gefüllt (Option (c)): bei
    # leerer Map (agent_state.json fehlt/korrupt → {}) fällt anomaly raus statt
    # alle Scores fälschlich zu drücken; bei gefüllter Map zählt anomaly=None
    # als echte 0 ("nie gepusht"). Flag wird mitpersistiert → Ausfall-Tage am
    # 30.06. filterbar.
    push_history_available = bool(latest_push_ts_by_ticker)
    entry_score, entry_components, entry_n_components = (
        entry_score_module.compute_entry_score(
            anomaly_freshness, score_delta_t1, sig.get("uoa_atm_ratio"),
            rvol_buildup, si_slope_5d,
            push_history_available=push_history_available,
        )
    )

    return {
        "score_struct":         sub["struct"]   if sub is not None else None,
        "score_catalyst":       sub["catalyst"] if sub is not None else None,
        "score_timing":         sub["timing"]   if sub is not None else None,
        "score_raw":            round(float(s.get("score_raw") or 0), 2),
        "combo_bonus":          combo_bonus,
        "score_trend_bonus":    float(s.get("score_trend_bonus_pts") or 0.0),
        "agent_boost_factor":   float(s.get("agent_boost_factor") or 1.0),
        "perfect_storm_mult":   float(sig.get("combo_mult") or 1.0),
        "finra_bonus":          float(s.get("finra_bonus_pts") or 0.0),
        "pool_member":          True,
        "pool_position":        int(pool_position),
        "pool_size":            int(pool_size),
        "short_float_source":   s.get("short_float_source") or "unknown",
        "si_trend_source":      fd.get("si_trend_source") or "unknown",
        # Earliness-Trend-Logging (Schema v4 — kumulativ: v1 Original,
        # v2 Bahn B, v3 Bahn A2, v4 jetzt). Alte Einträge ohne diese
        # Felder bleiben unverändert (kein Backfill).
        "si_trend_5d_slope":      si_slope_5d,
        "rvol_buildup_5d":        rvol_buildup,
        "vol_stability_5d":       vol_stability,
        "coiled_spring_score":    coiled_spring,
        # Entry-Score-Vorarbeit (21.05.2026): RVOL-Acceleration + UOA-ATM-
        # Ratio aus dem KI-Agent-Signal-Dict. Beide LEGITIM-leer (None bei
        # fehlendem Vortagswert bzw. nicht-monitored Ticker). Schema-additiv,
        # kein backtest_schema_version-Bump.
        "rvol_acceleration":      rvol_acceleration,
        "uoa_atm_ratio":          sig.get("uoa_atm_ratio"),
        # Entry-Modul-Vorarbeit (Shadow-Persist 25.05.2026): zwei Felder
        # früh sammeln für die Entry-AUC ~30.06. Beide leer-tolerant
        # (None möglich). Schema-ADDITIV — KEIN v4→v5-Bump: der
        # S10-v4-Filter (health_check._s10_load_v4_entries, == 4) würde
        # neue Einträge sonst aus der Überwachung ausschließen.
        #   score_delta_t1:    aus s["sparkline_view"]["scores"] (heute − Vorlauf, ±15)
        #   anomaly_freshness: aus push_history-ts (max(1−age_h/72, 0))
        "score_delta_t1":         score_delta_t1,
        "anomaly_freshness":      anomaly_freshness,
        # Twin-Roh-Felder (Shadow-Persist 29.05.2026) für die ehrliche
        # Cap-vs-Perzentil-Auswertung ~30.06. Beide ungecappt/un-
        # transformiert, leer-tolerant (None). Schema-ADDITIV — KEIN
        # v4→v5-Bump (S10-Loader filtert == 4). Bestehende geclampte/
        # transformierte Twins (score_delta_t1 / anomaly_freshness)
        # bleiben unverändert.
        "score_delta_t1_raw":     score_delta_t1_raw,
        "anomaly_push_age_h":     anomaly_push_age_h,
        # Cost-to-Borrow-Persistenz (01.06.2026): CTB fließt seit #292
        # (iBorrowDesk) in den Setup-Score (Katalysator-Bonus), wurde aber
        # nicht ins backtest_history geschrieben → CTB-Edge-Auswertung
        # ~30.06. unmöglich. s["cost_to_borrow"] ist zum Schreibzeitpunkt
        # gesetzt (Borrow-Loop generate_report.py:15951 läuft vor dem
        # Append, identische top10-Dict-Objekte). LEGITIM-leer (None bei
        # Smallcaps ohne iBorrowDesk-Eintrag bzw. nicht-US-Ticker im
        # <3-Safety-Net-Fallback). Reiner Persist-Read, KEIN Score-Effekt.
        # Schema-ADDITIV — KEIN v4→v5-Bump (S10-Loader filtert == 4).
        # utilization bewusst NICHT mitpersistiert (keine Gratis-Quelle,
        # fließt nicht in den Score — fokussiert auf CTB).
        "cost_to_borrow":         s.get("cost_to_borrow"),
        # Entry-Timing-Score (Shadow-Mode 06.06.2026) — rechnet + persistiert,
        # KEIN Push/KEINE Anzeige/KEIN Score-/Filter-Effekt. Re-Norm-Aggregat
        # (Option B) der 5 normalisierten Komponenten (entry_score.py).
        # entry_components ist das Sub-Dict der 5 normalisierten Werte (0–100
        # oder None); entry_n_components = Anzahl eingehender Komponenten (0–5,
        # für die 30.06.-Frage „treffen dünne Scores schlechter?").
        # push_history_available (Option (c)): False = agent_state-leere Map
        # (Daten-Ausfall, anomaly fiel raus) → Ausfall-Tage 30.06. filterbar.
        # Schema-ADDITIV — KEIN v4→v5-Bump (S10-Loader filtert == 4).
        "entry_score":             entry_score,
        "entry_components":        entry_components,
        "entry_n_components":      entry_n_components,
        "push_history_available":  push_history_available,
        # KI-/Monster-Edge-Persistenz (11.06.2026): zwei additive Felder für
        # die 30.06.-Auswertung, ob der KI-Pfad eigenständigen Edge trägt.
        #   monster_score:    KI-×1.20/×0.80-Transform des Setup-Scores
        #                     (apply_monster_score, gen 3396). Zum Append-Zeit
        #                     IMMER gesetzt für Top-10, aber auf Alt-Einträgen
        #                     ABWESEND → leer-tolerant (None) → nur S10_OBSERVED,
        #                     KEIN MUSS-/LAG-Check.
        #   ki_signal_score:  roher ki_agent-Score (apply_agent_boost, gen 2937),
        #                     ODER — ab 11.10.2026, wenn ``fresh_ki`` übergeben
        #                     wird — der synchron im selben postclose-Lauf GENAU
        #                     für diesen Ticker frisch berechnete Wert (KI-Score-
        #                     Coverage-Fix, siehe ki_signal_ts weiter unten).
        #                     LEGITIM None, wenn weder ein agent_signals-Eintrag
        #                     noch ein Fresh-Wert vorliegt → nur S10_OBSERVED.
        # Schema-ADDITIV — KEIN v4→v5-Bump (S10-Loader filtert == 4). KEIN
        # Push/keine Anzeige/kein Score-/Filter-Effekt (reiner Persist-Read).
        "monster_score":           (round(float(s.get("monster_score")), 2)
                                     if s.get("monster_score") is not None
                                     else None),
        "ki_signal_score":         (round(float(_fresh_ki_score), 2)
                                     if _fresh_ki_score is not None
                                     else None),
        # LLM-Fallback-Provenienz (16.07.2026): "llm" | "keyword" | "none" —
        # markiert, ob der ki_signal-News-Anteil vom Claude-Haiku-Call oder vom
        # Keyword-Fallback stammt (ANTHROPIC_API_KEY fehlt / Timeout / Parse).
        # Adressiert den ki_signal-Re-Test-Confound (Sample-Heterogenität, 15.07.:
        # LLM- vs. Keyword-gescorte News nicht unterscheidbar). Von
        # apply_agent_boost aufs Stock-Dict gesetzt (gen ~3226); hier read-through
        # in den Record — ODER (ab 11.10.2026) aus ``fresh_ki`` (dieselbe
        # Fresh-Berechnung wie ki_signal_score oben, konsistente Quelle).
        # LEGITIM None auf Alt-Records (forward-only, rückwirkend NICHT
        # rekonstruierbar) → nur S10_OBSERVED, KEIN MUSS/LAG. String, kein Round.
        # KEIN Push/keine Anzeige/kein Score-/Filter-Effekt (reiner Persist-Read).
        "ki_sentiment_source":     _fresh_ki_sentiment_source,
        # KI-Score-Coverage-Fix (11.10.2026): UTC-ISO-Zeitstempel, WANN der
        # Fresh-Versuch für ki_signal_score diesen Lauf stattfand — gesetzt
        # IMMER wenn ``fresh_ki`` übergeben wurde (auch bei score=None, d.h.
        # der Versuch schlug für diesen Ticker fehl — ehrliches "versucht,
        # aber kein Wert", kein stilles Weglassen). None, wenn gar kein
        # Fresh-Versuch lief (Alt-Record vor diesem Fix ODER premarket-Pfad,
        # der diese Funktion nie mit fresh_ki aufruft). Populations-Marker
        # für einen späteren KI-Freeze (siehe SESSION_HANDOVER.md).
        "ki_signal_ts":            fresh_ki.get("ts") if fresh_ki else None,
        # KI-Schatten v2 (Variante 0, Easy-Entscheid 06.12.2026): stilles Feld,
        # nur aus fresh_ki (Postclose). Kein Score/Boost/Auswahl/Anzeige/Push.
        # v1_agent und v2 stammen aus DEMSELBEN fresh_ki-Eintrag (derselbe
        # frische Postclose-Lauf, Zeitstempel = ki_signal_ts; v1 Stichwort-Weg
        # ohne Haiku, nur v2 mit Haiku, Weg A 14.12.); kein Rückfall auf agent_signals.
        "ki_signal_score_v1_agent": (fresh_ki.get("score") if fresh_ki else None),
        "ki_signal_score_v2":      (fresh_ki.get("score_v2") if fresh_ki else None),
        "ki_v2_quelle":            (fresh_ki.get("v2_quelle") if fresh_ki else None),
        "ki_v2_grund":             (fresh_ki.get("v2_grund") if fresh_ki
                                    else "kein_fresh_ki"),
        # Conviction-Edge-Persistenz (28.06.2026, VORWÄRTS-ERHEBUNG):
        # additive zwei Felder für die spätere Edge-Validierung der
        # Conviction-Achse (Cockpit-Donut, ≥75-Push-Gating). Setzt voraus,
        # dass apply_conviction_scores(top10, ...) VOR dem Append-Aufruf
        # gelaufen ist (Reihenfolge-Tausch generate_report.py: Conviction-
        # Block VOR _append_backtest_entries). Bei Alt-Records ohne das
        # Feld bleibt der Reader-Default None — alle Konsumenten sind
        # .get(...)-tolerant.
        #   conviction_score:      0..100, Komposit aus 4 Komponenten
        #                          (setup 33 / earliness 28 / anomaly 28 /
        #                          regime 11, siehe compute_conviction_score).
        #   conviction_components: {setup, earliness, anomaly, regime} —
        #                          Sub-Objekt mit jeder Komponente einzeln.
        # Schema-ADDITIV — KEIN v4→v5-Bump (S10-Loader filtert == 4). KEIN
        # Push/keine Anzeige/kein Score-/Filter-Effekt (reiner Persist-Read).
        # S10-DISZIPLIN (Guardian-Korrektur 28.06.): beide Felder MÜSSEN in
        # S10_OBSERVED_FIELDS (Whitelist bekannter Felder) — sonst feuert
        # _s10_check_unknown_fields ab dem ersten Record mit diesen Feldern
        # ein dauerhaftes WARN. OBSERVED-Eintrag betrifft Alt-Records NICHT
        # (kein min_n/lag-Check, nur Auto-Detect-Suppression). NICHT in
        # S10_MUSS_FIELDS/_LAG_FIELDS: dort würde wegen der None-Belegung
        # auf Alt-Einträgen tatsächlich ein false-positive feuern. Präzedenz:
        # monster_score/ki_signal_score sind im selben OBSERVED-Block.
        "conviction_score":        (
            round(float(_cv.get("score")), 2)
            if isinstance(_cv := s.get("conviction"), dict)
               and _cv.get("score") is not None
            else None
        ),
        "conviction_components":   (
            {
                "setup":     _cvc.get("setup"),
                "earliness": _cvc.get("earliness"),
                "anomaly":   _cvc.get("anomaly"),
                "regime":    _cvc.get("regime"),
            }
            if isinstance(s.get("conviction"), dict)
               and isinstance(_cvc := (s.get("conviction") or {}).get("components"), dict)
            else None
        ),
        # Hypothese-A-Vorbau (05.07.2026, VORWÄRTS-ERHEBUNG, Stufe A):
        # 5-Trading-Day-Past-Return VOR Entry, aus Adj-Close beidseitig
        # (Split-Konsistenz). Zähler cur_close und Nenner
        # close_5td_before_entry stammen aus derselben yfinance
        # auto_adjust=True-Fetch (_hist_stats in generate_report.py:980).
        # Reine Analyse-/Outcome-Persistenz für die Reversal-Entry-
        # Auswertung „führt schwacher Past-Return zu stärkerem Forward-
        # Return?" — KEIN Score-/Filter-/Push-/Anzeige-Effekt.
        # Look-Ahead-Konvention (KRITISCH, siehe _compute_entry_past_return_5d-
        # Docstring): falls je live-scharfgeschaltet, MUSS der Score-Input
        # aus dem Live-Enrichment-Dict s["close_5td_before_entry"] gelesen
        # werden — NIE aus diesem Backfill-Field. Sonst Trainings-/Test-
        # Overlap bei rückwärts backgefüllten Alt-Records.
        # Schema-ADDITIV — KEIN v4→v5-Bump (S10-Loader filtert == 4). S10-
        # Disziplin: MUSS in S10_OBSERVED_FIELDS, NICHT in MUSS/LAG (None
        # legitim bei IPO < 6 Bars vor Entry).
        "entry_past_return_5d":    _compute_entry_past_return_5d(
            s.get("price"),
            s.get("close_5td_before_entry"),
        ),
        # Katalysator-Vorbau (05.07.2026, Stufe A — Hypothese H5): Kalendertage
        # bis zum nächsten AM Report-Tag bekannten Earnings-Termin. Snapshot
        # aus dem Live-Enrichment (``s["earnings_days"]``, gesetzt in Step 3c
        # von ``generate_report.py:16502-16540`` via EarningsWhispers-Override
        # bzw. yfinance-Fallback zu ``get_earnings_date``). Rohwert = Anzahl
        # KALENDERTAGE (`(edate - _today_et).days` in Zeile 16514) — konsistent
        # zum Live-Score-Konsumenten ``_compute_sub_scores`` (Z. 3746-3749,
        # Bucket-Schwellen ≤7 / ≤14). Handelstage würden Divergenz zum Live-
        # Score-Feld erzeugen und wären inkonsistent — daher Kalender.
        #
        # Point-in-time-Sauberkeit (Look-Ahead ausgeschlossen): Der Fetch läuft
        # AM Report-Tag; die Quelle (EarningsWhispers-Cache / yfinance.calendar)
        # kann keinen später-angekündigten Termin liefern, den es zum Fetch-
        # Zeitpunkt noch nicht gab. Der Wert ist der AM Entry-Tag bekannte
        # nächste Termin. Bei späterer Revision (Firma verschiebt Datum) bleibt
        # der Backtest-Snapshot AM Report-Tag → korrekt für die Frage „hat der
        # Score die AM Entry-Tag erwartete Earnings-Nähe berücksichtigt?".
        #
        # None-Semantik: legitim None bei fehlendem Earnings-Kalender (kein
        # Coverage bei EarningsWhispers UND yfinance leer; z. B. Micro-Caps
        # ohne öffentliche Earnings-Termine, ETFs). Auswertung filtert None.
        #
        # Look-Ahead-Konvention EINFROREN (analog entry_past_return_5d
        # aus PR #402): reine Analyse-/Outcome-Persistenz. NIEMALS als Score-
        # Feature/Filter-Kriterium in score()/_compute_sub_scores/score_bonus/
        # Push-Gating lesen. Live-Score liest bereits ``s["earnings_days"]``
        # aus dem Enrichment-Dict — dieser Pfad bleibt der KANONISCHE Score-
        # Read. Bei künftigem Score-Bau: aus Live-Enrichment, NIE aus dem
        # Backtest-Field days_to_earnings (sonst Trainings-/Test-Overlap).
        # Backfill der Alt-Records **STRUKTURELL NICHT MÖGLICH** — heutiger
        # Fetch liefert aktuelle Termine, nicht die vom damaligen Report-Tag.
        # Nur Vorwärts-Erhebung.
        #
        # S10-Klassifikation: MUSS in S10_OBSERVED_FIELDS (Lehre #388), NICHT
        # in MUSS/LAG (None legitim). Schema bleibt v4 (additiv, KEIN Bump).
        "days_to_earnings":        (
            int(s.get("earnings_days"))
            if s.get("earnings_days") is not None
            else None
        ),
        # si_velocity_pub (PR-3, 09.07.2026 — VORWÄRTS-ERHEBUNG, Look-Ahead-frei):
        # Relative Änderungsrate des Short Interest über die letzten
        # SI_VELOCITY_PUB_N_REPORTS (=3) PUBLIZIERTEN Reports vor entry_date.
        # Der ``_pub``-Suffix grenzt bewusst gegen das ältere Displayfeld
        # ``finra_data.si_shares_per_day`` in generate_report.py ab (dort: absolute
        # Shares/Tag über die volle FINRA-History, KEIN pub_date-Filter —
        # bleibt unverändert). Beide Größen koexistieren.
        #
        # Look-Ahead-Filter (Kern-Zweck): NUR Reports mit ``pub_date <=
        # entry_date`` — Reports, deren pub_date nach entry_date liegt,
        # werden ausgeschlossen, auch wenn ihr Settlement davor lag.
        # ``pub_date`` stammt aus der FINRA-history (PR #408, live via
        # ``scripts.business_days`` in generate_report — hier reiner Read,
        # kein Import: settlement + 7 Handelstage, holiday-robust dank #407
        # Karfreitag).
        #
        # Formel: ``(si[0] - si[N-1]) / si[N-1]`` (dimensionslos, gerundet
        # 4 Stellen). None bei < N eligible Reports, fehlendem entry_date,
        # oder si_oldest <= 0.
        #
        # LEGITIM leer (None) bei jungen Tickern mit < 3 SI-Reports oder
        # Tickern ohne FINRA-Coverage → nur OBSERVED, KEIN MUSS/LAG-Check.
        #
        # Look-Ahead-Konvention EINFROREN (analog entry_past_return_5d
        # #402, days_to_earnings #404): dieses Feld darf NIEMALS als
        # Score-Feature aus dem Backtest-Field gelesen werden — Live-
        # Score-Reads MÜSSEN aus ``s["finra_data"]["history"]`` neu
        # berechnen. Schema bleibt v4 (additiv, KEIN Bump).
        "si_velocity_pub":         _compute_si_velocity_pub(
            (s.get("finra_data") or {}).get("history"),
            entry_date,
        ),
        # Materielle-8-K-Sammelfeld (§6c, 19.07.2026, VORWÄRTS-ERHEBUNG,
        # forward-only): pro-Ticker vorab gesammeltes Wrapper-Dict
        # {collected, reason, cik, truncated, events[]} mit den point-in-time-
        # sauber gesammelten materiellen 8-K aus SEC-EDGAR. In DEMSELBEN
        # Record wie score (co-existent → corr(feature,score) auswertbar).
        # ``material_8k`` ist None wenn MATERIAL_8K_ENABLED=False ODER der
        # Ticker nicht in der Sammel-Liste war (Re-Run-Dedup) → Feld=None
        # (reader-tolerant). REINE Analyse-/Outcome-Persistenz, KEIN Score-/
        # Filter-/Push-/Anzeige-Effekt → nur S10_OBSERVED, KEIN MUSS/LAG.
        # Look-Ahead-Konvention EINGEFROREN (analog entry_past_return_5d):
        # NIEMALS als Score-Feature lesen. Schema bleibt v4 (additiv).
        "material_8k_events":      material_8k,
        # attention_wiki (24.07.2026): Wikipedia-Pageviews Attention-Wrapper.
        # None wenn WIKI_ATTENTION_ENABLED=False ODER Ticker nicht in der
        # Sammel-Liste (Re-Run-Dedup) → Feld=None (reader-tolerant). REINE
        # Analyse-/Outcome-Persistenz, KEIN Score-/Filter-/Push-Effekt → nur
        # S10_OBSERVED. `null` ≠ `0` (substrate=none → alle views null).
        # Look-Ahead-Konvention EINGEFROREN: NIEMALS als Score-Feature lesen.
        "attention_wiki":          attention_wiki,
        # ssr (28.07.2026, VORWÄRTS-ERHEBUNG, forward-only): Rule-201-Short-
        # Sale-Restriction-Wrapper {collected, reason, source, restricted_t,
        # triggered_today, carry_over, trigger_date, trigger_time_et, end_date,
        # rescinded_date, fetched_at, source_latest_trigger}, EINMAL zum Entry-
        # Tag T aus dem postclose-finalen Cboe-Stand eingefroren (kein Rolling).
        # None wenn SSR_RESTRICTION_ENABLED=False ODER Ticker nicht in der Sammel-Liste
        # (Re-Run-Dedup) → reader-tolerant; Zustandsfelder None bei Fetch-Fail
        # (unbekannt ≠ False). carry_over (Trigger==voriger Handelstag) vs.
        # triggered_today (Trigger==T) explizit getrennt (Rule 201 spannt
        # T-1→T). REINE Analyse-/Outcome-Persistenz, KEIN Score-/Filter-/Push-/
        # Anzeige-Effekt → nur S10_OBSERVED. Look-Ahead-Konvention EINGEFROREN:
        # NIEMALS als Score-Feature lesen. Schema bleibt v4 (additiv).
        "ssr_restriction":     ssr_restriction,
        # source_pools (25.07.2026, VORWÄRTS-ERHEBUNG): sortierte, deduplizierte
        # LISTE der granularen Kandidaten-Herkunfts-Pools (Vokabular SOURCE_POOL_*
        # in config.py), aus denen der Ticker beim Sammeln stammte. Direkt vom
        # Stock-Dict gelesen (die Candidate-Identität überlebt candidates→pool→
        # enriched→top10 in-place via c.update()). ``sorted(set(...))`` =
        # deterministisch (stabile Golden/Diffs) + Merge-Dedup-Sicherung. Leere/
        # fehlende Herkunft → [] (reader-tolerant; Alt-Records vor diesem PR
        # tragen den Key gar nicht). REINE DESKRIPTIVE Entry-Zeit-Provenienz,
        # KEIN Score-/Filter-/Ranking-Effekt → nur S10_OBSERVED. Schema v4.
        "source_pools":            sorted(set(s.get("source_pools") or [])),
        "backtest_schema_version": 4,
    }


# ── Gewinn-Felder (Easy-Entscheid 14.11.2026, forward-only, S10_OBSERVED) ────
# Zwei ADDITIVE Felder je neuem Backtest-Eintrag. REINE Analyse-Persistenz —
# KEIN Score-/Filter-/Push-/Anzeige-Effekt; NIEMALS als Score-Feature lesen
# (Look-Ahead-Konvention wie entry_past_return_5d). Schema bleibt v4.
#   • earnings_surprise_pit: die Gewinn-Überraschung so, wie sie zum Laufzeit-
#     punkt vorliegt (Wert = Karten-Wert, Quelle, Quartalsende, Abrufzeit) plus
#     das jüngste 8-K Item 2.02 (acceptance <= Report-Zeitpunkt) als Datum des
#     LETZTEN Gewinn-Termins. Unbekannt ≠ 0 (None + Grund).
#   • material_8k_events_14d: zweites 8-K-Fenster, 14 Kalendertage, gleiche
#     item_codes/Point-in-time-Regel; ``material_8k_events`` bleibt unverändert.
_EARNINGS_PIT_NOT_FETCHED = {
    "collected": False, "reason": "nicht_abgefragt", "quelle": None,
    "abgerufen_utc": None, "surprise_pct": None, "beat": None,
    "eps_actual": None, "eps_estimate": None, "quartalsende": None,
    "neuestes_quartalsende": None, "methodik": None,
}


def _build_earnings_fields(s: dict, m8k_extras: dict | None,
                           material_8k_enabled: bool) -> dict:
    """Pure: ``{"earnings_surprise_pit": …, "material_8k_events_14d": …}``.

    ``s["earnings_surprise_record"]`` kommt aus ``generate_report.
    get_earnings_surprise_full`` (nur US-Top-10 abgefragt; sonst Grund
    ``nicht_abgefragt``). ``m8k_extras`` aus ``material_8k.
    collect_material_8k_events(extras_out=…)`` — None, wenn der Ticker in
    diesem Lauf nicht gesammelt wurde (Re-Run-Dedup) oder 8-K aus ist.
    Deterministisch: gleiche Eingabe → gleiches Dict (keine Uhr hier).
    """
    rec = s.get("earnings_surprise_record")
    pit = dict(rec) if isinstance(rec, dict) else dict(_EARNINGS_PIT_NOT_FETCHED)
    if not material_8k_enabled:
        pit["letzter_termin_8k"] = None
        pit["letzter_termin_8k_grund"] = "edgar_aus"
        window = None
    elif not isinstance(m8k_extras, dict):
        pit["letzter_termin_8k"] = None
        pit["letzter_termin_8k_grund"] = "edgar_nicht_gesammelt"
        window = None
    else:
        last = m8k_extras.get("last_2_02")
        pit["letzter_termin_8k"] = (
            {"acceptance_datetime": last.get("acceptance_datetime"),
             "accession": last.get("accession")}
            if isinstance(last, dict) else None)
        if last is None:
            pit["letzter_termin_8k_grund"] = (
                m8k_extras.get("reason") or "kein_2_02_in_recent")
        else:
            pit["letzter_termin_8k_grund"] = None
        window = m8k_extras.get("window")
    return {"earnings_surprise_pit": pit, "material_8k_events_14d": window}


def _earnings_fields_log_line(entries: list[dict]) -> str:
    """Log-Beleg der Herkunft (Zählungen über die in DIESEM Lauf angehängten
    Einträge, keine Werte)."""
    n = len(entries)
    n_sp = sum(1 for e in entries
               if (e.get("earnings_surprise_pit") or {}).get("surprise_pct") is not None)
    n_lt = sum(1 for e in entries
               if (e.get("earnings_surprise_pit") or {}).get("letzter_termin_8k"))
    n_w = sum(1 for e in entries
              if (e.get("material_8k_events_14d") or {}).get("collected"))
    return (f"[earnings_fields] {n} neue Einträge: Überraschung {n_sp}/{n} "
            f"(Quelle yfinance earnings_history), letzter 8-K-2.02-Termin "
            f"{n_lt}/{n} (SEC submissions), 8-K-14T gesammelt {n_w}/{n}")


# ── Vintage-Guard (M1) — Backtest-Append-Schutz gegen stale Captures ────────
# Empirie 09.06.2026: 11/11 Cluster-Tage entstanden durch PRE-OPEN-Runs, die
# vor Session-Schluss des report_date die Vortags-Bar capturen und via
# existing_keys einfrieren. Gate: appende nur wenn (1) now_et >= report_date@
# 16:20 ET UND (2) die captured Tagesbar (s["bar_date"]) auf report_date
# datiert ist. REIN Backtest-Append — score_history/app_data/Pushes unberührt.
# Fix 04.11.2026: Grenze (1) ist ``trading_date.US_CLOSE_FINAL_ET`` (16:20 ET,
# finaler Schlusskurs) statt einer eigenen 16:00-Kopie — dieselbe Quelle wie
# ``trading_date.us_session_state`` / ``scripts/resolve_run_phase.py``.
_VINTAGE_GUARD_LOG = "vintage_guard_log.jsonl"
_VINTAGE_EASTERN   = ZoneInfo("America/New_York")
_VINTAGE_MKT_OPEN  = time(9, 30)
_VINTAGE_MKT_CLOSE = trading_date.US_CLOSE_FINAL_ET


def _vintage_gate_decision(report_date: str, bar_date, now_et: datetime
                           ) -> tuple[str, str]:
    """PURE Vintage-Guard-Entscheidung — env-frei, deterministisch.

    Returnt ``(action, reason)`` mit ``action`` ∈ {``"append"``, ``"skip"``}.

    - ``report_date``: ``dd.mm.yyyy``-String (wie persistiert).
    - ``bar_date``: ISO-String ``yyyy-mm-dd`` der captured Tagesbar, oder None.
    - ``now_et``: tz-aware ET-Zeitpunkt des Runs.

    Logik (Zeit zuerst, dann Bar-Datum):
    - ``now_et < report_date@16:20 ET`` (``_VINTAGE_MKT_CLOSE`` =
      ``trading_date.US_CLOSE_FINAL_ET``) → skip (``pre_open`` falls vor
      Markt-Open bzw. report_date noch nicht erreicht, sonst ``before_close``).
    - ``now_et >= 09:30 ET des Folgehandelstags`` nach report_date → skip
      (``after_window``, Variante A 14.11.2026).
    - Zeit OK, ``bar_date`` fehlt/unparsbar → **append** (Missing-Regel,
      konservativ: lieber unsicherer Eintrag als stiller Datenverlust).
    - Zeit OK, ``bar_date != report_date`` → skip (``holiday_or_prior_bar``).
    - Sonst → append (``ok``).
    Garbage-report_date → append (``no_report_date``) — kein Gate ohne Datum.
    Datumsvergleich strikt auf ``date``-Objekten (kein String-Vergleich).
    """
    try:
        rd = datetime.strptime(report_date, "%d.%m.%Y").date()
    except (TypeError, ValueError):
        return "append", "no_report_date"
    rd_close = datetime(rd.year, rd.month, rd.day,
                        _VINTAGE_MKT_CLOSE.hour, _VINTAGE_MKT_CLOSE.minute,
                        tzinfo=_VINTAGE_EASTERN)
    if now_et < rd_close:
        if now_et.date() < rd or now_et.time() < _VINTAGE_MKT_OPEN:
            return "skip", "pre_open"
        return "skip", "before_close"
    # Fenster-Ende (Variante A, 14.11.2026): ab 09:30 ET des Folgehandelstags
    # nach report_date kein Append mehr (Werte des neuen Handelstags). Für
    # Läufe vor Mitternacht ET nie erreicht (report_date = heute).
    if now_et >= trading_date.postclose_window_end(rd, US_MARKET_HOLIDAYS):
        return "skip", "after_window"
    if bar_date is None:
        return "append", "missing_bar"
    try:
        bd = datetime.strptime(str(bar_date), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return "append", "missing_bar"
    if bd != rd:
        return "skip", "holiday_or_prior_bar"
    return "append", "ok"


def _log_vintage_skip(report_date: str, bar_date, now_et: datetime | None,
                      reason: str, ticker_count: int) -> None:
    """Append-only-Beobachtungs-Log nach ``vintage_guard_log.jsonl`` (eigene
    Datei, vom Digest/health_check NICHT gelesen — reines Sicherheitsnetz).
    ``now_utc`` MIT geloggt: ein Skip um ~22:xx UTC (Post-Close) mit
    Vortags-Bar ist VERDÄCHTIG (Bar-Lag-False-Skip eines legitimen Runs) und
    so im Log unterscheidbar vom harmlosen ~04:xx-UTC-Pre-Open-Skip.
    Fail-soft: Schreibfehler werden geloggt, nie re-raised."""
    try:
        rec = {
            "ts_utc":       datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "report_date":  report_date,
            "bar_date":     bar_date,
            "now_et":       now_et.isoformat() if now_et is not None else None,
            "now_utc":      (now_et.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                             if now_et is not None else None),
            "reason":       reason,
            "ticker_count": ticker_count,
            "schema_v":     1,
        }
        with open(_VINTAGE_GUARD_LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError as exc:
        log.warning("vintage_guard_log Schreibfehler — übersprungen: %s", exc)


def _round_finite_or_none(value, ndigits: int, safe_float_fn) -> float | None:
    """``round(v, ndigits)`` über ``safe_float_fn`` — NaN/Inf/None/fehlend
    -> ``None`` (NICHT 0).

    Ersetzt das frühere ``round(float(s.get(X) or 0), N)``-Muster im
    Backtest-Schreibpfad (Diagnose 21.09.2026): ``or 0`` lässt ein
    numerisches NaN unbemerkt durch (NaN ist in Python truthy), das
    kanonische ``backtest_history.json`` bekam dadurch eine stille,
    falsche Null statt eines ehrlichen "unbekannt" — genau die Asymmetrie,
    die an anderer Stelle bereits als ``_finite()``/``_safe_float()``-
    Härtung dokumentiert ist (siehe NaN-Dichtigkeit-Sektion CLAUDE.md).
    ``safe_float_fn`` ist die ECHTE, injizierte ``generate_report._safe_float``
    (math.isfinite-Check) — keine lokale Neuimplementierung. Ein echtes
    0.0 bleibt unverändert 0.0 (kein Overload — nur Nicht-Endliches/
    Fehlendes wird zu None)."""
    v = safe_float_fn(value, None)
    return round(v, ndigits) if v is not None else None


def _final_window(df, edate, final_cut, n: int = 11):
    """Rolling-Fenster für max_gain_pct/max_drawdown_pct: Zeilen ab dem
    Entry-Tag, aber NUR finale Tageszeilen (Datum ``<= final_cut`` =
    ``trading_date.last_final_close_date(jetzt)``), davon die ersten ``n``.
    Eine laufende Tageszeile (heute vor 16:20 ET) zählt nicht — ihr
    Hoch/Tief ist noch nicht endgültig (Fix 03.11.2026, gleiche Regel wie
    #647). Die Produktion übergibt seit 27.12.2026 als ``final_cut`` die
    ENDGÜLTIG-Grenze (``last_settled_close_date``, siehe
    ``_apply_rolling_window``). Pure; arbeitet mit jedem DataFrame, dessen ``index.date`` die
    Tagesdaten liefert."""
    mask = [(d >= edate and d <= final_cut) for d in df.index.date]
    return df[mask].iloc[:n]


def _apply_rolling_window(e: dict, df, edate: date, final_cut: date, *,
                          settled: bool = False) -> tuple[bool, bool]:
    """Rechnet max_drawdown_pct/max_gain_pct(+_net) eines Eintrags aus den
    finalen Tageszeilen D..Tag 10 neu (``_final_window``) und setzt
    ``rolling_window_n``. Pure bis auf das Schreiben in ``e``; keine Uhrzeit,
    kein Netz — gleiche Kursdaten + gleicher ``final_cut`` → gleiche Werte.
    Returnt ``(drawdown_gesetzt, max_gain_gesetzt)``.

    Nie mit einem KÜRZEREN Fenster überschreiben als zuletzt (Datenlücke im
    Abruf darf ein schon längeres Fenster nicht zurückdrehen).

    ``settled=True`` (Produktion seit dem Fix "Tag 10 endgültig", open_item
    rolling-tag10-nicht-endgueltig): der Aufrufer übergibt als ``final_cut``
    die ENDGÜLTIG-Grenze (``trading_date.last_settled_close_date``, Close von
    Tag X ab 07:00 ET des Folgetags). Erreicht das Fenster so 11 vollständige
    Zeilen, bekommt der Eintrag ``rolling_tag10_endgueltig = True`` — die Naht
    ist damit je Zeile ablesbar (Zeilen ohne das Kennzeichen: Tag 10 wurde am
    Abend von Tag 10 gelesen)."""
    df_since = _final_window(df, edate, final_cut)
    # Nur vollständige Zeilen zählen (Halbzeilen-Fix 12.11.2026).
    n_win = _count_complete_rows(df_since)
    if n_win < (e.get("rolling_window_n") or 0):
        return False, False
    e["rolling_window_n"] = n_win
    if settled and n_win >= ROLLING_WINDOW_TRADING_DAYS + 1:
        e["rolling_tag10_endgueltig"] = True
    dd_set = mg_set = False
    dd = _compute_max_drawdown(df_since)
    if dd is not None:
        e["max_drawdown_pct"] = dd
        dd_set = True
    # Spiegel-Update max_gain_pct (Hypothese-C-Vorbau, 02.07.2026). Guard „in e"
    # hält Alt-Records ohne das Feld unangetastet (Backwards-Compat).
    if "max_gain_pct" in e:
        mg = _compute_max_gain_pct(df_since)
        if mg is not None:
            e["max_gain_pct"] = mg
            # Netto-Geschwisterfeld (12.09.2026) — nur gesetzt, wenn
            # max_gain_pct selbst JETZT aus ≥ 2 finalen Tageszeilen berechnet
            # wurde; bei None bleiben beide, wie sie sind (open_item
            # daily-maxgain-null-statt-0).
            e["max_gain_pct_net"] = apply_round_trip_haircut(mg)
            mg_set = True
    return dd_set, mg_set


def _rolling_window_end(edate: date) -> date:
    """Tag 10 des max_gain-/max_drawdown-Fensters (der 10. US-Handelstag nach
    D, Kalender ``config.US_MARKET_HOLIDAYS``). Pure, uhrzeit-unabhängig."""
    return trading_date.nth_trading_day_after(
        edate, ROLLING_WINDOW_TRADING_DAYS, US_MARKET_HOLIDAYS)


def _rolling_window_is_complete(n_win, edate: date, final_cut: date) -> bool:
    """Fenster fertig = 11 VOLLSTÄNDIGE Tageszeilen (D..Tag 10, endliches
    High/Low/Close) UND der letzte finale Schluss liegt NACH Tag 10.

    Zweite Bedingung (Fix 12.11.2026, open_item postclose-halbzeilen-2028et):
    ein Postclose um ~20:28 ET lieferte am 10.11.2026 bei 74/78 Tickern eine
    halbe Tageszeile. Tag 10 gilt deshalb erst ab dem folgenden Handelstag
    (16:20 ET) als endgültig — dann sind die Kurse nachweislich final
    (Nacht-Probe 11.11.2026).

    Diese Regel allein genügte nicht: ein am Abend von Tag 10 gelesenes Fenster
    (n = 11) galt an Tag 11 als fertig und wurde NICHT neu gelesen. Seit
    27.12.2026 liest das Fenster deshalb nur endgültige Zeilen — n = 11 wird
    erst erreicht, wenn Tag 10 endgültig ist (open_item
    rolling-tag10-nicht-endgueltig)."""
    if not (isinstance(n_win, int) and not isinstance(n_win, bool)
            and n_win >= ROLLING_WINDOW_TRADING_DAYS + 1):
        return False
    return final_cut > _rolling_window_end(edate)


def _count_complete_rows(df_since) -> int:
    """Zahl der Tageszeilen mit endlichem High, Low und Close (Halbzeilen mit
    NaN zählen nicht — sie dürfen ein Fenster nicht als vollständig melden)."""
    try:
        sub = df_since[["High", "Low", "Close"]]
        return int(sub.notna().all(axis=1).sum())
    except Exception:
        return 0


def _rolling_window_active(e: dict, edate: date, final_cut: date,
                           today_utc: date) -> bool:
    """Soll das Rolling-Update (max_drawdown_pct/max_gain_pct) diesen Eintrag
    in diesem Lauf neu rechnen? (Fix 13.11.2026, open_item
    max-gain-rolling-fenster-abgeschnitten.)

    * Neue Regel — Eintrag trägt ``rolling_window_n``: aktiv, solange
      ``D <= final_cut <= Tag 10 + ROLLING_WINDOW_GRACE_DAYS`` und das Fenster
      noch nicht vollständig (``rolling_window_n < 11``). ``final_cut`` =
      ``trading_date.last_final_close_date(jetzt)`` (ET, 16:20-Grenze) — also
      unabhängig vom UTC-Kalendertag des Laufs und von Feiertagen.
    * Altbestand ohne den Key: die frühere Regel ``0 < (heute UTC − D) ≤ 14``
      unverändert (Einträge, die schon herausgefallen sind, werden NICHT
      wieder aufgenommen — ihre Korrektur ist eine eigene Entscheidung). Wird
      ein solcher Eintrag noch aktualisiert, bekommt er den Key und läuft ab
      dann über die neue Regel."""
    if "rolling_window_n" in e:
        if edate > final_cut:
            return False
        # Fenster vollständig → fertig, wie im Export-Gate; spätere Kurs-
        # anpassungen ändern backtest_history dann nicht mehr.
        if _rolling_window_is_complete(e.get("rolling_window_n"), edate, final_cut):
            return False
        return final_cut <= _rolling_window_end(edate) + timedelta(days=ROLLING_WINDOW_GRACE_DAYS)
    days_old = (today_utc - edate).days
    return 0 < days_old <= 14


def _append_backtest_entries(top10: list[dict], report_date: str,
                             pool_size: int = 0, *,
                             compute_sub_scores_fn, safe_float_fn,
                             now_et: datetime | None = None,
                             fresh_ki_signals: dict | None = None) -> int:
    """Fügt für jeden Top-10-Kandidaten einen neuen Backtest-Eintrag hinzu,
    dedupliziert nach (ticker, date), prunet auf 90 Tage und schreibt die Datei.
    Idempotent: wiederholter Aufruf am gleichen Tag ändert nichts.

    ``pool_size`` ist die Anzahl der enriched Kandidaten BEVOR der Top-10-Cut
    erfolgt — Kontext für spätere „Pool-Position vs. Return"-Auswertung.

    Returnt die Anzahl der NEU angehängten Einträge (``n_added``). Wird
    vom Health-Check S4 gelesen, um Premarket/Postclose-Disziplin zu
    überwachen (siehe ``health_check.py``).

    ``fresh_ki_signals`` (KI-Score-Coverage-Fix, 11.10.2026, optional):
    ``{ticker: {"score": float|None, "ts": str|None, "sentiment_source":
    str|None}}`` — synchron im selben postclose-Lauf berechnete, GENAU für
    diese Ticker frische KI-Werte (siehe ``generate_report.
    _compute_fresh_ki_signals_for_backtest``). Wenn für einen Ticker ein
    Eintrag vorhanden ist, ersetzt dessen ``score``/``sentiment_source``
    den sonst aus ``s.get("ki_signal_score")``/``s.get("ki_sentiment_
    source")`` gelesenen (ggf. stale, von ``apply_agent_boost`` gesetzten)
    Wert — UND setzt zusätzlich ``ki_signal_ts``. ``score=None`` im Fresh-
    Dict bedeutet „Berechnung diesen Lauf versucht, aber fehlgeschlagen"
    (ehrliches None, KEIN Fallback auf den alten Wert — sonst wäre
    ``ki_signal_ts`` irreführend, weil der dort markierte Zeitpunkt
    suggerieren würde, der Score sei zu diesem Zeitpunkt berechnet worden).
    Default ``None`` (kein Dict übergeben) → Verhalten exakt wie vor diesem
    Fix, byte-identisch (bestehende Caller/Tests ohne dieses Argument sind
    unberührt).
    """
    if not BACKTEST_ENABLED:
        return 0
    # Wochenend-Schreibschutz (Diagnose 21.05.2026): manuelle workflow_
    # dispatch-Trigger am Sa/So erzeugen sonst Backtest-Einträge mit
    # Wochenend-Datum, deren Outcomes von ``ki_agent.update_backtest_returns``
    # PERMANENT geskippt werden (Yahoo liefert keine Sa/So-Closes → entry_dt
    # matcht nie gegen die Trading-Day-Index-Liste → continue-Branch). Stand
    # heutiger Backtest-History: 96 solcher Leichen.
    # Report-Anschauen am Wochenende läuft unverändert weiter — nur der
    # Backtest-Append wird geblockt. Bestehende Wochenend-Leichen werden NICHT
    # rückwirkend gelöscht (separater Cleanup-PR).
    try:
        _rd = datetime.strptime(report_date, "%d.%m.%Y").date()
    except (TypeError, ValueError):
        _rd = None
    if _rd is not None and _rd.weekday() >= 5:
        log.warning("Wochenend-Eintrag (%s, %s) übersprungen — kein "
                    "Outcome-Lookup möglich (yfinance hat keine Sa/So-"
                    "Closes). Daily-Run/Workflow-Dispatch sollte werktags "
                    "laufen; manuelle Trigger am Wochenende sind kein "
                    "Backtest-Pfad.",
                    report_date, _rd.strftime("%A"))
        return 0

    # Vintage-Guard run-level Zeit-Gate (M1): kein Append vor dem finalen
    # Schluss (16:20 ET, ``trading_date.US_CLOSE_FINAL_ET``) des report_date.
    # Früher Return VOR _load/_save → existing_keys bleibt unbelegt → ein
    # späterer korrekter Post-Close-Run appended frisch.
    # Spart außerdem den SPY/VIX-Fetch bei einem geskippten Pre-Open-Run.
    if now_et is None:
        now_et = datetime.now(_VINTAGE_EASTERN)
    if _rd is not None:
        _t_act, _t_reason = _vintage_gate_decision(
            report_date, _rd.isoformat(), now_et)
        if _t_act == "skip":   # nur Zeit-Gate kann hier greifen (bar==report)
            _log_vintage_skip(report_date, _rd.isoformat(), now_et,
                              _t_reason, len(top10))
            log.info("Vintage-Guard: Append übersprungen (%s, now_et=%s) — %s",
                     report_date, now_et.isoformat(), _t_reason)
            return 0

    history = _load_backtest_history()
    existing_keys = {(e.get("ticker"), e.get("date")) for e in history}
    # Tagesschutz (Easy-Entscheid 08.12.2026): hat der Berichtstag schon
    # Nicht-Bootstrap-Einträge (ein früherer gültiger Postclose desselben Tags),
    # hängt dieser Lauf KEINE weiteren an — auch nicht für Ticker, die nur in
    # seiner (abweichenden) Top-10 stehen. Anlass 07.12.2026: Nachhol-Lauf
    # 05:31 UTC (10 Einträge) + verspäteter Zeitplan-Lauf 07:16 UTC hängte FUBO
    # als 11. Eintrag an. Alle Top-10-Ticker gelten dann als „schon vorhanden“
    # (dieselbe Schleife, keine Abrufe für neue Einträge); Rolling-Updates und
    # Speichern laufen unverändert weiter.
    _day_present = any(isinstance(e, dict) and e.get("date") == report_date
                       and e.get("source") != "bootstrap" for e in history)
    if _day_present:
        _blocked = [s["ticker"] for s in top10
                    if (s["ticker"], report_date) not in existing_keys]
        existing_keys |= {(s["ticker"], report_date) for s in top10}
        # Bewusst in Kauf genommen (Guardian #784): fehlten dem ersten Lauf
        # einzelne Einträge (Einzel-Guard, z. B. zeile_nicht_fuellbar), trägt
        # auch ein späterer gültiger Lauf sie nicht mehr nach — daher warning.
        (log.warning if _blocked else log.info)(
            "Tagesschutz: %s hat schon Einträge — keine neuen angehängt "
            "(gesperrt: %s)", report_date,
            ", ".join(_blocked) if _blocked else "keine")
    # Vintage-Guard per-entry Bar-Datums-Tally (gesammelt, EIN Log nach Loop).
    _vg_skip_prior: list[tuple[str, str]] = []
    # Fix B (14.11.2026): Einträge, deren letzte Tageszeile im Postclose weder
    # vollständig noch aus .info füllbar war (Rückfall auf den Vortag) — eigener
    # Grund im vintage_guard_log (Easy-Entscheid 1A).
    _vg_skip_unfillable: list[tuple[str, str]] = []
    _vg_missing: list[str] = []
    # Agent-Signals einmalig laden (pro-Ticker-Lookup für perfect_storm_mult).
    try:
        with open("agent_signals.json", "r", encoding="utf-8") as fh:
            agent_signals = (json.load(fh) or {}).get("signals") or {}
    except (FileNotFoundError, json.JSONDecodeError):
        agent_signals = {}

    # Push-History einmalig laden für anomaly_freshness (Shadow-Persist,
    # Entry-Modul-Vorarbeit). Self-contained analog agent_signals.json — nur
    # Lese-Snapshot, KEIN Push-/Score-Effekt. Map ticker→jüngster Push-ts;
    # ISO-8601 mit konstantem Berlin-Offset im 6-Tage-FIFO-Fenster sortiert
    # lexikalisch = chronologisch (DST-Wechsel im Fenster vernachlässigbar).
    latest_push_ts_by_ticker: dict[str, str] = {}
    try:
        with open("agent_state.json", "r", encoding="utf-8") as fh:
            _push_hist = (json.load(fh) or {}).get("push_history") or []
        for _pe in _push_hist:
            _pt, _pts = _pe.get("ticker"), _pe.get("ts")
            if not _pt or not _pts:
                continue
            # Nur echte Anomalie-Detektionen zählen für anomaly_freshness
            # (inkl. suppressed — Detektions-ts bleibt verwertbar). Exit-Pushes
            # (exit_p1/exit_p2) sind ein GEGENTEILIGES Signal (Positions-Ausstieg)
            # und earnings_immediate ist ein Event-Alarm, kein Anomalie-Signal —
            # beide dürfen die Freshness-Uhr NICHT setzen. kind ist flach (keine
            # anomaly_*-Subtypen), daher striktes ==.
            if _pe.get("kind") != "anomaly":
                continue
            if _pt not in latest_push_ts_by_ticker or _pts > latest_push_ts_by_ticker[_pt]:
                latest_push_ts_by_ticker[_pt] = _pts
    except (FileNotFoundError, json.JSONDecodeError):
        latest_push_ts_by_ticker = {}
    _now_dt = datetime.now(timezone.utc)

    # Materielle-8-K-Sammelfeld (§6c, forward-only, KEIN Score-Effekt). EINMAL
    # pro Run nur für Ticker OHNE bereits persistiertes (ticker, report_date).
    # Idempotenz-Präzisierung (Guardian): der Filter greift auf denselben
    # existing_keys-Schlüssel wie der Append-Loop → bereits persistierte Paare
    # lösen KEINEN EDGAR-Call aus. Ein Ticker, der am per-entry Vintage-Gate
    # hängt (noch NICHT persistiert), wird pro Run erneut gesammelt — bounded
    # und fail-soft, und im postclose-Pfad (einziger Aufrufer) praktisch selten
    # (Run-Level-Gate now_et>=16:20 ET ist erfüllt, bar_date=report_date). now_utc
    # = _now_dt = Report-Zeitpunkt → Point-in-time-Obergrenze (acceptance <=
    # _now_dt). Fail-soft: bei Ausfall bleibt der Wrapper leer (collected=False).
    material_8k_by_ticker: dict[str, dict] = {}
    m8k_extras_by_ticker: dict[str, dict] = {}   # 14.11.2026: 14T + letztes 2.02
    if MATERIAL_8K_ENABLED:
        _m8k_tickers = [s["ticker"] for s in top10
                        if (s["ticker"], report_date) not in existing_keys]
        if _m8k_tickers:
            try:
                material_8k_by_ticker = material_8k_module.\
                    collect_material_8k_events(_m8k_tickers, now_utc=_now_dt,
                                               extras_out=m8k_extras_by_ticker)
            except Exception as _exc_m8k:
                log.warning("material_8k: Sammlung fehlgeschlagen "
                            "(fail-soft): %s", _exc_m8k)
                material_8k_by_ticker = {}
                m8k_extras_by_ticker = {}

    # attention_wiki (24.07.2026): Wikipedia-Pageviews-Attention. Auflösung
    # EINMALIG + eingefroren in wiki_ticker_map.json (nie täglich neu, Spec §7).
    # Nur Ticker ohne bereits persistiertes (ticker, report_date)-Paar (Re-Run-
    # Dedup, analog material_8k). company_name kommt aus dem enriched Stock-Dict
    # (vor dem Append verfügbar, EXZELLENZ #4). Fail-soft: bei Ausfall leere Map.
    attention_wiki_by_ticker: dict[str, dict] = {}
    if WIKI_ATTENTION_ENABLED:
        _wiki_tickers = [s["ticker"] for s in top10
                         if (s["ticker"], report_date) not in existing_keys]
        if _wiki_tickers:
            try:
                _wiki_map = _load_wiki_ticker_map()
                _wiki_names = {s["ticker"]: (s.get("company_name") or s["ticker"])
                               for s in top10}
                attention_wiki_by_ticker, _wiki_map = \
                    wiki_attention_module.collect_attention_wiki(
                        _wiki_tickers, _wiki_names, now_utc=_now_dt,
                        ticker_map=_wiki_map)
                _save_wiki_ticker_map(_wiki_map)
            except Exception as _exc_wiki:
                log.warning("attention_wiki: Sammlung fehlgeschlagen "
                            "(fail-soft): %s", _exc_wiki)
                attention_wiki_by_ticker = {}

    # ssr (28.07.2026): Rule-201-Short-Sale-Restriction-Status am Entry-Tag T
    # aus dem Cboe-Jahres-Kumulativ (EIN Fetch für ALLE Ticker). Nur Ticker
    # ohne bereits persistiertes (ticker, report_date)-Paar (Re-Run-Dedup,
    # analog material_8k). report_date=`_rd` (ET-Handelstag T), now_utc=`_now_dt`
    # (Abruf-Beleg). Fail-soft: bei Ausfall bleibt die Map leer → Feld=None
    # (reader-tolerant). REINE Analyse-Persistenz, kein Score-/Filter-Effekt.
    ssr_restriction_by_ticker: dict[str, dict] = {}
    if SSR_RESTRICTION_ENABLED:
        _ssrr_tickers = [s["ticker"] for s in top10
                        if (s["ticker"], report_date) not in existing_keys]
        if _ssrr_tickers and _rd is not None:
            try:
                ssr_restriction_by_ticker = ssr_restriction_module.collect_ssr_restriction_flags(
                    _ssrr_tickers, report_date=_rd, now_utc=_now_dt)
            except Exception as _exc_ssrr:
                log.warning("ssr_restriction: Sammlung fehlgeschlagen (fail-soft): %s",
                            _exc_ssrr)
                ssr_restriction_by_ticker = {}

    # Bahn-A2-Stufe-1: Markt-Regime + VIX einmal pro Run abrufen. Werden auf
    # NEUE Einträge persistiert; die rolling Drawdown-Aktualisierung läuft
    # weiter unten für Einträge < 14 Kalendertage alt.
    _spy_hist = None
    try:
        _spy_hist = yf.download("SPY", period="3mo",
                                progress=False, threads=False)
    except Exception as _exc:
        log.debug("SPY pre-fetch for backtest schema failed: %s", _exc)
    market_regime = _market_regime_from_spy(_spy_hist)
    vix_level     = _vix_close()
    log.info("Backtest-Schema (Stufe 1): market_regime=%s, vix=%s",
             market_regime, vix_level)

    n_added = 0
    _new_entries: list[dict] = []   # nur für den Gewinn-Felder-Log-Beleg
    for pos, s in enumerate(top10, start=1):
        key = (s["ticker"], report_date)
        if key in existing_keys:
            continue
        # Vintage-Guard per-entry: Zeit ist hier bereits OK (Run-Level-Gate
        # oben). Bar-Datum prüfen — Vortags-/Feiertags-Bar → skip; fehlend →
        # append (Missing-Regel).
        _e_act, _e_reason = _vintage_gate_decision(
            report_date, s.get("bar_date"), now_et)
        if _e_act == "skip":
            # Vertrag: Zeit-Skips (pre_open/before_close/after_window) fängt das
            # Run-Level-Gate VOR dieser Schleife ab — hier kommt nur
            # holiday_or_prior_bar an; Fix B unterscheidet davon den Rückfall.
            if s.get("letzte_zeile") == "vortag_rueckfall":
                _vg_skip_unfillable.append((s["ticker"], str(s.get("bar_date"))))
            else:
                _vg_skip_prior.append((s["ticker"], str(s.get("bar_date"))))
            continue
        if _e_reason == "missing_bar":
            _vg_missing.append(s["ticker"])
        fd = s.get("finra_data") or {}
        entry = {
            "date":          report_date,
            "ticker":        s["ticker"],
            "score":         _round_finite_or_none(s.get("score"), 2, safe_float_fn),
            "entry_price":   _round_finite_or_none(s.get("price"), 4, safe_float_fn),
            "entry_price_t1": None,   # wird am Tag T+1 von ki_agent gefüllt
            "short_float":   _round_finite_or_none(s.get("short_float"), 2, safe_float_fn),
            "dtc":           _round_finite_or_none(s.get("short_ratio"), 2, safe_float_fn),
            "rvol":          _round_finite_or_none(s.get("rel_volume"), 3, safe_float_fn),
            "si_trend":      fd.get("trend", "no_data"),
            "return_3d":     None,
            "return_5d":     None,
            "return_10d":    None,
            "return_3d_t1":  None,
            "return_5d_t1":  None,
            "return_10d_t1": None,
            # Ausführungskosten-Haircut (12.09.2026): parallele Netto-
            # Geschwisterfelder zu return_3d/5d/10d (siehe
            # apply_round_trip_haircut). None solange das Brutto-Geschwister-
            # feld selbst None ist — echtes "noch nicht berechnet", kein
            # Platzhalter-Ratewert. Nur T+0-Varianten (return_Xd_t1 bleibt
            # ohne _net-Pendant — bewusst außerhalb dieses Scopes).
            "return_3d_net":  None,
            "return_5d_net":  None,
            "return_10d_net": None,
            # Bahn A2 Stufe 1 — Schema-Erweiterung für spätere Auswertung.
            # max_drawdown_pct wird über 10 Handelstage rolling aktualisiert.
            # Init None = „noch nicht berechnet" (seit 05.11.2026, vorher 0.0-
            # Platzhalter). Der KEY bleibt vorhanden — die Rolling-Guards
            # ``"max_drawdown_pct" not in e`` / ``"max_gain_pct" in e`` prüfen
            # nur die Key-Existenz (Alt-Records ohne Feld bleiben unberührt).
            "max_drawdown_pct": None,
            # Hypothese-C-Vorbau (02.07.2026): additiv, KEIN v4-Bump.
            # Spiegel zu max_drawdown_pct — identische Slice + Rolling-
            # Update-Mechanik, reine Outcome-Persistenz (kein Score-Konsument).
            "max_gain_pct": None,
            # Ausführungskosten-Haircut (12.09.2026): Netto-Geschwisterfeld zu
            # max_gain_pct. None bis max_gain_pct im Rolling-Update (unten)
            # aus ≥ 2 finalen Tageszeilen berechnet wurde.
            "max_gain_pct_net": None,
            # Fix 13.11.2026: Zahl der finalen Tageszeilen (D..Tag 10, max 11),
            # aus denen max_drawdown_pct/max_gain_pct zuletzt gerechnet wurden.
            # Key-Existenz schaltet die neue Ende-Regel (_rolling_window_active)
            # und das Export-Gate (matured_export) ein; 11 = Fenster vollständig.
            "rolling_window_n": None,
            "market_regime":    market_regime,
            "vix_level":        vix_level,
            # PR-γ-1 Marker: 1 = pre-γ (raw-RVOL), 2 = post-γ (normalized).
            # Heutiger Wert immer 1 (RVOL_NORMALIZATION_ENABLED=False). Wird
            # in PR-γ-2 mit der Aktivierung auf 2 hochgezählt, damit die
            # 30.06.-Backtest-Auswertung beide Welten sauber trennen kann.
            "score_normalization_version": SCORE_NORMALIZATION_VERSION,
        }
        # Bahn B: Schema-Erweiterung (rückwärtskompatibel — alte Einträge
        # bleiben unverändert; neue bekommen die zusätzlichen Extension-Felder).
        entry.update(_build_backtest_extension(
            s, pool_position=pos, pool_size=pool_size,
            agent_signals=agent_signals,
            compute_sub_scores_fn=compute_sub_scores_fn,
            safe_float_fn=safe_float_fn,
            latest_push_ts_by_ticker=latest_push_ts_by_ticker,
            now_dt=_now_dt,
            # §6c: pro-Ticker vorab gesammeltes materielle-8-K-Wrapper-Dict
            # (None wenn disabled / Ticker nicht in der Sammel-Liste).
            material_8k=material_8k_by_ticker.get(s["ticker"]),
            # attention_wiki: pro-Ticker T-1-Pageviews-Wrapper (None wenn
            # disabled / Ticker nicht in der Sammel-Liste).
            attention_wiki=attention_wiki_by_ticker.get(s["ticker"]),
            # ssr: pro-Ticker Rule-201-SSR-Wrapper (None wenn disabled /
            # Ticker nicht in der Sammel-Liste).
            ssr_restriction=ssr_restriction_by_ticker.get(s["ticker"]),
            # entry_date für si_velocity_pub Look-Ahead-Filter (PR-3).
            # ``_rd`` ist bereits am Funktions-Anfang (Wochenend-Schreib-
            # schutz Z. 889) aus ``report_date`` (dd.mm.yyyy) geparst; bei
            # unparsbarem Wert ist ``_rd = None`` → Helper returnt sauber
            # None (keine Guess-Rekonstruktion).
            entry_date=_rd,
            # fresh_ki: pro-Ticker frischer KI-Wert (KI-Score-Coverage-Fix,
            # 11.10.2026, None wenn kein Fix-Lauf dieses Mal — Caller ohne
            # dieses Argument verhält sich exakt wie vorher).
            fresh_ki=(fresh_ki_signals or {}).get(s["ticker"]),
        ))
        # Variante A (14.11.2026): Lauf NACH Mitternacht ET schreibt für den
        # letzten Handelstag D — Kennzeichen mit der Laufzeit (ET), damit diese
        # Zeilen erkennbar bleiben (KI-/News-/OI-/VIX-Werte aus der Nacht vor
        # der Eröffnung von Tag 1). Läufe am Tag D selbst: kein Feld
        # (byte-gleich wie vorher).
        if _rd is not None and now_et.date() != _rd:
            entry["nacht_lauf_et"] = now_et.isoformat(timespec="seconds")
        # Fix B (14.11.2026, forward-only, S10_OBSERVED, kein Score-/Filter-
        # Einfluss): Herkunft der letzten Tageszeile des Tickers und von ^GSPC.
        if s.get("letzte_zeile") is not None:
            entry["letzte_zeile"] = s.get("letzte_zeile")
        if s.get("spx_letzte_zeile") is not None:
            entry["spx_letzte_zeile"] = s.get("spx_letzte_zeile")
        # Gewinn-Felder (14.11.2026, forward-only, S10_OBSERVED, kein Score-/
        # Filter-/Push-Einfluss): Überraschung zum Laufzeitpunkt + letztes 8-K
        # Item 2.02 + zweites 8-K-Fenster (14 Tage).
        entry.update(_build_earnings_fields(
            s, m8k_extras_by_ticker.get(s["ticker"]), MATERIAL_8K_ENABLED))
        # Datenprüfung Aktienbasis / Short Float (17.11.2026, PR C, forward-
        # only, S10_OBSERVED, kein Score-/Filter-Einfluss): Rohwerte + zwei
        # Kennzeichen aus aktienbasis_check.run (Stand des Laufs). Unbekannt
        # (Prüfung lief nicht) → null.
        _ab = s.get(_AKTIENBASIS_FIELD)
        entry[_AKTIENBASIS_FIELD] = dict(_ab) if isinstance(_ab, dict) else None
        # Verwässerung (22.11.2026, Easy-Freigabe protected-ok b): nur Sammlung,
        # S10_OBSERVED, kein Score-/Filter-/Push-/Anzeige-Effekt; aus demselben
        # submissions-JSON wie material_8k (kein Abruf). Unbekannt → null + Grund.
        entry[verwaesserung_module.FIELD] = verwaesserung_module.build(
            m8k_extras_by_ticker.get(s["ticker"]), report_date,
            material_8k_enabled=MATERIAL_8K_ENABLED)
        history.append(entry)
        _new_entries.append(entry)
        n_added += 1
    if _new_entries:
        log.info(_earnings_fields_log_line(_new_entries))
        log.info(verwaesserung_module.log_line(_new_entries))

    # Rolling Drawdown-Aktualisierung: die Ticker-History seit Entry holen und
    # max_drawdown/max_gain neu berechnen, bis Tag 10 final ist (+ Nachfrist,
    # _rolling_window_active; Fix 13.11.2026 — vorher feste 14 Kalendertage
    # nach UTC-Datum, dadurch blieben Fenster vor Tag 10 stehen). Ein Batch-
    # Download für alle aktiven Ticker spart Round-Trips; pro Entry wird die
    # Datums-Slice ausgewertet.
    today_d = date.today()
    # Nur finale Tageszeilen ins Fenster (Fix 03.11.2026, Regel wie #647).
    _final_cut = trading_date.last_final_close_date(now_et)
    # LESE-Grenze = endgültiger Schluss (Fix "Tag 10 endgültig", open_item
    # rolling-tag10-nicht-endgueltig): bisher las der Lauf am Abend von Tag 10
    # dessen Zeile (16:20-Grenze), der Lauf an Tag 11 hielt das Fenster dann für
    # fertig und las NICHT neu -- der Export fror den Abend-Wert ein (Belege
    # ADTN 03.12., FLWS 04.12.2026). Jetzt zählt eine Tageszeile erst, wenn ihr
    # Schluss endgültig ist (ab 07:00 ET des Folgetags); Tag 10 wird damit
    # frühestens im Lauf an Tag 11 gelesen. Die AKTIV-Regel
    # (_rolling_window_active, Fenster-Ende, Nachfrist) bleibt bei _final_cut.
    _settled_cut = trading_date.last_settled_close_date(now_et)
    active_dd: list[tuple[dict, "datetime"]] = []
    for e in history:
        try:
            edate = datetime.strptime(e.get("date", ""), "%d.%m.%Y").date()
        except (TypeError, ValueError):
            continue
        # Nur Einträge mit dem neuen Feld aktualisieren — alte Einträge
        # ohne max_drawdown_pct bleiben unangetastet (Backwards-Compat).
        if "max_drawdown_pct" not in e:
            continue
        if not _rolling_window_active(e, edate, _final_cut, today_d):
            continue
        active_dd.append((e, edate))

    if active_dd:
        unique_tickers = sorted({e["ticker"] for e, _ in active_dd})
        try:
            # 2mo statt 1mo: Tag 10 + Nachfrist kann bei Feiertagen > 1 Monat
            # nach D liegen.
            dd_batch = yf.download(
                " ".join(unique_tickers), period="2mo",
                progress=False, threads=False,
                group_by="ticker" if len(unique_tickers) > 1 else "column",
            )
        except Exception as _exc:
            log.debug("Drawdown batch fetch failed: %s", _exc)
            dd_batch = None

        n_dd = 0
        n_mg = 0
        for e, edate in active_dd:
            try:
                if dd_batch is None or dd_batch.empty:
                    continue
                df = (dd_batch[e["ticker"]] if len(unique_tickers) > 1
                      else dd_batch)
                if df is None or df.empty:
                    continue
                _dd_set, _mg_set = _apply_rolling_window(
                    e, df, edate, _settled_cut, settled=True)
                n_dd += int(_dd_set)
                n_mg += int(_mg_set)
            except Exception:
                continue
        log.info("Backtest-Schema (Stufe 1): max_drawdown aktualisiert für %d/%d, max_gain für %d/%d aktive Einträge",
                 n_dd, len(active_dd), n_mg, len(active_dd))

    # attention_wiki T+1-Nachtrag: views_t (Pageviews des Entry-Tags T) auf
    # Records nachtragen, deren Entry-Tag jetzt final ist (Probe: Tag-T am T+1
    # final). IDEMPOTENT (backfill_views_t no-op, wenn views_t bereits gesetzt);
    # kleines Retry-Fenster [1, WIKI_ATTENTION_BACKFILL_WINDOW_DAYS] gegen
    # Einzel-Fetch-Ausfälle. Mutiert in-place → vom _save_backtest_history
    # unten persistiert. substrate=none/en+null-Records: unberührt.
    if WIKI_ATTENTION_ENABLED:
        _wiki_bf = 0
        for e in history:
            aw = e.get("attention_wiki")
            if not isinstance(aw, dict) or aw.get("substrate") != "en":
                continue
            if aw.get("views_t") is not None:
                continue  # bereits nachgetragen (idempotent)
            try:
                _edate = datetime.strptime(e.get("date", ""), "%d.%m.%Y").date()
            except (TypeError, ValueError):
                continue
            _days_old = (today_d - _edate).days
            if _days_old < 1 or _days_old > WIKI_ATTENTION_BACKFILL_WINDOW_DAYS:
                continue
            try:
                if wiki_attention_module.backfill_views_t(aw, _edate, now_utc=_now_dt):
                    _wiki_bf += 1
            except Exception as _exc_bf:  # noqa: BLE001
                log.warning("attention_wiki backfill %s fail-soft: %s",
                            e.get("ticker"), _exc_bf)
        if _wiki_bf:
            log.info("[attention_wiki] %d views_t nachgetragen (T+1)", _wiki_bf)

    # Vintage-Guard per-entry Skip-Beobachtung (ein Log je Grund-Klasse).
    if _vg_skip_prior:
        _sample_bar = _vg_skip_prior[0][1]
        _log_vintage_skip(report_date, _sample_bar, now_et,
                          "holiday_or_prior_bar", len(_vg_skip_prior))
        log.info("Vintage-Guard: %d Einträge mit Vortags-/Feiertags-Bar "
                 "übersprungen (%s, bar=%s, now_et=%s)",
                 len(_vg_skip_prior), report_date, _sample_bar,
                 now_et.isoformat() if now_et else "?")
    if _vg_missing:
        _log_vintage_skip(report_date, None, now_et,
                          "missing_bar", len(_vg_missing))
    if _vg_skip_unfillable:
        _log_vintage_skip(report_date, _vg_skip_unfillable[0][1], now_et,
                          "zeile_nicht_fuellbar", len(_vg_skip_unfillable))
        log.warning("Fix B: %d Backtest-Einträge entfallen — letzte Tageszeile "
                    "nicht füllbar (%s): %s", len(_vg_skip_unfillable), report_date,
                    ", ".join(t for t, _ in _vg_skip_unfillable))

    history = _prune_backtest_history(history)
    # Stabil sortieren: neueste Einträge zuletzt → Git-Diff zeigt nur den Append
    def _sortkey(e):
        try:
            return (datetime.strptime(e.get("date",""), "%d.%m.%Y").date(),
                    e.get("ticker",""))
        except ValueError:
            return (datetime.min.date(), e.get("ticker",""))
    history.sort(key=_sortkey)
    _save_backtest_history(history)
    print(f"Backtest-History: +{n_added} neue Einträge, total {len(history)} "
          f"(Cut-off: {BACKTEST_MAX_DAYS} Tage)", flush=True)
    return n_added

