"""Gemeinsame Konfigurations-Konstanten für generate_report.py und ki_agent.py.

Änderungen an Schwellen, Timeouts und Score-Gewichten hier vornehmen —
nicht mehr in den einzelnen Skript-Dateien. Beide Skripte importieren die
Werte via ``from config import *``.
"""

import os
from pathlib import Path
from zoneinfo import ZoneInfo
from datetime import date as _date  # für Datums-Konstanten vor Zeile ~1600 (OUTCOME_PATH_*)


# ═══════════════════════════════════════════════════════════════════════════
#  Gemeinsame HTTP-Header (Screener, RSS-Feeds, FINRA CDN)
# ═══════════════════════════════════════════════════════════════════════════
HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


# ═══════════════════════════════════════════════════════════════════════════
#  generate_report.py — Filter, Score-Gewichte, Farbschwellen
# ═══════════════════════════════════════════════════════════════════════════

# ── Filter-Schwellen (Candidate-Pool) ────────────────────────────────────────
MIN_SHORT_FLOAT      = 15.0                # %  — Mindest-Short-Float (US)
MIN_REL_VOLUME       = 1.5                 # ×   — Mindest-Rel-Volumen US
MIN_REL_VOLUME_INTL  = 1.2                 # ×   — Mindest-Rel-Volumen internationale Watchlist
MAX_MARKET_CAP_B     = 2.0                 # Mrd. $ — Obergrenze (Small-Cap-Fokus, war 10.0)
MAX_MARKET_CAP       = MAX_MARKET_CAP_B * 1e9
MIN_PRICE            = 1.0                 # $   — Mindestkurs (Penny-Stock-Ausschluss)
MIN_SCORE            = 15.0                # Pkt — informativ; Karten unter diesem Wert bekommen Hinweis

# ── Internationales Screening ───────────────────────────────────────────────
# False: Yahoo-Screener nur für US + Watchlist-Scan deaktiviert
#        (persönliche Watchlist kann trotzdem intl Ticker enthalten — die
#         durchlaufen den is_us-Pfad mit Score-Cap 50).
# True:  Originalverhalten — DE/GB/FR/NL/CA Screener + JP/HK/KR Watchlist-Scan.
INTL_SCREENING_ENABLED = False

# ── Progressive Web App ────────────────────────────────────────────────────
# Service-Worker wurde 17.05.2026 entfernt (iOS-Safari-Cache-Quirks haben
# CSS-Merges stundenlang unsichtbar gehalten; Offline-Wert für iPhone-Trader
# = null). Lazy-Card-Rendering bleibt aktiv.
LAZY_CARDS_ENABLED = True
LAZY_CARDS_EAGER   = 3        # erste N Karten sofort vollständig rendern

# ── Karten-Cockpit-Redesign (Stage-Plan, ab 18.05.2026) ────────────────────
# Bloomberg-Stil-Cockpit-Layout fuer Top-10-Karten + Watchlist-Drawer:
# drei Sub-Score-Saeulen (Setup/Monster/KI) links, grosser Conviction-
# Donut rechts. Implementation in drei Stages:
#   Stage 1 (PR feat/card-cockpit-stage1-helpers, aktuell):
#     - _card_cockpit_html-Helper + CSS-Klassen .cockpit-* in head.jinja
#     - Flag OFF (CARD_COCKPIT_ENABLED=False) -> User sieht nichts.
#     - Helper-Code + Tests live, aber nirgends im Render-Pfad verdrahtet.
#   Stage 2 (Folge-PR):
#     - CARD_COCKPIT_ENABLED=True, v1+v2 Card-Render-Pfade
#       (_card + _build_card_ctx + card.jinja) auf Cockpit umgestellt.
#     - iPhone-Live-Verify Pflicht (Cache-Bust falls noetig).
#     - Watchlist-Drawer bekommt Cockpit automatisch via _wl_full_card_html.
#   Stage 3 (Folge-PR):
#     - Cleanup obsoleter .sb-row/.sb-num-CSS-Reste in Karten-Bereich.
#     - Methodik-Panel-Verwendung (.score-block-list .sb-lbl etc.) bleibt
#       unveraendert (eigene Konsumenten-Klasse).
CARD_COCKPIT_ENABLED = True

# ── app_data.json (kombinierter PWA-Data-Feed) ──────────────────────────────
# True: zusätzlich zu score_history.json + agent_signals.json wird eine
#       kombinierte app_data.json geschrieben — ein Fetch statt zwei.
GENERATE_APP_DATA_JSON = True

# ── Backtesting-Datensammlung ───────────────────────────────────────────────
# Bei jedem Daily-Run: Top-10-Kandidaten als Einträge in backtest_history.json
# Der KI-Agent aktualisiert return_3d / return_5d / return_10d, sobald 3/5/10
# Handelstage seit Entry vergangen sind. Einträge älter als BACKTEST_MAX_DAYS
# (Kalendertage) werden beim Schreiben automatisch entfernt.
BACKTEST_ENABLED          = True
BACKTEST_FILE             = "backtest_history.json"
BACKTEST_MAX_DAYS         = 90
BACKTEST_RETURN_WINDOWS   = [3, 5, 10]   # Handelstage → return_3d / _5d / _10d

# ── Ausführungskosten-Haircut (Netto-Renditefelder, 12.09.2026) ──────────────
# KONSERVATIVE LITERATURSCHÄTZUNG, KEIN BELEGTER FAKT — siehe SESSION_HANDOVER
# für die vollständige Herleitung (SEC-Small-Cap-Spread-Daten ~6,55 % vs.
# ~0,52 % Large-Cap, ein illustratives Mikro-Cap-Realbeispiel ~5,5 % Round-
# Trip, institutionelle Werte 15-30 Bp + Marktimpact explizit als
# NICHT-passende Untergrenze verworfen). Die Original-Quellen (SEC, SSRN,
# Cambridge, Berkeley) konnten wegen einer Netzwerksperre in der Diagnose-
# Sandbox NICHT volltextgeprüft werden — nur Suchmaschinen-Snippets. Dieser
# Wert ist bewusst eher zu hoch als zu niedrig gewählt (Auffanglinien-
# Philosophie: lieber die Edge unterschätzen). Bei besseren/eigenen Daten
# HIER anpassen — zentral, einzige Stelle.
#
# Wird NICHT auf die bestehenden Brutto-Felder (return_3d/5d/10d,
# max_gain_pct, max_drawdown_pct) angewendet — die bleiben unangetastet.
# Stattdessen paralleles "_net"-Feld je Zielgröße (siehe
# backtest_history.apply_round_trip_haircut), das den Brutto-Wert
# multiplikativ um den hälftig auf Entry+Exit verteilten Round-Trip-Kosten-
# Satz reduziert (kein flacher Prozentpunkt-Abzug — der wäre bei sehr
# großen Squeeze-Returns systematisch WENIGER konservativ, siehe Herleitung).
#
# Negativ ausgedrückt (Prozentpunkte, Round-Trip gesamt — Kauf + Verkauf).
HAIRCUT_ROUND_TRIP_PCT    = -4.0

# ── Matured-Backtest-Export (Analyse-only, prune-immun) ──────────────────────
# TRENNT Anzeige von Analyse: backtest_history.json unterliegt dem 90-Tage-Prune
# (BACKTEST_MAX_DAYS — Zweck real: client-seitiger Fetch beim Panel-Öffnen +
# Repo-Wachstum). Gereifte Forward-Records verfallen damit ab ~90 Tagen — zu
# wenig für die Sept-Re-Tests (n≥250) und spätere Hypothesen. Diese Datei ist
# prune-immun und wächst dauerhaft (Haus-Muster si_position_history.json /
# Backfill-Manifest: eigene Datei überlebt den Prune).
# LOOK-AHEAD-SAFE: ein Record wird EINMALIG bei Reife (return_10d gefüllt)
# exportiert und NIE wieder angefasst (kein Nachberechnen/Überschreiben/
# Nachtragen). ANALYSE-ONLY: KEIN Frontend-Fetch, NICHT im HTML/Golden, kein
# Score-/Push-Effekt. Fail-soft (bricht den Daily-Run nie ab). Löschbar ohne
# Nebenwirkung (niemand liest sie im Tool). Reaktivierbar/abschaltbar per Flag.
MATURED_EXPORT_ENABLED    = True
MATURED_EXPORT_FILE       = "matured_backtest_export.jsonl"

# Wahrheits-Abgleich (scripts/truth_check.py, Easy-Entscheid 08.11.2026):
# täglicher, NUR LESENDER Vergleich gespeicherter Verhältnis-Felder (Renditen,
# max_gain/max_drawdown, Exit-Shadow-Forwards, vix_level, market_regime,
# entry_past_return_5d) gegen frisch geladene Yahoo-Kurse, nachgerechnet nach
# den Produktionsregeln. Schreibt AUSSCHLIESSLICH truth_check_log.jsonl +
# truth_check_state.json — nie eine Datendatei. Gelesen von Health-Check S16
# (ohne Netz). Kein Score-/Filter-/Push-Effekt.
TRUTH_CHECK_LOG_FILE      = "truth_check_log.jsonl"
TRUTH_CHECK_STATE_FILE    = "truth_check_state.json"
TRUTH_CHECK_TOLERANCE_PP  = 0.02   # |alt − neu| darüber = Abweichung
TRUTH_CHECK_ROTATION_N    = 10     # Bestands-Ticker pro Lauf (deterministisch)
TRUTH_CHECK_MAX_WORKERS   = 2      # max. parallele Yahoo-Abrufe
# Bekannt delistete Ticker (Yahoo liefert nichts mehr) → Zähler
# "nicht_pruefbar", kein Abruf. Pflege: neuen Ticker nur mit Beleg ergänzen.
TRUTH_CHECK_DELISTED      = frozenset({"BNRG", "PRA", "SNBR", "SNSE", "YYGH"})
# entry_price-Prüfung (Schritt 2, Plan 14.11.2026, open_item
# s16-entry-price-pruefen): gespeicherter entry_price gegen den Schlusskurs von
# D (Rohkurs; Split nach D über den Split-Faktor zurückgerechnet), relative
# Abweichung in Prozent. Fängt Datumsverschiebung und falsche Kurse. rvol
# bewusst NICHT (Volumen wird bis zu 17 % nachgezogen). Geprüft nur Einstiege ab
# TRUTH_CHECK_ENTRY_PRICE_FROM (erster Postclose nach dem Cron-Wechsel auf
# 21:37 UTC, #656) — ältere Läufe lagen im Winter teils vor 16:20 ET; ein
# früheres Startdatum ist Easys Entscheidung.
TRUTH_CHECK_ENTRY_PRICE_FROM    = "2026-11-05"
TRUTH_CHECK_ENTRY_PRICE_TOL_PCT = 0.02   # |alt − neu| / neu × 100 darüber = Abweichung

# Kursverlauf ab Einstieg (scripts/outcome_path_update.py, Easy-Auftrag
# 12.11.2026): je Forward-Einstieg OHLC Tag 0–10 (nur finale Tageszeilen,
# auto_adjust=True, ein Abruf je Ticker) + max_gain_from_entry_pct (Hoch Tag
# 1–10 / Schluss D − 1; Zielfeld „Paper C handelbar“), Netto-Variante und
# max_drawdown_from_entry_pct. Eigene Datei, append-only, kein Prune; schreibt
# NIE in matured_backtest_export.jsonl. Kein Score-/Filter-/Push-Effekt.
OUTCOME_PATH_FILE              = "outcome_path.jsonl"
OUTCOME_PATH_STATE_FILE        = "outcome_path_state.json"
OUTCOME_PATH_WINDOW_DAYS       = 10    # Tag 1..10 nach dem Einstiegstag D
OUTCOME_PATH_START_DATE        = _date(2026, 7, 21)   # erster Forward-Einstieg (Paper C)
OUTCOME_PATH_RETRY_DAYS        = 7     # Kalendertage nach Tag 10: so lange erneut abrufen, dann null + Grund
# Rolling-Fenster max_gain_pct/max_drawdown_pct (Fix 13.11.2026, open_item
# max-gain-rolling-fenster-abgeschnitten): die Aktualisierung endet erst, wenn
# Tag 10 (US-Handelstage nach D) final ist — plus diese Nachfrist in
# Kalendertagen für fehlende Läufe/Datenlücken. Vorher endete sie nach 14
# Kalendertagen (``days_old > 14``, ``date.today()`` UTC): bei Feiertagen,
# ausgefallenen Postclose-Läufen oder Läufen nach Mitternacht UTC blieb das
# Fenster vor Tag 10 stehen (12/665 Zeilen im ersten Paper-C-Fenster).
ROLLING_WINDOW_TRADING_DAYS    = 10
ROLLING_WINDOW_GRACE_DAYS      = 7
# Naht: Zeilen mit Einstieg ab diesem Tag laufen über die neue Regel; der
# Wächter S17 meldet abgeschnittene Fenster ab hier als warn, ältere nur als
# Altbestand-Zahl (bekannt, Korrektur offen).
ROLLING_WINDOW_FIX_FROM        = _date(2026, 11, 13)
OUTCOME_PATH_STALE_DAYS        = 5     # Digest: letzter Lauf älter → „überfällig“
# Ab diesem Einstieg (Replikationsfenster) wird nur geschrieben, wenn der
# Freeze-Block unten im Handover steht (Reihenfolge: Freeze vor Befüllung).
OUTCOME_PATH_REPLICATION_FROM  = _date(2026, 10, 24)
OUTCOME_PATH_FREEZE_HEADING    = ("### VORABREGISTRIERUNG — Paper C handelbar "
                                  "(Gipfel ab Einstiegskurs), eingefroren 12.11.2026")

# Minutenkurse Tag 1 (Weg A, Schritt 2, Easy-Auftrag 13.11.2026; open_item
# handelskosten-messung): je Top-10-Einstieg D die 1-Minuten-Balken von Tag 1
# (nächster US-Handelstag) inkl. vor-/nachbörslich + Tageszeilen D/Tag 1.
# scripts/minute_bars_update.py. Eigene Dateien (eine gz-Datei je Tag 1),
# append-only, kein Prune. Reine Sammlung: kein Score-/Filter-/Push-/Anzeige-
# Effekt, keine Auswertung (Einstiege ≥ 24.10.2026 nur speichern).
MINUTE_BARS_DIR                = "minute_bars"
MINUTE_BARS_STATE_FILE         = "minute_bars_state.json"
# Erster Einstieg D, für den ein Abruf versucht wird (Tag 1 = 14.10.2026 =
# 30 Tage vor dem Bau; Yahoo liefert 1-Min-Balken nur ~30 Tage zurück).
MINUTE_BARS_START_DATE         = _date(2026, 10, 13)
MINUTE_BARS_RETRY_DAYS         = 5     # Kalendertage nach Tag 1: so lange erneut abrufen, dann null + Grund
MINUTE_BARS_HL_TOL_PCT         = 0.5   # Prüf-Kennzeichen Hoch/Tief Minuten vs. Tageszeile (kein Ausschluss)
MINUTE_BARS_STALE_DAYS         = 5     # Digest: letzter Lauf älter → „überfällig“

# Open-Items-Tracker (siehe CLAUDE.md "scripts/lint_open_items_consistency.py")
# — Dateiname zentralisiert, damit health_check.py (Wochen-Digest-Block) und
# scripts/lint_open_items_consistency.py dieselbe Quelle referenzieren können,
# ohne den Pfad zweimal zu hartcodieren.
OPEN_ITEMS_FILE           = "open_items.json"

# Setup-Edge-Re-Test-Freeze (SESSION_HANDOVER.md, Abschnitt "VORABREGISTRIERUNG
# — Setup-Edge-Re-Test (Score-Trennschärfe), eingefroren 10.10.2026"): Freeze-
# Datum + Ziel-n für den Digest-Zähler ("🧪 Freeze-Zähler"). REINE ZÄHLUNG —
# kein Score-/Filter-/Push-Effekt. Bei Korrektur des Freeze-Datums (siehe dort
# "Sicherheitsklausel") MUSS diese Konstante synchron mit dem Handover-Eintrag
# bleiben (datierter Protokolleintrag Pflicht, kein stillschweigendes Ändern).
SETUP_EDGE_FREEZE_DATE    = "10.10.2026"   # DD.MM.YYYY, ET-Kalendertag
SETUP_EDGE_FREEZE_N_TARGET = 250           # Auslöser n>=250 (identisch zu §4)

# KI-Score-Edge-Test-Freeze (SESSION_HANDOVER.md, "VORABREGISTRIERUNG —
# KI-Score-Edge-Test (ki_signal_score), eingefroren 13.10.2026" + Erratum
# 16.10.2026 "Population — präzisiert"): Populationsgrenze (einschließend,
# bewusste Abweichung vom Setup-Edge-Vorbild, siehe Freeze-Text) + Ziel-n.
# REINE ZÄHLUNG — kein Score-/Filter-/Push-Effekt.
KI_SCORE_FREEZE_DATE      = "12.10.2026"   # DD.MM.YYYY, Eintrittsdatum >= (einschließend)
KI_SCORE_FREEZE_N_TARGET  = 250            # Auslöser n>=250, eigene Holm-Familie k=2

# Freeze-Auswertungs-Autorun (Erratum 22.10.2026, SESSION_HANDOVER.md "ERRATUM
# 22.10.2026 — Bootstrap-Verfahrensdetails..." + "ERRATUM 22.10.2026 (b) —
# Holm-Input für Test c"): die eingefrorenen Setup-Edge/Conviction- und
# KI-Score-Edge-Auswertungen laufen automatisch EINMAL, sobald ihr
# gemeinsamer Auslöser (n>=250) erreicht ist — siehe scripts/freeze_eval.py.
# SCHARF GESCHALTET 22.10.2026 (Easy-Entscheid) — belegt zum Scharfschalt-
# Zeitpunkt NICHT ausgelöst (reine Zählung, keine return_*-Werte
# eingesehen): Setup-Edge/Conviction n=0/250, KI-Score n=0/250 (beide aus
# matured_backtest_export.jsonl, 1247 Export-Zeilen gesamt). Rückweg:
# False setzen UND git revert des einführenden Merge-Commits.
# PAUSIERT 02.11.2026 (Easy-Entscheid, VOR jedem Ergebnis): return_3d/5d/10d
# können aus dem LAUFENDEN Handelstag T+N stammen (ki_agent.
# _trading_days_elapsed zählt heute mit, update_backtest_returns füllt meist
# 13–20 UTC und überschreibt nie) — genau diese Felder liest jede Freeze-
# Auswertung. Stand beim Pausieren: §4 n=242/250, Setup-Edge/Conviction
# 50/250, KI-Score 50/250, kein eval_results.jsonl. Wiederaufnahme NUR wenn
# die Rendite-Diagnose abgeschlossen UND Easys Entscheid datiert in
# SESSION_HANDOVER.md („§4-Protokolleintrag 02.11.2026 — Freeze-Auto-Lauf
# pausiert") dokumentiert ist. Bei False läuft KEINE Auswertung (kein
# freeze_eval-Import im Digest, kein eval_results.jsonl-Write); die Zähler-
# Zeilen laufen weiter, der Digest zeigt zusätzlich die Pause-Zeile.
# WIEDER AKTIV 03.11.2026 (Easy-Entscheid, #650, VOR jedem Ergebnis):
# Mechanik-Fix #647 + Bestandskorrektur #648 (Commit 872ac43f), zweiter
# dry_run Abweichung 0 — siehe „§4-Protokolleintrag 03.11.2026 — Schritt 2
# abgeschlossen". Seit diesem PR läuft bei §4 die Sensitivität im selben
# Lauf direkt nach der Hauptauswertung; gemeldet wird nur das Gesamturteil.
# Pause-Zeile + Grund bleiben als Mechanik für eine spätere Pause erhalten
# (erscheinen nur bei False).
EVAL_AUTORUN_ENABLED      = True
EVAL_AUTORUN_PAUSE_REASON = "Rendite-Diagnose"   # nur Anzeige im Digest (bei False)
# Bootstrap-Verfahrensdetails, Erratum 22.10.2026 Punkt 1+2 — bindend für
# BEIDE Test-Familien. NICHT eigenmächtig ändern ohne neuen, datierten
# Erratum-Eintrag in SESSION_HANDOVER.md (analog Änderungs-Protokoll-Pflicht
# der Freeze-Blöcke selbst).
EVAL_BOOTSTRAP_SEED       = 42     # Erratum 22.10.2026 Punkt 1
EVAL_BOOTSTRAP_N          = 2000  # unverändert aus beiden Freezes
EVAL_BOOTSTRAP_CI_LO      = 2.5    # Erratum 22.10.2026 Punkt 2 (95% zweiseitig)
EVAL_BOOTSTRAP_CI_HI      = 97.5
EVAL_RESULTS_FILE         = "eval_results.jsonl"   # append-only, Repo-Root

# ── Fenster-Rollregel §7·0b: technischer Riegel (seit 11.12.2026, PR A) ──────
# Stichtag 1 ist ein EREIGNIS (alle Tests mit Blindheits-Wortlaut ausgewertet,
# Easy bestätigt das Datum). Bis dahin bleibt der Wert None; fenster_riegel.
# folgekurse_erlaubt() verweigert dann Folgekurse für Blindfenster-1-Einstiege
# (außer für eingefrorene Tests nach MD5-Prüfung) und für Pool-/Sucher-
# Schatten-Zeilen ganz. Ein gesetzter Wert lässt den Riegel ABBRECHEN, bis die
# Regeln ab Stichtag 1 per eigenem PR gebaut sind (kein stiller Übergang).
FENSTER_STICHTAG_1        = None

# ── Sub-Scores (Struktur / Katalysator / Timing) ────────────────────────────
# Informative Aufspaltung des Gesamt-Scores in drei Themen-Komponenten.
# Der Gesamt-Score bleibt unverändert (score()-Funktion nicht angepasst);
# die Sub-Scores sind ergänzende Display-Metriken.
SHOW_SUB_SCORES     = True
SUB_STRUCT_MAX      = 40
SUB_CATALYST_MAX    = 35
SUB_TIMING_MAX      = 35   # vorher 30 — auf 35 erweitert für Gap+Hold-Beitrag

# Methodik-Anzeige: maximale Display-Punkte pro Sub-Score-Komponente.
# Werden ausschließlich von der Score-Methodik-Sektion gelesen (Auto-
# Generation, kein manueller HTML-Sync mehr nötig). Drift gegen score()
# bleibt manuell zu pflegen — die Werte sind die normalisierten Caps der
# jeweiligen Komponenten in `score()`.
SUB_SHORT_FLOAT_DISPLAY_PTS_MAX     = 32
SUB_DTC_DISPLAY_PTS_MAX             = 23
SUB_FLOAT_SIZE_DISPLAY_PTS_MAX      = 8
SUB_SI_TREND_DISPLAY_PTS_MAX        = 5
SUB_RVOL_DISPLAY_PTS_MAX            = 23
SUB_MOMENTUM_DISPLAY_PTS_MAX        = 14

# Sub-Score Katalysator — Komponenten-Punkte. Single source of truth für
# `_compute_sub_scores` UND die Methodik-Sektion (sonst Drift).
SUB_EARN_NEAR_PTS    = 15   # Earnings ≤ 7 Tage
SUB_EARN_MID_PTS     = 8    # Earnings ≤ 14 Tage
SUB_INSIDER_PTS      = 10   # sec_13f_note vorhanden
SUB_NEWS_PER_MATCH   = 5    # Pkt pro Keyword-Match (vor Decay-Gewicht)
SUB_NEWS_CAP         = 10   # Cap für news_pts insgesamt

# ── Agent-Boost (KI-Agent-Score als Multiplikator) ──────────────────────────
# Bei aktuellem Agent-Signal (<4h) mit hinreichend hohem KI-Agent-Score
# wird der Tages-Score multiplikativ angehoben:
#   Agent 25-49 → ×1.05    Agent 50-74 → ×1.10    Agent ≥75 → ×1.15
# Cap bei 100 bleibt.
AGENT_BOOST_ENABLED   = True
AGENT_BOOST_MAX_AGE_H = 4

# ── Fresh-KI-Signal für Backtest-Append (KI-Score-Coverage-Fix, 11.10.2026) ──
# Behebt die Diagnose 10.10.2026: ki_signal_score im Backtest stammte vom
# letzten COMMITTETEN ki_agent-Tick (Cron-Kollision postclose/ki_agent,
# bis zu Stunden alt, kennt die heutige finale Top-10 noch nicht — nur
# 30% Coverage). Der postclose-Daily-Run berechnet jetzt synchron, direkt
# vor dem Backtest-Append, EINEN frischen KI-Wert GENAU für seine eigenen
# finalen Top-10-Ticker (ruft ki_agent._process_ticker() wieder, lazy
# importiert). Fließt NIE in score()/Ranking/Push/Conviction zurück — nur
# in den Backtest-Record (ki_signal_score + neues Feld ki_signal_ts).
# Zeitbudget: Daily-Run dauert heute empirisch ~70-85s gesamt (5 Workflow-
# Läufe 08.-10.10.2026 geprüft, GitHub-Actions-API), Timeout-Budget ist
# 10 min — reichlich Puffer für 10 Ticker.
FRESH_KI_SIGNAL_ENABLED     = True
FRESH_KI_SIGNAL_MAX_WORKERS = 8     # parallele Ticker (max. 10 pro Top-10)
FRESH_KI_SIGNAL_TIMEOUT_S   = 60    # pro Ticker-Future; Einzel-Fetcher haben
                                    # eigene, kürzere HTTP-Timeouts darunter

# ── Pump & Dump Filter ──────────────────────────────────────────────────────
# Warnende Badges, kein Ausschluss. Zwei Erkennungspfade:
#   Flag 1: Kurs +30% in 5T UND Volumen-Rückgang (rvol_today < rvol_yesterday)
#   Flag 2: RSI > 80 UND Kurs +20% in 5T
PD_FILTER_ENABLED      = True
PD_GAIN_5D_THRESHOLD   = 0.30
PD_GAIN_5D_RSI_THRESHOLD = 0.20
PD_RSI_THRESHOLD       = 80

# ── Risk/Reward in KI-Analyse ───────────────────────────────────────────────
# Claude muss Stop-Loss, zwei Profit-Targets und R/R-Ratio ausgeben.
SHOW_RISK_REWARD          = True
RISK_REWARD_STOP_PCT      = 0.15   # 15% unter Entry
RISK_REWARD_TARGET1_PCT   = 0.20   # +20% erstes Ziel (Short-Covering)
RISK_REWARD_TARGET2_PCT   = 0.50   # +50% Squeeze-Szenario

# ── Short-Druck Indikator (Short Ladder Attack Detection) ────────────────────
# Erkennt koordinierten Verkaufsdruck: hoher SSR + fallender Kurs + hohes
# Volumen + hoher Short Float → klassisches Squeeze-Vorläufer-Signal.
SHORT_PRESSURE_SSR_MIN   = 0.60    # FINRA Daily SSR ≥ 60 %
SHORT_PRESSURE_CHG_MIN   = -0.08   # Kurs ≥ −8 %
SHORT_PRESSURE_CHG_MAX   = -0.02   # Kurs ≤ −2 %
SHORT_PRESSURE_SF_MIN    = 0.25    # Short Float ≥ 25 %
SHORT_PRESSURE_RVOL_MIN  = 1.5     # Rel. Volumen ≥ 1,5×
SHORT_PRESSURE_BONUS     = 5       # Katalysator-Score-Bonus

# ── Gamma Squeeze Detection ──────────────────────────────────────────────────
# Summiert Call-Open-Interest im Bereich ATM ±10 % über die nächsten 2
# Verfallstermine (≤ 14 Tage) und normalisiert auf durchschnittliches
# Handelsvolumen:  gamma_pressure = atm_call_oi × current_price / avg_vol_20d
# Schwellenwerte: ≥ 0.5 = möglich, ≥ 2.0 = wahrscheinlich.
GAMMA_SQUEEZE_ENABLED    = True
GAMMA_ATM_RANGE          = 0.10    # ATM ±10 % Strike-Fenster
GAMMA_MAX_DAYS_TO_EXPIRY = 14      # nur kurzlaufende Optionen zählen
GAMMA_NUM_EXPIRIES       = 2       # erste 2 Verfallstermine summieren
GAMMA_POSSIBLE_THRESHOLD = 0.5     # gamma_pressure ≥ 0.5 → möglich
GAMMA_LIKELY_THRESHOLD   = 2.0     # gamma_pressure ≥ 2.0 → wahrscheinlich
GAMMA_BONUS_POSSIBLE     = 8       # Katalysator-Bonus bei möglich
GAMMA_BONUS_LIKELY       = 15      # Katalysator-Bonus bei wahrscheinlich

# ── Borrow-Rate-Quelle (Cost-to-Borrow, %/Jahr) ──────────────────────────────
# Quellenwechsel 01.06.2026: ursprüngliche IBKR-.php-Scrape ist seit ~Mai 2026
# HTTP 404 (Daily-Log: "IBKR Borrow Rate: HTTP 404 — Seite nicht gefunden").
# Ersatz: iBorrowDesk-JSON-API (Aufbereitung derselben IBKR-Daten, pro-Ticker,
# 31.05. Live-verifiziert: HTTP 200, daily-Liste mit fee-Prozentsatz).
#
# Konstanten-Naming bleibt "IBKR_*" aus Aufrufer-Stabilität — der Code-Touch
# beschränkt sich auf den Fetcher-Body. Cleanup (Umbenennung in IBORROWDESK_*)
# später in eigenem Doku-/Refactor-PR. Score-Schwellen (LOW/HIGH/BONUS_*)
# bleiben unverändert — quellen-unabhängig.
#
# DORMANT seit 01.08.2026 (Muster earningswhispers/stocktwits): iBorrowDesk ist
# seit 23.07.2026 tot (9 Tage 10/10-Fail, keine Recovery). Wegwerf-Probe 01.08.
# fand KEINE kostenlose, Actions-erreichbare Cost-to-Borrow-Quelle: IBKR-Public-
# usa.txt ist aus dem Runner unerreichbar (4× 30s-Timeout, öffentliches File
# eingestellt), stockanalysis-CTB ist paywalled/404. Ein Bonus, der nie mehr
# anspringen kann, plus eine ewig leere Anzeige wäre "Halbtotes" — deshalb aus.
# Schwellen/Boni UNVERÄNDERT (Bonus war seit 23.07. faktisch 0). Orchestrator
# fetch_borrow_metrics bleibt als Einhängepunkt und ist per Flag wieder
# aktivierbar, falls eine freie Quelle auftaucht (z.B. SEC Rule 10c-1a Loan-
# Dissemination, sobald öffentlich maschinen-lesbar) — kein Fälligkeitsdatum.
IBKR_BORROW_ENABLED      = False
IBORROWDESK_URL_TEMPLATE = "https://iborrowdesk.com/api/ticker/{ticker}"
IBKR_BORROW_TIMEOUT      = 8        # (connect, read) Tupel-Timeout
IBKR_BORROW_LOW          = 10.0     # < 10 %/Jahr → grau (günstig)
IBKR_BORROW_HIGH         = 50.0     # > 50 %/Jahr → rot (sehr teuer für Shorts)
IBKR_BORROW_BONUS_HOT    = 8        # Katalysator-Bonus bei > 50 %/Jahr
IBKR_BORROW_BONUS_EXTREME = 15      # Katalysator-Bonus bei > 100 %/Jahr

# ── CTB + Utilization (Display-Only, kein Score-Einfluss) ────────────────────
# Stockanalysis.com zeigt auf der Stock-Page borrow-Metriken — Cost-to-Borrow
# (jährliche Leihgebühr in %) und Utilization (%-Anteil des Floats, der
# aktuell verliehen ist). Beide Werte fließen NICHT in den Score; sie werden
# nur in der Detail-Ansicht angezeigt und in app_data.json persistiert
# (für spätere Auswertung). Fallback bei CTB: IBKR-Borrow-Rate-Tabelle
# (gleiche Daten in $/Jahr-Form, IBKR_BORROW_URL). Bei Stockanalysis-
# 403/Parse-Fehler: silently None.
#
# DORMANT seit 01.08.2026 (zusammen mit IBKR_BORROW_ENABLED): die stockanalysis-
# CTB-Route liefert nichts mehr (Probe 01.08.: /short-interest/ HTTP 404 für
# ALLE Ticker inkl. AAPL/MSFT, Haupt-Seite paywalled → CTB=None). Zusammen mit
# dem toten iBorrowDesk-Fallback ist die gesamte Borrow-Kette ohne freie Quelle.
# BEIDE Flags aus → der Orchestrator-Loop (generate_report) wird komplett
# übersprungen: kein Fetch, kein provider_health-"borrow"-Record (kein Dauer-
# 10/10-Fail-Warn mehr), cost_to_borrow/borrow_rate bleiben None.
STOCKANALYSIS_BORROW_ENABLED = False
STOCKANALYSIS_BORROW_TIMEOUT = 8

# ── Put/Call-Ratio in Katalysator-Sub-Score ─────────────────────────────────
# PC-Ratio < 0.5 = bullisch (viele Calls) → +Bonus
# PC-Ratio > 1.5 = bearisch (viele Puts)  → -Malus
PC_RATIO_BULL_THRESHOLD = 0.5
PC_RATIO_BEAR_THRESHOLD = 1.5
PC_RATIO_BULL_BONUS     = 5
PC_RATIO_BEAR_MALUS     = 3

# ── Relative Stärke vs. SPY in Timing-Sub-Score ─────────────────────────────
# Squeezes sind oft idiosynkratisch — die Sektor-Korrelation ist gering, der
# breite Markt-Benchmark (SPY ≙ ^GSPC) trennt die Outperformer schärfer.
# Lineare Skalierung von 0 bis ±RS_SPY_THRESHOLD_PCT auf 0..±RS_SPY_PTS_MAX.
RS_SPY_THRESHOLD_PCT   = 5.0   # ±% relative Outperformance für volle Punkte
RS_SPY_PTS_MAX         = 3     # max. ±Punkte (symmetrisch)

# ── Gap & Hold (Eröffnungs-Stärke + Tagesverlauf) ────────────────────────────
# Misst die Stärke des Eröffnungs-Gaps und ob das Gap im Tagesverlauf
# gehalten wird (EOD). Lesart:
#   gap_pct       = (today_open  − yesterday_close) / yesterday_close × 100
#   hold_threshold = today_open + GAP_HOLD_FACTOR × (today_open − yesterday_close)
# Punkte:
#   today_close > hold_threshold      → strong_hold (+GAP_PTS_STRONG_HOLD)
#   today_close zwischen open/threshold → weak_hold (+GAP_PTS_WEAK_HOLD)
#   today_close < yesterday_close      → fail (Bull-Trap, GAP_PTS_FAIL = −3)
# Gilt nur bei gap_pct ≥ GAP_THRESHOLD_PCT; sonst no_gap (0).
GAP_THRESHOLD_PCT      = 3.0
GAP_HOLD_FACTOR        = 0.5
GAP_PTS_STRONG_HOLD    = 5
GAP_PTS_WEAK_HOLD      = 2
GAP_PTS_FAIL           = -3

# ── Historischer Squeeze-Check als Score-Malus ──────────────────────────────
# Falls der Ticker innerhalb der letzten 30 / 90 Tage bereits einen Squeeze
# durchlebt hat, ist das verbleibende Potenzial eingeschränkt → Abzug.
SQUEEZE_HIST_MALUS_30D = 5
SQUEEZE_HIST_MALUS_90D = 3


# ── SEC 13F (Institutional Holdings Snapshot) ──────────────────────────────
# False: fetch_sec_13f() wird im Daily-Run übersprungen.
#        Seit Monaten ~0 Treffer pro Run bei ~0,5 s Kosten; kein Wertbeitrag.
# True:  Reaktiviert den parallelen SEC-EDGAR-Scan für US-Top-10.
SEC_13F_ENABLED = False

# ── Zusätzliche Datenquellen (erweiterte Kandidaten-Vielfalt, 2026-04) ───────
# 1) Finviz-Screener als zusätzliche Quelle (nicht nur Fallback)
FINVIZ_SCREENER_ENABLED = True
FINVIZ_MAX_TICKERS      = 50
# 2) Stockanalysis.com Wochen-SI: für US-Top-10 überschreiben
STOCKANALYSIS_SI_ENABLED = False  # 05.06.2026 deaktiviert — SI-Scrape strukturell tot seit 15.05. (149/149 Calls fail, http=None, IBKR-Klasse); yfinance trägt short_float faktisch seit 3 Wochen, kein Datenverlust. Borrow-Pfad (STOCKANALYSIS_BORROW_ENABLED/iBorrowDesk) unberührt
STOCKANALYSIS_SI_MAX_AGE_DAYS = 7
# 3) EarningsWhispers-RSS für präzisere Earnings-Termine (einmal pro Run)
EARNINGSWHISPERS_ENABLED = False  # 18.05.2026 deaktiviert — RSS-Feed tot (Probe 4 + 12/13), keine maschinen-lesbare Alternative; yfinance trägt
# 4) Zusätzliche Yahoo-US-Screener (erweitert den Pool)
EXTRA_SCREENERS = ["undervalued_growth_stocks", "day_gainers"]

# ── source_pools — Kandidaten-Herkunfts-Vokabular (additiv, DESKRIPTIV) ───────
# Granulare Pool-Identifikatoren, die pro postclose-Top-10-Record im
# ``source_pools``-LISTEN-Feld erfasst werden. Multi-Membership ist real (ein
# Ticker kann aus day_gainers UND most_shorted stammen) — der Overlap IST
# Information, deshalb LISTE statt Einzelwert und beim Dedupe MERGEN statt
# first-win. REINE Entry-Zeit-Provenienz — von KEINEM Score-/Filter-/Ranking-
# Pfad gelesen (Grep-verankert in mock_test_source_pool.py). Der grobe
# ``source``-String (ranking-relevant in generate_report.py Tier-2:
# ``source == "yahoo_most_shorted"``) bleibt UNBERÜHRT; source_pools ist ein
# paralleles, granulares Feld.
SOURCE_POOL_YAHOO_PREFIX = "yahoo_"        # + screener_id (granular, nicht kollabiert)
SOURCE_POOL_FINVIZ_V141  = "finviz_v141"   # v141-Fallback (nur wenn Yahoo=0)
SOURCE_POOL_FINVIZ_V111  = "finviz_v111"   # v111-Parallel-Supplement
SOURCE_POOL_MANUAL       = "manual"        # persönliche Watchlist / offene Position

# Geschlossenes Vokabular (fest, wie andere Feld-Enums). Yahoo-Einträge sind
# ``yahoo_<screener_id>`` für jeden screener_id in _YF_SCREENERS (Basis-Liste +
# EXTRA_SCREENERS). Bei neuem Screener/neuer Quelle: hier ergänzen.
SOURCE_POOL_VOCABULARY = frozenset(
    {SOURCE_POOL_FINVIZ_V141, SOURCE_POOL_FINVIZ_V111, SOURCE_POOL_MANUAL}
    | {SOURCE_POOL_YAHOO_PREFIX + _sid for _sid in (
        "most_shorted_stocks", "small_cap_gainers", "aggressive_small_caps",
    )}
    | {SOURCE_POOL_YAHOO_PREFIX + _sid for _sid in EXTRA_SCREENERS}
)

# ── Farbschwellen der Kennzahlenkacheln ──────────────────────────────────────
SF_GREEN   = 30.0   # % Short Float ≥ 30 → grün
SF_ORANGE  = 15.0   # % Short Float 15-29 → orange, <15 → rot
SR_GREEN   =  8.0   # Days to Cover ≥ 8 → grün
SR_ORANGE  =  3.0   # Days to Cover 3-7 → orange, <3 → rot
RV_GREEN   =  3.0   # Rel. Volumen ≥ 3× → grün
RV_ORANGE  =  1.5   # Rel. Volumen 1.5-2.9 → orange, <1.5 → rot
MOM_GREEN  =  5.0   # Kursmomentum ≥ +5 % → grün
MOM_ORANGE = -5.0   # Kursmomentum -5…+5 % → orange, <-5 → rot

# ── FINRA-Trend-Bonus / Kombinationsbonus ────────────────────────────────────
FINRA_BONUS_MAX          = 5    # max. Bonus bei steigender FINRA-Short-Vol
FINRA_ACCELERATION_BONUS = 7    # erhöhter Bonus bei Beschleunigung
COMBO_BONUS              = 5    # Synergie-Bonus ≥ 3 von 4 Faktoren stark (generate_report.score)

# ── KI-Agent Perfect-Storm Multiplikator ─────────────────────────────────────
# Gestaffelter Score-Multiplikator wenn mehrere Trigger-Typen gleichzeitig
# aktiv sind (RVOL ≥ 2× · |chg| ≥ 3 % · News-Score ≥ 10 · Earnings ≤ 7 d).
# Belohnt synchrones Ausschlagen mehrerer Signale exponentiell statt linear.
COMBO_MULT_2     = 1.10   # 2/4 Trigger
COMBO_MULT_3     = 1.20   # 3/4 Trigger
COMBO_MULT_4     = 1.35   # 4/4 — Perfect Storm
COMBO_RVOL_MIN   = 2.0
COMBO_CHG_MIN    = 3.0
COMBO_NEWS_MIN   = 10

# ── StockTwits Sentiment (öffentliche Read-API) ──────────────────────────────
# https://api.stocktwits.com/api/2/streams/symbol/{SYM}.json
# Bei Rate-Limit (200 req/h pro IP) oder HTTP-Fehler → stiller 0-Pkt-Fallback.
STOCKTWITS_ENABLED      = False  # 18.05.2026 deaktiviert — Production-Fails seit 15.05. (14/14 parallel), Sentiment-Bonus nicht zentral
STOCKTWITS_TIMEOUT      = 5    # Sekunden
STOCKTWITS_BULL_STRONG  = 15   # Bullish-Ratio > 0.70 + Volume > 10/h
STOCKTWITS_BULL_WEAK    = 8    # Bullish-Ratio > 0.60
STOCKTWITS_BEAR_MALUS   = 5    # Bearish-Ratio > 0.70 → -Pkt

# ── Float-Turnover (Timing-Sub-Signal) ───────────────────────────────────────
# Vol/Float misst absolute Marktdurchdringung pro Tag — komplementär zu RVOL
# (relative Abweichung vs. 20-Tage-Schnitt). Punkte zählen on-top zum Score
# und werden im Timing-Sub-Score-Block aufaddiert (SUB_TIMING_MAX 25 → 30).
FLOAT_TURNOVER_LOW       = 0.5
FLOAT_TURNOVER_MID       = 1.0
FLOAT_TURNOVER_HIGH      = 2.0
FLOAT_TURNOVER_PTS_LOW   = 3
FLOAT_TURNOVER_PTS_MID   = 6
FLOAT_TURNOVER_PTS_HIGH  = 10

# ── News-Sentiment-Decay nach Alter ──────────────────────────────────────────
# Frische News scoren stärker als alte: pro News-Item wird ein Tages-Alter
# berechnet (basierend auf dem ``ts``-Feld aus dem RSS-pubDate) und das
# Keyword-Match mit dem entsprechenden Gewicht multipliziert. Items älter
# als die größte Stufe → weight 0.0 (effektiv ignoriert). Fallback bei
# fehlendem/korrupten ``ts``: weight 0.5 (Mittelwert, statt Item zu
# verwerfen). Items aus der „Zukunft" (negative Alter durch Clock-Drift)
# bekommen weight 1.0.
NEWS_DECAY_WEIGHTS       = {
    0: 1.0,   # heute
    1: 0.7,   # gestern
    2: 0.4,   # vorgestern
    3: 0.2,   # 3 Tage alt
}
NEWS_DECAY_FALLBACK      = 0.5   # weight bei fehlendem/parse-fehlerhaftem ts

# Max-Age-Cutoff für die ANZEIGE-Liste (Diagnose: 5 Monate alter, themen-
# fremder Artikel tauchte bei PLCE als Top-3-News auf, weil Yahoo aktuell
# nichts Frischeres lieferte — NEWS_DECAY_WEIGHTS gewichtet alte Items nur
# beim Score-Bonus auf 0 herunter, entfernt sie aber nicht aus der Liste).
# 30 Tage bewusst deutlich großzügiger als die Decay-Stufen oben (max. 3
# Tage) — die Decay-Gewichtung beantwortet "wie stark zählt das für den
# Score", der Anzeige-Cutoff nur "ist das überhaupt noch zeigenswert".
# 14 Tage wären zu aggressiv gewesen (hätte in einer Stichprobe der
# damaligen Top-10 zusätzlich mehrere Ticker mit noch plausibel aktuellen
# 13-27-Tage-Items leergeräumt); 30 Tage schneiden gezielt nur die klaren
# Alt-Fälle (100+ Tage) heraus. Items mit fehlendem/unparsebarem ``ts``
# werden NICHT verworfen (Alter unbekannt ≠ alt — Fallback wie bei
# NEWS_DECAY_FALLBACK: im Zweifel behalten, nicht wegfiltern).
NEWS_MAX_AGE_DAYS_DISPLAY = 30

# ── News-Coverage-Watchdog (21.10.2026) ──────────────────────────────────────
# Befund 21.10.2026: ab 02.10. 02:16 UTC zeigten ALLE Karten (Top-10 +
# Watchlist) "Keine Nachrichten verfügbar" — ``get_yahoo_news()`` (yfinance
# ``stk.news``) lieferte in jedem Lauf 0 Items, ohne dass ein Wächter das
# bemerkt hat (kein persistierter Zähler existierte für diesen Pfad — siehe
# SESSION_HANDOVER.md Lit-Check/Befund-Eintrag 21.10.2026 für die volle
# Diagnose). ki_agent.py's EIGENE, unabhängige News-Pipeline (5 RSS-Quellen,
# Tier-3 ``news_rss``-Provider-Health) lief unbemerkt davon unverändert
# weiter — daher zeigte der KI-Block weiterhin News-Treffer, während die
# Karte "Keine Nachrichten" zeigte (zwei getrennte Pipelines, siehe unten).
#
# Flag schaltet BEIDE neuen Bausteine gemeinsam ab (Fallback-Quelle in
# get_combined_news UND die Persistenz-Datei/Digest-Zeile) — rein additiv,
# kein Einfluss auf score()/Top-10/Push/Conviction (nur Anzeige-Teilwert
# Katalysator-Sub-Score + Karten-Text).
NEWS_COVERAGE_LOG_ENABLED = True
NEWS_COVERAGE_LOG_FILE    = "news_coverage_history.jsonl"

# Digest-Warnschwelle: "0 Items in ALLEN Läufen der letzten N Stunden" löst
# eine Warnzeile aus (bewusst streng — einzelne Ticker haben legitim keine
# Nachrichten, daher wird NICHT pro Ticker/Lauf, sondern über das gesamte
# Fenster aggregiert). Feintuning erst nach einer Live-Baseline (Wiedervorlage
# ~10 Handelstage, siehe open_items.json).
NEWS_COVERAGE_WARN_WINDOW_HOURS = 24

# ── Generischer Daten-Abdeckungs-Wächter (21.10.2026) ────────────────────────
# Folge-PR zum News-Coverage-Watchdog: 6 weitere externe Quellen hatten laut
# Inventur (open_items.json "datenquellen-coverage-inventur") KEINEN
# persistierten Pro-Lauf-Abdeckungszähler/Digest-Alarm — ein stiller
# Totalausfall (wie der 19-Tage-Karten-News-Ausfall) könnte ebenso lange
# unbemerkt bleiben. EIN generisches Schema (statt 6 Spezialdateien) —
# Begründung: die 6 Quellen sind strukturell identisch (einfacher
# Call-Erfolg/-Fehlschlag ohne Top10/Watchlist-Split, ohne Fallback-Logik wie
# bei news_coverage_history.jsonl) → EIN Persist-/Digest-Zeilen-Helfer mit
# ``quelle`` als Datenfeld statt 6×Code-Duplikat (Single-Source-of-Truth,
# analog ``DATASOURCE_LABELS``). ``news_coverage_history.jsonl`` bleibt
# UNVERÄNDERT bestehen (eigenes, reicheres Schema mit RSS-Fallback +
# Top-10/Watchlist-Split passt nicht verlustfrei in die generische Form).
#
# "Abdeckung" bedeutet hier: hat der zugrundeliegende Provider-Call
# tatsächlich GEANTWORTET (kein Netzwerk-/Parse-Fehler) — NICHT ob das
# Ergebnis inhaltlich nicht-leer war. Diese Trennung ist entscheidend: ein
# Ticker ohne Optionskette, ohne anstehenden Earnings-Termin oder ohne
# Insider-Käufe ist ein LEGITIMES Nicht-Ergebnis (kein Fund), keine
# Provider-Störung — nur ein echter Fehler (Exception/Timeout/HTTP-Fehler)
# zählt als "nicht erhalten". Reine Side-Effect-Zähler in den jeweiligen
# Except-Zweigen — KEINE Änderung an Rückgabewerten/Verhalten (Test-Beleg:
# identisches Verhalten mit/ohne Instrumentierung).
COVERAGE_LOG_ENABLED = True
COVERAGE_LOG_FILE    = "coverage_history.jsonl"

# Bekannte Quellen-IDs (für die Digest-Übersichtszeile "N von M Quellen
# unter Baseline" — iteriert über ALLE hier gelisteten IDs, nicht nur über
# die, für die bereits eine Zeile existiert).
COVERAGE_QUELLEN = [
    "options_atm", "earnings_date", "earnings_surprise",
    "reddit_mentions", "fda_calendar", "openinsider",
    "apewisdom_shadow",
]

# Digest-Warnschwelle je Quelle: "0 erhalten in ALLEN Läufen der letzten N
# Stunden, UND erwartet > 0" löst eine Warnzeile aus — identisches Prinzip
# zu NEWS_COVERAGE_WARN_WINDOW_HOURS. Bewusst streng (Feintuning erst nach
# Live-Baseline, Wiedervorlage ~10 Handelstage, siehe open_items.json
# "coverage-waechter-baseline").
COVERAGE_WARN_WINDOW_HOURS = 24

# ── Stiller-Leer-Ausfall-Erweiterung (22.10.2026) ────────────────────────────
# Lücke in der PR vom 21.10.2026: "erhalten" (n_erhalten) misst nur, ob der
# Provider-Call OHNE Exception antwortete — ein stiller Ausfall, bei dem die
# Quelle antwortet, aber (ohne Fehler) leer/None liefert, blieb unsichtbar.
# Genau dieses Muster ließ die Karten-News 19 Tage unbemerkt (#593). Neues
# Feld ``n_mit_daten`` (additiv in coverage_history.jsonl) misst die
# inhaltliche Nicht-Leere — unabhängig davon, ob die Leere "legitim" war.
#
# ZWEI Fenster, weil die Quellen unterschiedlich dicht sind:
# - options_atm/earnings_date: pro Lauf werden mehrere Top-5/Top-10-Ticker
#   gleichzeitig abgefragt — ein Tag mit 0 Treffern bei ALLEN Tickern ist
#   schon verdächtig, 24h reichen.
# - earnings_surprise/reddit_mentions/fda_calendar/openinsider: ein
#   einzelner leerer Tag (keine Earnings-Historie-Treffer, keine Reddit-
#   Mentions, kein PDUFA-Approval, kein Insider-Kauf) ist VÖLLIG normal —
#   erst 0 Treffer über 7 Tage hinweg ist ein plausibles Ausfallsignal.
COVERAGE_SILENT_EMPTY_WINDOW_HOURS_DENSE  = 24       # options_atm, earnings_date
COVERAGE_SILENT_EMPTY_WINDOW_HOURS_SPARSE = 24 * 7   # die übrigen 4 Quellen
COVERAGE_SILENT_EMPTY_DENSE_QUELLEN = ["options_atm", "earnings_date"]
COVERAGE_SILENT_EMPTY_SPARSE_QUELLEN = [
    "earnings_surprise", "reddit_mentions", "fda_calendar", "openinsider",
    "apewisdom_shadow",
]

# ── Reddit-Aufmerksamkeits-Schattensammlung (ApeWisdom, 23.10.2026) ──────────
# Easy-Entscheid 23.10.2026: Ersatz für die seit mind. 27.07.2026 toten
# ki_agent.py-Quellen reddit_mentions/openinsider/fda_calendar NICHT in den
# ki_signal_score zurückfließen lassen, bevor die laufende KI-Score-Freeze-
# Auswertung (PR #597/#598, n=0/250 Stand 22.10.2026) abgeschlossen ist.
# Diese Sammlung ist bewusst eine SEPARATE, rein additive Zeitreihe —
# KEIN Ersatz für ki_agent.fetch_reddit_mentions (die alte, tote Quelle bleibt
# unverändert im Code stehen, siehe PR #599-Bericht). Quelle: ApeWisdom
# (apewisdom.io/api), öffentliche REST-API ohne Key/Login, dediziert für
# Reddit-Stock-Mentions gebaut (laut Produktbeschreibung — Rate-Limit
# undokumentiert, Community-Berichte nennen ~20 Req/Min/IP; diese Sammlung
# bleibt mit max. 2×2=4 Requests/Tag weit darunter). Erreichbarkeit vom
# GitHub-Actions-Runner ist aus dieser Sandbox NICHT prüfbar (Netzwerk-Policy
# blockt den Domain-Zugriff hier) — erster echter Lauf ist der Beleg.
#
# Flag schaltet den gesamten Baustein ab (Fetch + Persistenz + Coverage-
# Zeile) — additiv, KEIN Einfluss auf score()/ki_signal_score/apply_agent_
# boost/Top-10/Filter/Push/Conviction. Siehe open_items.json
# "reddit-shadow-apewisdom".
APEWISDOM_SHADOW_ENABLED     = True
APEWISDOM_ATTENTION_LOG_FILE = "apewisdom_attention_history.jsonl"
APEWISDOM_API_FILTER         = "all-stocks"
# N Seiten × 100 Einträge = Top-(N×100) meistdiskutierte Ticker auf Reddit an
# diesem Tag — EIN Abruf der Gesamtliste statt pro-Ticker-Abfragen (Easy-
# Vorgabe 23.10.2026). Lokal gegen den Monitored-Pool (Top-10 ∪ Watchlist)
# gefiltert; Ticker außerhalb der Top-(N×100) gelten als "nicht erwähnt"
# (legitim leer, kein Fehler). Schwelle unkalibriert — Wiedervorlage nach
# Live-Baseline (siehe open_items.json).
# 02.11.2026 (Easy-Entscheid Monatsrundgang, B2): 2 → 5 Seiten (Top-500)
# als befristeter Test 02.–16.11.2026; Abbruchkriterium VORAB: Treffer-
# Quote < 15 % → Quelle abschalten (open_items "apewisdom-abdeckung").
# Laufzeit-Obergrenze: 5 × APEWISDOM_API_TIMEOUT = 50 s nur bei Komplett-
# Timeout, Fetch bleibt fail-soft (Fehler → {} → FetchFailed im Coverage-
# Wächter, kein Daily-Run-Abbruch).
APEWISDOM_API_PAGES   = 5
APEWISDOM_API_TIMEOUT = 10

# ── Unusual Options Activity (UOA) — yfinance Options-Chain ──────────────────
# Bewertet ungewöhnliche Optionsaktivität pro Ticker:
#   • Call-Vol/OI > 5× im ATM-Bereich (±10 % Strike)  → +UOA_ATM_STRONG Pkt
#   • Call-Vol/OI > 3× im ATM-Bereich (±10 % Strike)  → +UOA_ATM_WEAK   Pkt (5× Vorrang)
#   • Gesamt-Call-Volume > 2× Gesamt-Put-Volume       → +UOA_CP_BIAS    Pkt
# Genutzt in compute_signal(); Werte landen in agent_signals.json (uoa_score,
# uoa_drivers) und werden im nächsten Daily-Run auf der Kachel sichtbar.
UOA_ENABLED             = True
UOA_EXPIRATION_MAX_DAYS = 30
UOA_ATM_BAND_PCT        = 0.10  # ±10 % um Spot
UOA_VOL_OI_STRONG       = 5.0   # Call-Vol/OI Schwelle stark
UOA_VOL_OI_WEAK         = 3.0   # Call-Vol/OI Schwelle schwach
UOA_CP_RATIO            = 2.0   # Call/Put-Volume Schwelle
UOA_ATM_STRONG          = 20    # Pkt bei Vol/OI > UOA_VOL_OI_STRONG
UOA_ATM_WEAK            = 10    # Pkt bei Vol/OI > UOA_VOL_OI_WEAK
UOA_CP_BIAS             = 10    # Pkt bei Call/Put > UOA_CP_RATIO

# ── RVOL High-Alert + Velocity (KI-Agent) ────────────────────────────────────
# Zusätzliche Boni über die bestehenden TRIGGER_RVOL_2X/4X-Stufen hinaus:
#   ≥ 3 ×  → +RVOL_HIGH_BONUS    Pkt + ⚡-Marker im Driver
#   ≥ 5 ×  → +RVOL_EXTREME_BONUS Pkt + 🚀-Marker
# Velocity-Alert: wenn der RVOL eines Tickers zwischen zwei KI-Agent-Runs
# (alle 2 h) um Faktor ≥ RVOL_VELOCITY_FACTOR steigt → +RVOL_VELOCITY_BONUS.
RVOL_HIGH_THRESHOLD     = 3.0
RVOL_HIGH_BONUS         = 10
RVOL_EXTREME_THRESHOLD  = 5.0
RVOL_EXTREME_BONUS      = 15
RVOL_VELOCITY_FACTOR    = 1.5   # current / previous
RVOL_VELOCITY_BONUS     = 8
RVOL_VELOCITY_MIN       = 1.5   # current_rvol-Mindestschwelle für Velocity-Check

# ── RVOL-Normalisierung (Score-Inflation-Fix, Phase 1 PR-α, OFF by default) ──
# Behebt premarket→postclose-Score-Drift: 20d-Avg-RVOL ist im premarket-Run
# strukturell unter-skaliert (today_vol kumuliert intraday, 20d-Nenner fix).
# Diagnose 16.05.2026: Mean Drift +3.87 Pkt, Median +1.42 Pkt, dramatische
# Spitzen +40.2 Pkt (DMRC 13.05.2026 RVOL 0.4→2.4).
#
# Schalter-Logik (`generate_report.py:_normalize_rvol`):
#   - ENABLED=False (Default): return raw_vol / avg_20d (Status quo)
#   - ENABLED=True:
#       premarket (< 13:30 UTC): raw_vol / (avg_20d × PREMARKET_RVOL_SCALER)
#       intraday  (13:30-20:00): raw_vol / (avg_20d × max(h/6.5, INTRADAY_RVOL_MIN_FRAC))
#       postclose (≥ 20:00 UTC): raw_vol / avg_20d (unverändert, EOD-Wahrheit)
#   ACHTUNG (02.11.2026): die UTC-Grenzen oben sind nur die SOMMERZEIT-Projektion
#   (EDT); im Winter 14:30/21:00 UTC. Umstellung in _normalize_rvol offen
#   (geschützte Funktion, open_items us-boersenzeiten-fest-utc).
#
# PR-α (diese PR): Helper + Konstanten, ENABLED=False. Kein Verhaltens-Drift.
# PR-β: 14 Tage Empirik-Daten sammeln über rvol_20d in agent_signals.json.
# PR-γ: Aktivierung (ENABLED=True) nach Daten-Validierung + ggf. PREMARKET_RVOL_SCALER-
#        Re-Kalibrierung statt 0.10-Daumenwert.
RVOL_NORMALIZATION_ENABLED = False
PREMARKET_RVOL_SCALER      = 0.10  # Premarket-Volumen typisch ~10 % des Tagesvolumens
INTRADAY_RVOL_MIN_FRAC     = 0.10  # Floor gegen Division-Explosion in ersten Open-Minuten

# Backtest-Marker für die Score-Normalisierungs-Welle (PR-γ-1, additiv).
# Jeder neue backtest_history.json-Eintrag traegt diesen Wert. Damit die
# 30.06.-Auswertung pre-γ (raw-RVOL) sauber von post-γ (normalized-RVOL)
# trennen kann — sonst Confounder analog Bootstrap-vs-Live (#238).
# 1 = pre-γ (heutiger Stand, RVOL_NORMALIZATION_ENABLED=False)
# 2 = post-γ (wird in PR-γ-2 auf 2 gesetzt zusammen mit ENABLED=True)
SCORE_NORMALIZATION_VERSION = 1

# Soll-Wert für das Daten-Reife-Gate (Health-Check S13). Deklariert den
# ERWARTETEN Zustand von RVOL_NORMALIZATION_ENABLED. Solange γ-2 bewusst
# aus ist, Soll == Ist == False → Gate still. Sobald γ-2 laufen SOLL, hier
# auf True setzen — bleibt das Flag oben dann noch False, meldet S13 eine
# Soll-Ist-Drift (warn). Bewusst EINZIGER Soll-Haken (kein Soll-System).
EXPECTED_RVOL_NORMALIZATION = False

# Konsistenz-Wächter (Projekt C, Health-Check S13) — Single-Source der
# deklarierten SOLL-config-Zustände. S13 liest den IST live via
# getattr(config, name) und WARNt pro driftendem Wert. EIN Dict statt
# mehrerer EXPECTED_*-Paare: generischer Loop, kein Per-Konstante-kwarg-
# Plumbing, und EXPECTED_RVOL_NORMALIZATION (PR #297) wird wiederverwendet
# statt dupliziert.
#
# AUFNAHME-REGEL: nur STABILE, getattr-lesbare Konstanten, deren STILLER
# Drift echten Schaden anrichtet. NICHT aufnehmen: volatile Tunables
# (Conviction-Schwellen, Provider-ENABLED-Flags, Override-Dicts), Crons
# (Drift entsteht zur Laufzeit, nicht im Wert → S11/S12) oder Code-Literale
# (schema_v==4 → AST nötig). Bei γ-2: SCORE_NORMALIZATION_VERSION-Soll
# gemeinsam mit RVOL auf 2/True ziehen (gepaart).
CONSISTENCY_EXPECTED_STATE = {
    "RVOL_NORMALIZATION_ENABLED":  EXPECTED_RVOL_NORMALIZATION,  # 1× ever (γ-2)
    "SCORE_NORMALIZATION_VERSION": 1,   # pre-γ; bei γ-2 gepaart auf 2
    "EARLINESS_FORMULA_VERSION":   2,   # Fall auf 1 = Conviction-Earliness-Bruch
}

# ── FINRA-Trend-Konfiguration ────────────────────────────────────────────────
# Stabilisiert 2026-04: 12 Handelstage statt 6, 6 Mindest-Datenpunkte
# statt 3 — deutlich weniger Tagesausreißer, dafür mehr „Keine Daten" bei
# Nischen-Tickern mit wenig FINRA-Historie (gewollt).
SI_TREND_PERIODS        = 12    # FINRA Daily Short Volume; 12 ≈ 2,5 Wochen
SI_TREND_MIN_DATAPOINTS = 6     # Min. signifikante Datenpunkte für Trend
SI_TREND_UP_THRESHOLD   =  0.10 # ≥+10 % → steigend
SI_TREND_DOWN_THRESHOLD = -0.10 # ≤-10 % → fallend

# ── FINRA-Publikations-Kalender (Basis für si_velocity_pub Look-Ahead-Filter) ─
# FINRA Rule 4560: Short Interest Reports werden ~7 Handelstage NACH dem
# Settlement-Stichtag öffentlich (Dissemination-Delay). Diese Konstante
# kapselt den Offset, damit spätere Regel-Anpassungen (SR-FINRA-2026-012
# plant höhere Frequenz, evtl. wöchentlich → möglicherweise kürzerer Delay)
# an EINEM Ort geschehen können.
#
# Konsument: ``scripts/business_days.finra_publication_date``. Nutzt
# ``US_MARKET_HOLIDAYS`` für die Handelstag-Vorwärts-Suche — seit PR #407
# ist Karfreitag darin algorithmisch enthalten (Meeus-Osterformel), sonst
# hätte ``settlement + 7 Business-Days`` an Karfreitags-Nähe 1 Business-Day
# zu früh berechnet → Look-Ahead in die falsche Richtung.
#
# LOOK-AHEAD-KONVENTION: pub_date = ab wann der SI-Wert öffentlich war.
# Ein SI-Report darf einem Backtest-Record mit ``entry_date`` nur zugeordnet
# werden, wenn ``pub_date <= entry_date``. Konservativ: lieber zu spät
# zuordnen als zu früh.
FINRA_PUB_OFFSET_BUSINESS_DAYS = 7

# ── si_velocity_pub — Fenstergröße (Anzahl publizierter SI-Reports) ─────────
# ``si_velocity_pub`` (backtest_history._compute_si_velocity_pub) misst die
# relative Änderung des Short Interest über die letzten N PUBLIZIERTEN Reports
# vor dem Entry-Datum. Der ``_pub``-Suffix grenzt bewusst gegen den bereits
# existierenden Display-Rohwert ``finra_data.si_shares_per_day`` in
# ``generate_report.py`` ab (dort: (newest_SI − oldest_SI) / len(history),
# absolute Shares/Tag über die ~90-Tage-FINRA-History, KEIN pub_date-Filter,
# rein Anzeige + dormanter V1-Rollback). Beide Größen koexistieren; verschiedene Zwecke,
# verschiedene Formel, verschiedene Look-Ahead-Eigenschaften.
#
# Fenster-Definition (``si_velocity_pub``):
#
#   N = 3 publizierte Reports (mit ``pub_date <= entry_date``), sortiert
#   neueste → älteste. Formel: ``(si[0] - si[N-1]) / si[N-1]`` (relativ,
#   dimensionslos). None bei < N eligible Reports oder ``si[N-1] <= 0``.
#
# Begründung N=3:
#   • FINRA-Bimonats-Frequenz (Rule 4560): ~2 Reports/Monat, ~15 Tage Abstand.
#     3 Reports ≈ ~30–45 Tage Fenster — ein Monat SI-Dynamik.
#   • Robuster als N=2 (Einzel-Report-Rauschen aus 5 %-CSV-Coverage abfedern).
#   • Distinkt zu ``si_trend_5d_slope`` (N=5, kein pub_date-Filter, Slope über
#     ~10 Wochen). si_velocity_pub: kürzeres Fenster + Look-Ahead-sauber.
#   • SR-FINRA-2026-012 (höhere Frequenz geplant) verkürzt automatisch das
#     Fenster proportional — N zentral anpassbar.
#
# Begründung Formel (relativ statt absolut):
#   • Absolute Deltas sind zwischen Tickern nicht vergleichbar (Small-Cap
#     500k Shares Short vs. Large-Cap 50M Shares Short).
#   • Relative Änderung ist direkt vergleichbar und mirrort das Muster von
#     ``si_trend_5d_slope`` (rundung 4 Stellen).
#   • Bewusster Kontrast zum älteren ``finra_data.si_shares_per_day``-Displayfeld:
#     dort absolute Shares/Tag über die volle ~90-Tage-History; hier
#     relativer Rate über 3 publizierte Reports — komplementär, nicht Ersatz.
#
# LOOK-AHEAD-KONVENTION: ``si_velocity_pub`` ist REINE Analyse-/Outcome-
# Persistenz. Darf NIEMALS als Score-Feature aus dem Backtest-Field gelesen
# werden (analog ``entry_past_return_5d`` #402, ``days_to_earnings`` #404).
# Bei je live-Scharfschaltung MUSS der Score-Input aus dem Live-Enrichment
# ``s["finra_data"]["history"]`` berechnet werden, NIE aus dem Backtest-Field
# — sonst Trainings-/Test-Overlap bei backgefüllten Alt-Records.
SI_VELOCITY_PUB_N_REPORTS = 3

# ── Float-Größen-Faktor ──────────────────────────────────────────────────────
FLOAT_WEIGHT          = 8           # max. Bonus bei kleinem Float
FLOAT_SATURATION_LOW  = 30_000_000  # ≤ 30 M Aktien → voll (8 Pkt)
FLOAT_SATURATION_HIGH = 50_000_000  # ≥ 50 M Aktien → 0 Pkt; linear dazwischen

# ── Score-Glättung + Trend ───────────────────────────────────────────────────
SCORE_TODAY_WEIGHT    = 0.70   # Gewicht für heutigen Rohscore
SCORE_HISTORY_WEIGHT  = 0.30   # Gewicht für Ø der letzten 3 Runs
SCORE_TREND_BONUS     = 3      # +Pkt bei SCORE_TREND_DAYS aufsteigenden Tagen
SCORE_TREND_MALUS     = 3      # -Pkt bei SCORE_TREND_DAYS fallenden Tagen
SCORE_TREND_DAYS      = 3      # Anzahl Tage für Trend-Erkennung
USE_RELATIVE_MOMENTUM = True   # Momentum vs. S&P 500 berechnen

# ── Score-History-Datei ──────────────────────────────────────────────────────
SCORE_HISTORY_FILE = "score_history.json"
SCORE_HISTORY_DAYS = 14    # ältere Einträge werden beim Laden verworfen

# ── SI-Positions-Zeitreihe (forward-only Sammlung, Paper-Schritt A+B) ─────────
# Persistiert die ausstehende Short-POSITION (nicht Volumen) settlement-datiert
# aus yfinance .info (sharesShort/shortPercentOfFloat + dateShortInterest).
# Retention BEWUSST viel länger als score_history (~2 Punkte/Monat/Ticker) —
# KEIN 14d-Prune (der würde die Serie sofort leeren). Defense-in-depth:
# Tages-Cutoff UND Punkt-Cap pro Ticker (analog score_history Load+Save-Prune).
# REINE Analyse-/Outcome-Persistenz — NIEMALS Score-/Filter-/Push-Feature.
SI_POSITION_HISTORY_FILE = "si_position_history.json"
SI_POSITION_HISTORY_DAYS = 400   # ~ ein Jahr; Prune auf settlement_date
SI_POSITION_HISTORY_MAX_POINTS = 24   # Punkt-Cap/Ticker (≈ 1 Jahr bei 2/Monat)

# ── inst_ownership_history (13F-Institutional + Insider, forward-only, 10.08.2026) ──
# Sammelt den AKTUELLEN 13F-Institutional-Ownership (yfinance
# heldPercentInstitutions) + Insider-Ownership (heldPercentInsiders) pro US-Ticker
# als forward-only Zeitreihe in einer SEPARATEN Datei — analog si_position_history.
# yfinance liefert NUR den Momentanstand; jeder Tag ohne Sammlung ist ein Datenpunkt,
# der nie wiederkommt (Easy-Entscheid 10.08.: JETZT sammeln, Auswertung wartet auf
# Paper C + Vorabregistrierung). REINE Sammlung — KEIN Score/Filter/Push/Anzeige/
# Auswertung, kein Konsument, löschbar ohne Nebenwirkung. Werte ROH (nicht deckeln/
# normalisieren/runden; >100 % real bei stark geshorteten Titeln). none = unbeobachtbar
# → JSON null, NIEMALS 0 (ein 0 hieße später fälschlich „keine Institutionen → hohes
# Squeeze-Potenzial" — das Gegenteil des Dämpfers). Forward-only: kein Backfill.
# Beide Achsen stammen aus DEMSELBEN .info-Dict wie inst_ownership → KEIN Extra-Fetch.
#
# KEIN PRUNE (Entscheid Easy 10.08.2026, Folge-PR zu #518): BEWUSST kein Alters-
# Cutoff und kein Punkt-Cap. Ein einmal verlorener 13F-Momentanstand kommt NIE
# zurück — deshalb bleibt jeder gesammelte Punkt dauerhaft. Die früheren
# _DAYS/_MAX_POINTS-Konstanten wurden ersatzlos entfernt (waren nie beauftragt).
INST_OWNERSHIP_HISTORY_ENABLED = True
INST_OWNERSHIP_HISTORY_FILE = "inst_ownership_history.json"

# ── options_oi_history (Options-Open-Interest-Momentanwert, forward-only, 11.08.2026) ──
# Sammelt pro POSTCLOSE je Top-10-Ticker den NÄCHSTEN Verfallstermin (Calls UND
# Puts) als forward-only Zeitreihe in einer SEPARATEN Datei — analog
# inst_ownership_history / si_position_history. yfinance liefert KEINE historischen
# Ketten; jeder Tag ohne Sammlung ist ein OI-Momentanwert, der nie wiederkommt
# (Easy-Entscheid 11.08.: JETZT sammeln, Auswertung/Netto-Delta wartet). REINE
# Sammlung — KEIN Score/Filter/Push/Anzeige/Auswertung, KEIN Delta/Gamma-Rechnen,
# kein Konsument, löschbar ohne Nebenwirkung.
#
# ROH PRO STRIKE (nicht summieren): die spätere Netto-Delta-Rechnung (Black-Scholes)
# braucht die Strike-Verteilung — eine reine OI-Summe wäre nicht nachholbar. Je
# Kontrakt nur strike/oi/iv; nur Zeilen mit oi > 0 (leere Strikes sind Ballast).
# Zusätzlich pro Ticker/Tag: Spot + shares_outstanding (Nenner für Netto-Delta
# relativ zu ausstehenden Aktien) — beide aus in-memory-Daten, KEIN Extra-Fetch.
#
# NONE-SEMANTIK: none = unbeobachtbar (JSON null), NIEMALS 0. Ein Ticker ohne
# Optionskette (expiry/calls/puts = null) ist NICHT dasselbe wie „Kette da, aber
# kein oi>0-Strike" (calls/puts = []). Diese Grenze ist test-verriegelt.
#
# KEIN PRUNE, KEIN CAP (Lehre #519, Easy-Entscheid 11.08.): BEWUSST keine
# Altersgrenze, kein Punkt-Cap, keine Rotation, keine Größenbegrenzung. Ein einmal
# verlorener OI-Momentanwert kommt NIE zurück. Wiedereinführung einer Begrenzung
# ist test-verriegelt (analog #519).
#
# ZEITBUDGET: harte Wall-Clock-Schranke — wird sie überschritten, bricht das
# Sammeln ab, loggt das und der Daily-Run läuft normal weiter. Der Report darf NIE
# wegen der Optionen scheitern oder sich spürbar verzögern (Probe #522: ~19 Abrufe
# in ~14 s für die Top-10 → 45 s = ~3× Puffer).
#
# ABRUFZEIT + OI-STAND (Schritt 4, 14.11.2026, forward-only): jeder neue Punkt
# trägt ``oi_abgerufen_utc`` / ``oi_abgerufen_et`` (Sekunden) und ``oi_stand``:
# ``vortag`` (Abruf am ET-Tag D 09:30–24:00 → Yahoo zeigt noch den Stand vor dem
# nächtlichen OI-Update), ``nacht_aktualisiert`` (ab 00:00 ET nach D bis vor
# 09:30 ET des nächsten Handelstags — Nachtlauf seit #698, OI kann schon den neuen
# Stand tragen), sonst ``unklar``. Bestand ohne Feld = unbekannt. Rein Kennzeichen,
# kein Wert wird geändert, kein Konsument (generate_report._oi_stand).
OPTIONS_OI_HISTORY_ENABLED = True
OPTIONS_OI_HISTORY_FILE = "options_oi_history.json"
OPTIONS_OI_TIME_BUDGET_S = 45.0

# ── options_chain_raw (Options-Rohketten-Sammelfeld, 17.10.2026) ──────────────
# Lit-Check 17.10.2026 (SESSION_HANDOVER.md): zwei Funde (Muravyev/Pearson/
# Pollet — Leihgebühr aus Optionspreisen; Baig/Strong/Zaynutdinova "Seeking
# Gamma" — Net-Delta-OI/-Volumen) brauchen Bid/Ask/LastPrice/Volumen/
# LastTradeDate je Strike, die ``_extract_oi_rows`` (options_oi_history.json)
# heute verwirft. Dieses Feld sammelt die ROHEN Spalten zusätzlich, OHNE einen
# weiteren Yahoo-Request: die Daten kommen aus DERSELBEN Kette, die
# ``_persist_options_oi_history`` ohnehin via ``_fetch_next_expiry_chain``
# holt (Capture über den optionalen ``raw_sink``-Parameter dort — additiv,
# Default ``None``, Null-Verhaltensänderung für alle anderen Aufrufer/Tests).
#
# SCOPE-ENTSCHEIDUNG (bewusst, siehe PR-Text/SESSION_HANDOVER): nur der
# "nächste" Verfall (identisch zu options_oi_history.json), NICHT der für
# atm_iv/pc_ratio gewählte Verfall oder die Gamma-kurzlaufenden Verfälle aus
# ``get_options_data()`` — jene Funktion deckt nur die ersten 5 US-Ticker ab
# (``_OPTS_TOP_N = 5``), nicht die volle Top-10; ein Hook dort hätte diesen
# PR auf eine riskantere, komplexere Funktion ausgeweitet für nur
# Teil-Abdeckung. Das JSON-Schema (Liste ``expiries``) ist bewusst
# erweiterbar für eine spätere, eigene Folge-PR.
#
# REINE SAMMLUNG — KEINE Berechnung (keine Leihgebühr, kein Delta), KEIN
# Score-/Filter-/Push-/Anzeige-Effekt. Append-only JSONL, KEIN Prune/Cap
# (analog options_oi_history.json — ein verlorener Snapshot kommt nie
# zurück). Moneyness-Filter ±30 % um den Spot (nicht ±10 % wie das grobe
# Gamma-ATM-Fenster — bewusst breiter, damit auch die späteren
# Leihgebühr-/Net-Delta-Rechnungen genug Strikes jenseits des unmittelbaren
# ATM-Bereichs sehen).
OPTIONS_CHAIN_RAW_ENABLED = True
OPTIONS_CHAIN_RAW_FILE = "options_chain_raw.jsonl"
OPTIONS_CHAIN_RAW_MONEYNESS_RANGE = 0.30
# Digest-Qualitätszähler (health_check.py): engeres ATM-Fenster als der
# Speicher-Filter oben — zeigt, ob Bid/Ask nach Börsenschluss (21:37 UTC)
# überhaupt brauchbar sind (Yahoo liefert dort oft 0/0). Rein anzeigend.
OPTIONS_CHAIN_RAW_DIGEST_ATM_RANGE = 0.10

# ── ftd_history (SEC-Fail-to-Deliver, forward-only, prune-immun, 11.08.2026) ──
# Sammelt pro postclose die Fail-to-Deliver-Zeilen der Universums-Ticker aus dem
# JEWEILS NEUESTEN SEC-Halbmonats-File — eigene Datei, analog options_oi/
# inst_ownership. REINE Sammlung: KEIN Score/Filter/Push/Anzeige/Auswertung.
#
# ⚠ LOOK-AHEAD-FALLE (Punkt A, Easy 11.08.): SEC-FTD ist ~1 Monat RÜCKDATIERT
# (aktuellstes File = erste Julihälfte). Ein Fails-Wert für Settlement-Tag T war
# an Tag T NICHT bekannt. Deshalb speichert JEDER Punkt ZWEI Daten:
#   settlement_date  — wann der Ausfall war (SEC-Datenstand, RÜCKDATIERT)
#   first_available  — wann der Wert für UNS erstmals abrufbar war (Run-Tag der
#                      Erst-Ingestion). OHNE dieses zweite Datum ist das Feld für
#                      eine Vorabregistrierung/Backtest UNBRAUCHBAR (Look-Ahead,
#                      Fehlerklasse die Reife-Gate #503 verhindert hat). Eine
#                      spätere Auswertung MUSS als „as-of"-Datum first_available
#                      nutzen, NIE settlement_date.
#
# KEIN PRUNE/CAP (Lehre #519): keine Alters-/Anzahl-/Größen-Begrenzung —
# test-verriegelt. KEIN Backfill in diesem PR (Archiv bis 2004 ist jederzeit
# nachholbar und gehört zur Auswertung). Idempotent pro (ticker, settlement_date).
# Fail-soft je Quelle; Fetch-Fail ≠ Leerbefund. Hartes Zeitbudget wie #524.
FTD_HISTORY_ENABLED = True
FTD_HISTORY_FILE = "ftd_history.json"
FTD_HISTORY_STATE_FILE = "ftd_history_state.json"   # Heartbeat (last_run/last_result)
FTD_HTTP_TIMEOUT = 20                                # Sek. je SEC-Request
FTD_TIME_BUDGET_S = 30.0                             # harte Wall-Clock-Schranke

# ── reg_sho_history (Reg-SHO-Threshold, TÄGLICH, forward-only, prune-immun, 11.08.2026) ──
# Sammelt pro postclose je Universums-Ticker, ob er auf der Reg-SHO-Threshold-Liste
# seiner BÖRSE steht — eigene Datei, analog ftd_history. REINE Sammlung: KEIN
# Score/Filter/Push/Anzeige/Auswertung.
#
# ⚠ BÖRSEN-LÜCKE (Kernpunkt, Easy 11.08.): Die Liste ist PRO BÖRSE (Nasdaq/NYSE/…).
# Ein NYSE-Ticker gegen die Nasdaq-Liste geprüft wäre ein stilles FALSCH-NEGATIV.
# Deshalb: je Ticker wird die BÖRSE (yfinance .info exchange, kein Extra-Fetch) auf
# die zuständige Quelle gemappt. NUR wenn die richtige Liste erfolgreich geladen
# wurde, gibt es true/false. Sonst restricted=null MIT Grund (exchange_not_covered
# / exchange_unknown / fetch_failed / source_empty) — NIEMALS false. false und
# „nicht geprüft" sehen im Datensatz NIE gleich aus (härtestes Abnahmekriterium,
# test-verriegelt).
#
# TÄGLICH (Momentanstand): Archiv-Verfügbarkeit NICHT bewiesen → jeder Tag zählt.
# Wie FTD zwei Daten: date (wann WIR lasen) + source_date (Datum in der Liste).
# KEIN Prune/Cap (Lehre #519, test-verriegelt). Idempotent (ticker, date). Fetch-
# Fail ≠ Leerbefund im State. Atomarer Write, Zeitbudget vor jedem Netz-Schritt.
REG_SHO_HISTORY_ENABLED = True
REG_SHO_HISTORY_FILE = "reg_sho_history.json"
REG_SHO_HISTORY_STATE_FILE = "reg_sho_history_state.json"   # Heartbeat + Quell-Health
REG_SHO_HTTP_TIMEOUT = 15                                    # Sek. je Nasdaq/NYSE-Request
REG_SHO_TIME_BUDGET_S = 25.0                                 # harte Wall-Clock-Schranke

# ── Dynamischer Enrichment-Pool ──────────────────────────────────────────────
POOL_MIN                   = 20    # min. Kandidaten in Anreicherung
POOL_MAX                   = 75    # max. Obergrenze (Laufzeit)
# Roh-Screener-Untergrenze (Monitoring, NICHT Pool-Aufbau): wenn der
# yahoo_screener-RAW-item_count < FLOOR fällt, meldet provider_health einen
# Tier-1-Inhalts-Fail (Digest). Schwelle empirisch geerdet (Diagnose
# 05.06.2026): 3-Wochen-Spanne der Roh-item_counts = 160–239 über 151 Läufe,
# All-Time-Min 160 (premarket), 0 Total-Ausfälle. 120 = ~25 % Marge unter dem
# Min → fängt eine Halbierung (≈200→100), feuert NIE bei normaler 160–239-
# Schwankung oder dem milden premarket-Effekt (min 160). Check MUSS auf den
# ROH-Count, NICHT pool_size (POOL_MIN-Backfill maskiert dort jede Schrumpfung).
SCREENER_POOL_MIN_FLOOR    = 120
POOL_SHORT_FLOAT_THRESHOLD = 10.0  # SF ≥ this % → immer im Pool
POOL_ENRICH_TIMEOUT        = 90    # s — Abbruch verbleibender Kandidaten

# ── Implizite Volatilität (Optionen) ─────────────────────────────────────────
IV_LOW                = 50    # < IV_LOW → rot
IV_HIGH               = 100   # > IV_HIGH → grün
IV_MIN_DAYS_TO_EXPIRY = 7     # Verfallstermin muss mind. N Tage entfernt sein

# ── Datenqualitäts-Features (Card-Anreicherung) ──────────────────────────────
# 1 — Daily Short Sale Ratio (aus FINRA CNMSshvol) als Tages-Proxy
SHOW_DAILY_SSR      = True
SSR_RED_THRESHOLD   = 0.40   # < 40 %  → rot
SSR_GREEN_THRESHOLD = 0.60   # > 60 %  → grün; 40–60 % orange

# 2 — Float-Plausibilität (Sanity-Check auf yfinance-Float-Werte)
FLOAT_MIN_VALID = 10_000           # < 10 000 Aktien → unplausibel
FLOAT_MAX_VALID = 50_000_000_000   # > 50 Mrd. Aktien → unplausibel

# 3 — Earnings Surprise (Beat/Miss der letzten Meldung)
SHOW_EARNINGS_SURPRISE = True

# 4 — Put/Call-Ratio Schwellen (neue Semantik: <0.5 bullisch, >1.5 bearisch)
SHOW_PUT_CALL_RATIO = True
PC_BULLISH  = 0.50
PC_BEARISH  = 1.50

# 6 — Historische Squeeze-Erkennung (90-Tage-Fenster)
SQUEEZE_DETECTION_DAYS = 90
SQUEEZE_MIN_GAIN       = 0.50   # ≥ +50 % in 5 Handelstagen
SQUEEZE_MIN_RVOL       = 3.0    # gleichzeitig Volumen ≥ 3× Ø


# ═══════════════════════════════════════════════════════════════════════════
#  ki_agent.py — Alert-Schwellen, Signal-Scores, Trigger
# ═══════════════════════════════════════════════════════════════════════════

# ── Alert-Basis-Schwellen ────────────────────────────────────────────────────
ALERT_THRESHOLD         = 25   # Fallback (wird durch Phasen-Schwellen ersetzt)
ALERT_THRESHOLD_STRONG  = 70   # Score ≥ → ⚡⚡ Starker Alert (deprecated als Push-Trigger; siehe ANOMALY_* unten)
ALERT_COOLDOWN_HOURS    = 2    # Mindeststunden zwischen Alerts je Ticker (Earnings-Sofort-Alert)

# ── Anomalie-Push-Trigger (ersetzt Monster≥70-Schwelle) ──────────────────────
# Push feuert nur bei „echten" Anomalien, nicht bei jedem Top-10-Monster-Score.
# Begründung: User checkt Top-10 selbst — Push ist für Ereignisse, die sonst
# übersehen würden. Jeder Trigger-Typ hat eigenen Cooldown via Key-Prefix
# „anomaly_<trigger>_<ticker>" in agent_state.json.
ANOMALY_TRIGGERS_ENABLED          = True
ANOMALY_COOLDOWN_HOURS            = 6   # pro (Ticker × Trigger-Typ)

# RVOL-Explosion: heutiger RVOL ≥ X UND ≥ Y× des Vortags
ANOMALY_RVOL_TODAY                = 5.0
ANOMALY_RVOL_VS_YESTERDAY         = 2.0

# UOA-Extreme: Call-Vol/OI im ATM-Bereich ≥ X
ANOMALY_UOA_VOL_OI                = 10.0

# Score-Sprung: Setup heute − gestern (raw aus score_history) ≥ X Pkt
ANOMALY_SCORE_JUMP                = 15

# Gap+Hold + RVOL Combo: gap_pct ≥ X UND state==strong_hold UND RVOL ≥ Y
ANOMALY_GAP_PCT                   = 5.0
ANOMALY_GAP_RVOL                  = 3.0

# Perfect Storm: gleichzeitig aktive Trigger im KI-Combo-Multiplikator
ANOMALY_PERFECT_STORM_TRIGGERS    = 4

# Monster-Backup: DEPRECATED seit 13.07.2026 — der monster_backup-Push-
# Trigger ist entfernt (monster_score unvalidiert, 30.06. AUC 0.76→0.51
# kollabiert). Konstante bleibt nur als Backward-Compat-Anker (analog
# ALERT_THRESHOLD_STRONG); kein Push-Konsument mehr.
ANOMALY_MONSTER_BACKUP            = 90

# Conviction-Hochstufung: Aktions-Signal wenn conviction_score (aus
# app_data.json["conviction_scores"]) ≥ Schwelle erreicht UND vorheriger
# Tick noch darunter lag (Threshold-Crossing — kein erneuter Push bei
# sustained high). prev_conviction_scores wird in agent_state.json
# persistiert (Key: "prev_conviction_scores").
ANOMALY_CONVICTION_HIGH_THRESHOLD = 75

# Conviction-Gating: Anomaly-Pushes (außer conviction_high selbst) werden
# nur an ntfy gesendet, wenn der Ticker mindestens diese Conviction
# erreicht. push_history wird in jedem Fall geschrieben — bei
# unterdrücktem Push mit suppressed=True + suppress_reason. Ticker
# ohne Conviction-Score (z.B. nicht in heutigen conviction_scores)
# pushen konservativ wie bisher (keine Filterung).
#
# Seit 12.05.2026 auf 75 angehoben (vorher 50). Diagnose ergab ~10
# Pushes/Tag, davon 51 % monster_backup mit dauerhaft hohen Setup-
# Scores aber moderater Conviction. Mit 75 fließen nur noch echte
# Aktions-Substrate durch — gleiche Schwelle wie conviction_high
# (= aktiver Aktions-Push). Beide Konstanten bleiben semantisch
# getrennt: HIGH triggert den eigenen conviction_high-Push beim
# Threshold-Crossing, MIN ist das Gating für ALLE anderen Anomaly-
# Trigger. Bei zukünftigen Re-Kalibrierungen sind beide unabhängig
# anpassbar.
ANOMALY_CONVICTION_MIN_THRESHOLD  = 75

# Earnings-Sofort-Alert (Per-Event-Dedup). Cooldown gilt pro
# (Ticker × Earnings-Date) — verhindert Mehrfach-Pushes für dasselbe
# Earnings-Event innerhalb des EARNINGS_IMMEDIATE_HOURS-Fensters.
# 24h ist großzügig: ein Earnings-Event dauert keine 24h, eine
# Wiederholung wäre also definitiv ein Bug.
EARNINGS_IMMEDIATE_COOLDOWN_HOURS = 24

# ── VIX-Gating für Anomalie-Pushes ──────────────────────────────────────────
# Bei hohem VIX (Krise/Panik) sind Squeeze-Setups oft Bull-Traps. Schwellen:
#   VIX > ANOMALY_VIX_PAUSE_THRESHOLD → alle Anomalie-Pushes pausiert
#   VIX > ANOMALY_VIX_WARN_THRESHOLD  → Push läuft, Message bekommt „⚠️ VIX X.X"-Präfix
#   sonst (oder None bei Fetch-Fehler) → unverändert
# Earnings-Sofort-Alerts werden NICHT gegated (Time-Critical).
ANOMALY_VIX_PAUSE_THRESHOLD       = 35.0
ANOMALY_VIX_WARN_THRESHOLD        = 25.0

# ── Push-Stille-Filter (Bewegung-gelaufen-Heuristik) ────────────────────────
# Ticker mit Anomalie + überhitztem Setup bekommen KEINEN Push, weil die
# Bewegung statistisch keine Einstiegs-Gelegenheit mehr ist. Anomalie bleibt
# in agent_signals.json (UI zeigt „📊 Bewegung gelaufen"-Label).
#   • RSI(14)        > PUSH_RSI_MAX    → silenced
#   • 2-Tages-Move   > PUSH_MOVE_2D_MAX → silenced
# Earnings-Sofort-Alerts und EDGAR 13D/13G-Filings sind explizit AUSGENOMMEN
# (Sofort-Charakter unabhängig vom Setup-Zustand).
PUSH_RSI_MAX                      = 75.0
PUSH_MOVE_2D_MAX                  = 0.20   # 20 %; Fraction (Close[-1]/Close[-3] − 1)

# ── Late-Runner-Penalty (Score-Multiplikator für überhitzte Setups) ─────────
# Setups mit RSI > LATE_RUNNER_RSI_THRESHOLD oder 2-Tages-Move >
# LATE_RUNNER_MOVE_2D_THRESHOLD haben statistisch ihren Move bereits
# gemacht — der hohe Score reflektiert vergangene Bewegung statt
# Frühindikation. Score wird mit LATE_RUNNER_PENALTY (< 1.0) multipliziert,
# damit „leise Akkumulation"-Kandidaten im Ranking nach oben rutschen.
# Wirkt nach apply_score_smoothing, vor apply_monster_score.
LATE_RUNNER_PENALTY               = 0.85
LATE_RUNNER_RSI_THRESHOLD         = 75
LATE_RUNNER_MOVE_2D_THRESHOLD     = 0.20   # Fraction (gleich PUSH_MOVE_2D_MAX, semantisch eigenständig)

# ── Earliness-Sub-Score — DTC-Niveau-Basis (Mittel-Refactor Stufe 2) ────────
# Datenbeleg: Diagnose 13.05.2026 — DTC (Spot) trennt Gewinner (return_10d
# ≥ +10 %) und Verlierer (return_10d ≤ −5 %) über 14d am stärksten
# (Mann-Whitney-U → AUC 0.77; Median Gewinner 10.05, Verlierer 5.40, n=78).
# Sub-Signale „SI-Trend 5d-Slope" / „RVOL-Build-up 5d" / „Coiled Spring"
# aus der ursprünglichen Mittel-Refactor-Stufe-1 sind aus dem heutigen
# backtest_history.json nicht rückwirkbar berechenbar — werden nicht
# weiter geführt.
#
# Operationalisierung: hoher DTC = Short-Stack bereits aufgebaut = mehr
# Squeeze-Brennstoff = „Setup ist reif für die Bewegung". RVOL > 5 als
# Negativ-Marker (Verlierer-Bucket-Mean RVOL = 2.56 vs Gewinner 1.46, mit
# Outliers bis 17.9× — Late-Runner-Pattern, kein Earliness-Substrat mehr).
#
# Version-Schalter: ``EARLINESS_FORMULA_VERSION = 2`` ist der scharfe
# Pfad. Version 1 (alte Stufe-1-Logik mit accel/velocity/pm_vol) bleibt
# im Code-Branch erhalten als Notfall-Rollback — bei strukturellen
# Problemen mit der DTC-Hypothese (nach 30 Tagen Live-Daten reevaluieren).
EARLINESS_FORMULA_VERSION         = 2

# Skala: V2 nutzt 0..100, V1 nutzt 0..7. Conviction-Normalisierung in
# compute_conviction_score ist relativ (earliness_pts / EARLINESS_PTS_MAX
# × 28), funktioniert für beide Skalen identisch.
EARLINESS_PTS_MAX                 = 100    # V2 (vorher 7 = V1)

# DTC-Bucket-Schwellen (Spot-Wert ``s["short_ratio"]``).
EARLINESS_DTC_BUCKET_1_MIN        = 3.0    # < 3   → Bucket 0 →   0 Pkt
EARLINESS_DTC_BUCKET_2_MIN        = 5.0    # < 5   → Bucket 1 →  25 Pkt
EARLINESS_DTC_BUCKET_3_MIN        = 8.0    # < 8   → Bucket 2 →  50 Pkt
EARLINESS_DTC_BUCKET_4_MIN        = 12.0   # < 12  → Bucket 3 →  75 Pkt
                                           # ≥ 12 → Bucket 4 → 100 Pkt
EARLINESS_DTC_BUCKET_PTS          = (0, 25, 50, 75, 100)

# Late-Runner-Penalty auf den Earliness-Wert. Semantisch eigenständig zu
# apply_late_runner_penalty, das auf s["score"] wirkt (×0.85 bei RSI > 75
# oder chg2d > 20 %). Beide Penalties wirken parallel — bewusste Doppel-
# Bestrafung von Late-Runnern, siehe CLAUDE.md.
EARLINESS_LATE_RUNNER_RVOL_MAX    = 5.0    # RVOL > 5× → halbieren
EARLINESS_LATE_RUNNER_FACTOR      = 0.5    # ×0.5

# ── DEPRECATED — Earliness V1 (Mittel-Refactor Stufe 1, accel/velocity/PM-Vol) ──
# Werden NICHT entfernt: bleiben für den Version-1-Branch in
# compute_earliness_pts (Notfall-Rollback via EARLINESS_FORMULA_VERSION=1).
# Neue Code-Pfade sollen NICHT auf diese Konstanten zugreifen — V2 ersetzt
# die Sub-Signale komplett.
EARLINESS_ACCEL_PTS               = 3      # V1-only: si_accel + niedriger 5T-Move
EARLINESS_VELOCITY_PTS            = 2      # V1-only: si_shares_per_day + niedriger RSI
EARLINESS_VELOCITY_THRESHOLD      = 100    # V1-only: tägliche FINRA-Velocity-Schwelle
EARLINESS_MAX_CHANGE_5D_PCT       = 5.0    # V1-only: Move noch nicht groß
EARLINESS_MAX_RSI                 = 60     # V1-only: RSI noch im normalen Bereich
EARLINESS_PM_VOL_LOW_PCT          = 3.0    # V1-only: ≥3 % PM-vs-Avg → +1
EARLINESS_PM_VOL_HIGH_PCT         = 8.0    # V1-only: ≥8 % PM-vs-Avg → +2
EARLINESS_PM_VOL_PTS_LOW          = 1      # V1-only
EARLINESS_PM_VOL_PTS_HIGH         = 2      # V1-only
EARLINESS_PTS_MAX_V1              = 7      # V1-only-Cap (für Rollback-Pfad)

# ── Earliness-Trend-Logging (prospektiv, KEIN Conviction-/Score-Effekt) ─────
# Felder werden ab dieser PR pro neuem Backtest-Eintrag persistiert, damit
# nach 14–30 Tagen Live-Daten ein AUC-Vergleich gegen return_10d möglich ist
# (analog zur DTC-Validierung 13.05.2026, die V2 belegt hat). Drei
# Sub-Signale aus der ursprünglichen Diagnose, die aus dem heutigen
# backtest_history.json NICHT rückwirkbar berechenbar waren: SI-Trend
# 5d-Slope, RVOL-Build-up 5d, Vol-Stability 5d (ATR-Proxy). Plus
# abgeleiteter Coiled-Spring-Composite.
EARLINESS_TREND_LOG_WINDOW_DAYS    = 5     # 5-Trading-Tage-Fenster
EARLINESS_TREND_MIN_FINRA_POINTS   = 5     # Slope braucht ≥ 5 SI-Werte
EARLINESS_TREND_SI_SLOPE_CAP       = 0.20  # 20 % cap für coiled_spring-Norm
EARLINESS_TREND_VOL_STAB_CAP       = 0.10  # 10 % ATR/Close cap für coiled_spring-Norm

# ── Score-Konfidenz-Stufen (rein anzeigend, KEIN Score-/Conviction-Effekt) ──
# Vier qualitative Stufen (statt prozentual, um „85 %-Garantie"-Trap zu
# vermeiden). Werden im Methodik-Panel angezeigt. Trennung von Score-
# Berechnungs-Pfaden wird vom Linter `scripts/lint_score_confidence_isolation.py`
# erzwungen.
#
# Schwellen für `compute_score_confidence`:
#   ≥ N_ROBUST + AUC-Test belegt        → "robust"      (🟢)
#   ≥ N_MITTEL UND AUC-Test belegt       → "mittel"      (🟡)
#   ≥ N_MITTEL ohne AUC-Test ODER
#   ≥ N_PROVISORISCH mit AUC-Test        → "provisorisch" (🟠)
#   < N_PROVISORISCH ODER keine Validierung → "heuristisch" (🔴)
SCORE_CONFIDENCE_N_ROBUST         = 500    # Datenpunkte mit Returns für robust
SCORE_CONFIDENCE_N_MITTEL         = 50     # Datenpunkte für mittel
SCORE_CONFIDENCE_N_PROVISORISCH   = 1      # mind. 1 Datenpunkt für provisorisch
SCORE_CONFIDENCE_MAX_AGE_DAYS     = 14     # Snapshot älter → 🔴-Hinweis im Panel

# ── SEC EDGAR 13D/13G Filings (Anomalie-Trigger) ────────────────────────────
# Hybrid-Filter:
#   • 13D / 13D/A: jeder Filing-Eintrag löst einen Push aus (aktive Stake-
#     Erklärung — squeeze-relevant unabhängig vom Filer).
#   • 13G / 13G/A: nur wenn Filer-Name eines der EDGAR_ACTIVIST_FILERS-
#     Substrings enthält (passive Stake — uninteressant außer von „Smart-
#     Money"-Firmen).
# SEC verlangt einen User-Agent mit Kontakt-E-Mail (Default funktioniert
# für Tests; User soll später eigene Adresse eintragen).
# Cooldown 24h pro (Ticker × Filing-Typ) — Filings sind selten genug,
# Amendment-Folgen werden so unterdrückt.
EDGAR_FILINGS_ENABLED  = True
EDGAR_RSS_URL          = (
    "https://www.sec.gov/cgi-bin/browse-edgar"
    "?action=getcurrent&type=SC+13&owner=include&count=40&output=atom"
)
# User-Agent kommt aus GitHub-Secret EDGAR_USER_AGENT (analog zu
# POSITIONS_JSON, NTFY_TOPIC). Public Repo: keine Kontakt-E-Mail im Code.
# Default-Fallback ist generisch und funktioniert für Tests/Forks; SEC
# blockt aber bei produktiven Aufrufen ohne korrekten Kontakt-Header.
EDGAR_USER_AGENT       = os.environ.get(
    "EDGAR_USER_AGENT",
    "Squeeze Report contact@example.com",
)
EDGAR_LOOKBACK_HOURS   = 6
EDGAR_COOLDOWN_HOURS   = 24
EDGAR_HTTP_TIMEOUT     = 10

# Aktivist-/Smart-Money-Liste — nur für 13G-Filter relevant. Match
# case-insensitive, Substring (z. B. "Pershing" matched „Pershing Square
# Capital Management LP"). User darf erweitern.
EDGAR_ACTIVIST_FILERS  = [
    "Icahn",
    "Ackman", "Pershing Square",
    "Cohen", "Point72",
    "Burry", "Scion",
    "Loeb", "Third Point",
    "Singer", "Elliott",
    "Peltz", "Trian",
    "Einhorn", "Greenlight",
    "Hohn", "Children's Investment",
    "Kovacs", "Engaged Capital",
    "Smith", "Starboard",
    "Marcato",
    "ValueAct",
    "Carlson", "Carlson Capital",
    "Jana Partners",
    "Land and Buildings",
    "Sachem Head",
    "Glenview",
    "Corvex",
    "Sarissa",
    "RBC Capital",
    "BlackRock",   # bei 13G ebenfalls relevant
    "Vanguard",    # ebenfalls
]

# ── Materielle-8-K-Sammelfeld (§6c, S10_OBSERVED, forward-only) ───────────────
# Point-in-time-sauberes, look-ahead-freies Backtest-Feld: sammelt pro
# postclose-Top-10-Record die materiellen 8-K aus SEC-EDGAR (keyless) über
# CIK — REINE Outcome-/Analyse-Persistenz, KEIN Score-/Filter-/Push-/Anzeige-
# Effekt. FDA-Teilmenge wird via ``matched_terms`` (CORE-Terme unten)
# annotiert, ist aber KEIN Sammel-Filter — die Rohdaten (accession,
# item_codes, acceptance_datetime) erlauben spätere Re-Ableitung. Belegt via
# EDGAR-Machbarkeitsprobe (§6c A1/A2a) + A2b-Re-Probe (CORE-Liste trennt
# sauber) + B0-3-Probe (TNXP-Fenster-Dichte max 4/2-KalTage, 5/4-Tage → Cap
# mit Puffer). Look-Ahead-Konvention EINGEFROREN (analog entry_past_return_5d
# #402): dieses Feld darf NIEMALS als Score-Feature gelesen werden.
MATERIAL_8K_ENABLED          = True
# Qualifizierende (sammel-filternde) item_codes — belegt durch B0-3-Probe:
# 7.01/8.01 = substanzielle FDA-Items; 1.01/2.02/5.02 = weitere materielle
# Katalysatoren. 9.01 (Exhibit-Träger, near-ubiquitär) bewusst KEIN Standalone-
# Qualifier, wird aber im per-Event item_codes[] mitgespeichert wenn co-präsent.
MATERIAL_8K_QUALIFYING_ITEMS = ("1.01", "2.02", "5.02", "7.01", "8.01")
# CORE-Terme für matched_terms-Annotation (Variante (a), A2b-belegt: trennt
# ANAB≈1 bei erhaltener Sensitivität REPL/TNXP/LENZ). NICHT als Sammel-Filter.
MATERIAL_8K_CORE_TERMS       = (
    "Complete Response Letter",
    "PDUFA",
    "received FDA approval",
)
# Sammel-Fenster in Kalendertagen VOR dem Report-Zeitpunkt (deckt ~1–2
# Handelstage inkl. Wochenende). Fenster ist bewusst großzügig — die exakte
# 1-/2-Handelstage-Slice ist AUSWERTUNGS-Sache (acceptance_datetime roh
# gespeichert), nicht Sammel-Sache.
MATERIAL_8K_LOOKBACK_DAYS    = 5
# Harte Obergrenze pro Ticker/Lauf (B0-3-belegt: realer Worst-Case TNXP = 5
# in 4 Tagen über ALLE 8-K; qualifizierende Teilmenge ≤ das). Überschreitung
# → erste N nach acceptance_datetime + truncated=True + Log. Kein unbegrenztes
# Speichern; feuert real praktisch nie (reines Bloat-Schutz-Ventil).
MATERIAL_8K_CAP_N            = 8
# Zeitbudget/Timeouts (hart, nicht „grob"). Bei Budget-Überschreitung
# zweistufig Skip-mit-Log: (1) am Ticker-Loop-Kopf → restliche Ticker gar
# nicht erst gestartet (budget_skip, leer) → Gesamt-Wall-Clock ~run_budget_s
# + EIN in-flight Ticker; (2) im matched_terms-Doc-Scan → Scan übersprungen,
# Rohdaten (accession/item_codes/acceptance) bleiben erhalten.
MATERIAL_8K_RUN_BUDGET_S     = 45.0
MATERIAL_8K_HTTP_TIMEOUT     = 10
MATERIAL_8K_MAX_DOCS_PER_FILING = 3   # primaryDocument + bis zu 2 EX-99*-Exhibits
MATERIAL_8K_SLEEP_S          = 0.3    # höfliches Pacing zwischen EDGAR-Calls
# Zweites, ADDITIVES Feld ``material_8k_events_14d`` (Easy-Entscheid 14.11.2026,
# open_item material-8k-rueckblick-zu-kurz): gleiche item_codes, gleiche Point-
# in-time-Regel (acceptance <= Report-Zeitpunkt), aber 14 Kalendertage Rückblick
# und OHNE matched_terms-Doc-Scan (aus demselben submissions-JSON, KEIN weiterer
# EDGAR-Abruf). ``material_8k_events`` (5 Tage) bleibt UNVERÄNDERT — die
# eingefrorenen Blöcke nennen dessen Sammeldefinition. Forward-only, S10_OBSERVED,
# kein Score-/Filter-/Push-/Anzeige-Effekt.
MATERIAL_8K_14D_LOOKBACK_DAYS = 14
MATERIAL_8K_14D_CAP_N         = 16    # Bloat-Schutz (doppeltes 5-Tage-Cap)
# Feldnamen der Gewinn-Felder für die Digest-Abdeckungszeile (health_check
# zählt nur; kein Feldname-Literal in health_check.py — Isolations-Wächter H1).
EARNINGS_FIELDS_DIGEST_KEYS = ("earnings_surprise_pit", "material_8k_events_14d")

# ── Datenprüfung Aktienbasis / Short Float (Easy-Entscheid 17.11.2026, PR C) ─
# Modul ``aktienbasis_check.py``. NUR Kennzeichen + Rohwerte: kein Effekt auf
# score(), Conviction, Filter, Auswahl oder Reihenfolge. Anlass FGL 16.11.2026
# (Yahoo-Marktkap auf veralteter Aktienbasis, Short Float 38,9 % gegen FINRA-
# Bestand/Float 4,7 %). Backtest-Feld ``aktienbasis_pruefung`` (forward-only).
AKTIENBASIS_MCAP_FLOAT_FACTOR       = 0.9    # (a) Marktkap < 0,9 × Float × Kurs
SHORT_FLOAT_FINRA_ABWEICHUNG_FAKTOR = 2.0    # (b) Abweichung > Faktor 2
SHORT_FLOAT_FINRA_MIN_PCT           = 1.0    # beide Werte < 1 % → kein Kennzeichen
FINRA_CSI_ENABLED      = True
FINRA_CSI_URL          = "https://api.finra.org/data/group/otcMarket/name/consolidatedShortInterest"
FINRA_CSI_TIMEOUT_S    = 10      # je Abruf
FINRA_CSI_BUDGET_S     = 60.0    # gesamter Abruf je Lauf, danach „nicht prüfbar“
FINRA_CSI_CACHE_FILE   = "finra_si_cache.json"
FINRA_CSI_CACHE_TTL_H  = 20      # Premarket-Abruf deckt den Postclose desselben Tages
FINRA_CSI_CACHE_PRUNE_DAYS = 30

# ── SSR-Sammelfeld (Rule-201 Short-Sale-Restriction, 28.07.2026) ─────────────
# Erhebt pro postclose-Top-10-Record den SSR-Status am Entry-Tag T aus dem
# Cboe-Jahres-Kumulativ (BatsCircuitBreakers<year>.csv). Anker Cboe (nicht der
# Nasdaq-per-Tag-File): explizite End/Rescinded-Spalten + alle Börsen, EINE
# stabile Jahres-URL, in der Timing-Probe (#481) ebenso postclose-final. Reine
# Analyse-/Outcome-Persistenz (``ssr_restriction`` in ``backtest_history.py``). KEIN Score-/
# Filter-/Push-/Anzeige-Effekt → nur S10_OBSERVED, KEIN MUSS/LAG. Look-Ahead-
# Konvention EINGEFROREN (analog entry_past_return_5d #402, material_8k §6c):
# NIEMALS als Score-Feature lesen. Einmal zum Entry-Tag eingefroren, kein
# Rolling-Update (rescinded_date nur wenn im T-Stand vermerkt). Schema v4.
SSR_RESTRICTION_ENABLED                  = True
SSR_RESTRICTION_HTTP_TIMEOUT             = 15     # Sekunden für den Cboe-CSV-Fetch

# ── KI-Score-Dot-Schwellen (Frontend-Pulsieren neben Ticker) ─────────────────
# Steuert die Farbe des pulsierenden .agent-dot auf der Top-10- und Watchlist-
# Kachel. Schwellen sind an die apply_monster_score-Semantik gekoppelt:
#   ≥ KI_DOT_STRONG (60)   → grün  — Monster wird mit ×1.20 geboostet
#   ≥ KI_DOT_MODERATE (30) → orange — sichtbares Signal, aber nicht boost-würdig
#   ≥ KI_DOT_WEAK (15)     → rot   — Rauschen-Untergrund
#   sonst                   → grau  — kein/kaum Signal, statisch (kein Pulsieren)
KI_DOT_STRONG    = 60
KI_DOT_MODERATE  = 30
KI_DOT_WEAK      = 15

# ── Exit-Signale für offene Positionen ───────────────────────────────────────
# positions.json wird zur Laufzeit aus dem GitHub Secret POSITIONS_JSON
# erzeugt (siehe daily-squeeze-report.yml + ki_agent.yml). Schema:
#   { "TICKER": { "entry_date": "YYYY-MM-DD", "entry_price": 12.34 } }
# Der Daily-Run berechnet pro offener Position einen Exit-Score 0–100 aus
# vier Komponenten (Trailing-Stop 40 %, Setup-Verfall 25 %, Distribution
# 20 %, Time-Decay 15 %). Bei Exit-Score ≥ EXIT_ALERT_THRESHOLD oder
# pnl_pct ≥ EXIT_PROFIT_TAKE_PCT geht ein ntfy-Push raus, mit eigenem
# Cooldown (separater Key-Prefix "exit_"/"profit_" in agent_state.json).
EXIT_ENABLED              = True
EXIT_ALERT_THRESHOLD      = 60     # Exit-Score ≥ → ntfy
EXIT_PROFIT_TAKE_PCT      = 50.0   # PnL ≥ % seit Entry → Profit-Take-Push
EXIT_TRAILING_STOP_PCT    = 12.0   # Drawdown vom Hoch → Trailing-Komponente max
EXIT_SETUP_DROP_THRESHOLD = 20     # Setup-Score-Fall vs. Entry-Tag → max
EXIT_DISTRIBUTION_RVOL    = 3.0    # heute RVOL ≥ + Tagesperformance < 0
EXIT_TIME_DECAY_DAYS      = 10     # Stagnation ab Tag X
EXIT_TIME_DECAY_MOVE_PCT  = 8.0    # ohne Tagesbewegung ≥ % zählt als Stagnation
EXIT_WEIGHT_TRAILING      = 0.40
EXIT_WEIGHT_SETUP         = 0.25
EXIT_WEIGHT_DISTRIBUTION  = 0.20
EXIT_WEIGHT_TIMEDECAY     = 0.15
EXIT_COOLDOWN_HOURS       = 4      # Exit-/Profit-Cooldown je (Ticker, Typ)

# ── Phase 2 Exit-Signal-Daten-Pipeline (Stufe 1/3 — kein UI/Push) ────────────
# Pro offener Position berechnet der Daily-Run sechs Trigger-Sub-Scores
# (jeweils 0–100) und einen gewichteten Composite ("exit_pressure").
# Persistiert unter app_data.json["positions"][ticker]["exit_state"]; ki_agent
# bewahrt die Sektion via **existing-Spread zwischen Ticks. Mapping: Werte
# unter WARN-Schwelle werden linear auf 0–50 skaliert, WARN..CRIT linear auf
# 50..100, ≥ CRIT auf 100. Trigger ohne Datenbasis (Setup-Erosion ohne
# Entry-Snapshot, Trend-Bruch ohne EMA21, Catalyst ohne Earnings-Vergangenheits-
# Lookup) werden als ``available: false`` ausgewiesen und vom Composite
# ausgeschlossen — der Composite normiert über die Summe der verfügbaren
# Gewichte, damit ein einziger aktiver Trigger nicht durch "available: false"-
# Trigger künstlich verwässert wird.
EXIT_PHASE2_ENABLED          = True

# 1) Score-Verfall (Composite-Gewicht 30 %) — Drop in raw score_history
EXIT_SCORE_DROP_3D_WARN      = 8
EXIT_SCORE_DROP_3D_CRIT      = 15
EXIT_SCORE_DROP_5D_WARN      = 12
EXIT_SCORE_DROP_5D_CRIT      = 20
EXIT_SCORE_DROP_7D_WARN      = 15
EXIT_SCORE_DROP_7D_CRIT      = 25

# 2) Profit-Lock (25 %) — Drawdown vom Peak-PnL und Peak-Score
EXIT_PROFIT_LOCK_WARN_PCT    = 0.15   # Drawdown ≥ 15 Prozentpunkte vom Peak-PnL
EXIT_PROFIT_LOCK_CRIT_PCT    = 0.25
EXIT_PEAK_SCORE_DROP_WARN    = 10     # Score ≥ 10 Pkt unter peak_score_since_entry
EXIT_PEAK_SCORE_DROP_CRIT    = 20

# 3) Überhitzung (20 %) — RSI + Kurzzeit-Move
EXIT_RSI_WARN                = 75
EXIT_RSI_CRIT                = 82
EXIT_MOVE_2D_WARN            = 0.20
EXIT_MOVE_2D_CRIT            = 0.25
EXIT_MOVE_3D_WARN            = 0.28
EXIT_MOVE_3D_CRIT            = 0.35

# 4) Setup-Erosion (15 %) — Entry-Snapshot vs. heute. Misst, wie stark sich
#    die Short-Squeeze-Mechanik seit Entry abgeschwächt hat. Drei Drivers
#    (relative Drops): dtc_drop, sf_drop, ctb_drop. Trigger ist „live" seit
#    der Schema-Erweiterung im Position-Open (entry_dtc / entry_short_float
#    / entry_cost_to_borrow / entry_snapshot_ts im Gist).
#    Schwellen einheitlich pro Driver (nicht per-Driver wie früher geplant),
#    siehe CLAUDE.md Phase-2-Sektion.
SETUP_EROSION_WARN_THRESHOLD = 0.30   # 30 % relative Abnahme → warn (50)
SETUP_EROSION_CRIT_THRESHOLD = 0.50   # 50 % relative Abnahme → crit (100)
SETUP_EROSION_COMBO_DRIVERS_MIN = 2   # ≥ 2 Drivers in warn → combo-crit
# Deprecated: alte per-Driver-Konstanten — Trigger nutzt jetzt einheitlich
# SETUP_EROSION_WARN/CRIT_THRESHOLD. Werden vom Code nicht mehr gelesen,
# bleiben aber als Hinweis auf die alte Spec stehen.
EXIT_DTC_DROP_WARN_PCT       = 0.25   # DEPRECATED → SETUP_EROSION_WARN_THRESHOLD
EXIT_DTC_DROP_CRIT_PCT       = 0.40   # DEPRECATED → SETUP_EROSION_CRIT_THRESHOLD
EXIT_SHORT_FLOAT_DROP_WARN_PP = 4     # DEPRECATED — alte PP-Variante, nicht in Verwendung
EXIT_SHORT_FLOAT_DROP_CRIT_PP = 8     # DEPRECATED
EXIT_CTB_DROP_WARN_PCT       = 0.30   # DEPRECATED → SETUP_EROSION_WARN_THRESHOLD
EXIT_CTB_DROP_CRIT_PCT       = 0.50   # DEPRECATED → SETUP_EROSION_CRIT_THRESHOLD

# 5) Catalyst (5 %) — Earnings-Fenster: feuert, wenn die nächste
#    Earnings-Veröffentlichung innerhalb CATALYST_DAYS_WINDOW Handels-
#    tage liegt (Earnings-Datum heute → crit, 1..N Tage entfernt → warn).
#    Forward-looking: hohes binäres Risiko, Position vor Earnings
#    schließen oder bewusst halten. Datenquelle: yfinance
#    `Ticker.calendar` (`_fetch_next_earnings_date` → `_fetch_yfinance_
#    next_earnings`). Der frühere optionale Finnhub-Earnings-Fallback
#    wurde entfernt (Aufräum-Welle) — der `FINNHUB_API_KEY` war in keinem
#    Prod-Workflow gemappt, faktisch dormant; yfinance trug den Trigger
#    durchgehend.
CATALYST_DAYS_WINDOW         = 2
# 6) Trend-Bruch (5 %) — Kurs vs. EMA21. Sub-Score-Stufung:
#    drop_pct = (ma21 − price) / ma21 × 100
#      drop ≤ 0 (Kurs ≥ EMA21)               → 0   (kein Trigger)
#      0 < drop ≤ EXIT_TREND_BREAK_CRIT_PCT   → 50  (warn)
#      drop > EXIT_TREND_BREAK_CRIT_PCT       → 100 (crit)
EXIT_TREND_BREAK_CRIT_PCT    = 3.0

# Composite-Gewichte (Summe = 1.0)
EXIT_PHASE2_W_SCORE_DECAY    = 0.30
EXIT_PHASE2_W_PROFIT_LOCK    = 0.25
EXIT_PHASE2_W_OVERHEATED     = 0.20
EXIT_PHASE2_W_SETUP_EROSION  = 0.15
EXIT_PHASE2_W_CATALYST       = 0.05
EXIT_PHASE2_W_TREND_BREAK    = 0.05

# ── Phase 2 Stufe 3 Push-Schwellen + Cooldowns (3b-1: nur Log, kein Push) ────
# Drei Push-Klassen, ihre Schwellenwerte und Cooldown-Dauern. In Stufe 3b-1
# nur als Log-Output ausgewertet (process_exit_signals in ki_agent.py),
# echter Push-Versand folgt in Stufe 3b-2/3c.
EXIT_PUSH_ESCALATION_THRESHOLD     = 75   # exit_pressure > 75 → Eskalation
EXIT_PUSH_WARNING_THRESHOLD_LOW    = 55   # 55 ≤ exit_pressure ≤ 75 → Warnung
EXIT_PUSH_WARNING_THRESHOLD_HIGH   = 75
# DEPRECATED (23.07.2026, Exit-Push-Dedupe): die zeitbasierten Cooldowns unten
# wurden durch die Flanken-/Tages-Cap-Dedupe (state["exit_push_dedupe"],
# process_exit_signals) ERSETZT. Warnung/Trigger feuern nicht mehr alle 12h/24h,
# sondern max. 1× gebündelt pro Ticker pro US-Handelstag beim Flanken-Übergang
# inaktiv→aktiv. Konstanten bleiben als Rollback-Anker + für die alten
# _exit_cooldown_*-Helper stehen; die neue Logik liest sie NICHT mehr.
EXIT_PUSH_WARNING_COOLDOWN_HOURS   = 12   # DEPRECATED (siehe oben)
EXIT_PUSH_TRIGGER_COOLDOWN_HOURS   = 24   # DEPRECATED (siehe oben)
# Exit-Push-Dedupe-State (state["exit_push_dedupe"][ticker]) wird nach so vielen
# Tagen ohne Update gepruned — deckt geschlossene Positionen ab (deren Ticker
# nicht mehr in app_data["positions"] auftaucht und daher nicht mehr aktualisiert
# wird). ~30 Tage = großzügiger Puffer gegen kurzfristige Positions-Pausen.
EXIT_PUSH_DEDUPE_PRUNE_DAYS        = 30

# ── Phase 2 Stufe 3c-1 Push-History-Persistenz ───────────────────────────────
# Ringpuffer in agent_state.json["push_history"]. FIFO-Cap entkoppelt
# Wachstum vom Tick-Volumen — bei stündlichem ki_agent + Daily-Run reichen
# 100 Einträge für ca. 4 Tage Historie, danach rollen ältere raus.
PUSH_HISTORY_MAX = 100

# ── Phasenabhängige Alert-Schwellen ──────────────────────────────────────────
# Zurückgesetzt — Bootstrap-Backtesting nicht mit Live-Scores vergleichbar.
# Kalibrierung nach 60+ Tagen Live-Daten.
ALERT_THRESHOLD_REGULAR    = 25   # 09:30–16:00 ET Regulärer Handel
ALERT_THRESHOLD_PREMARKET  = 20   # 04:00–09:30 ET
ALERT_THRESHOLD_AFTERHOURS = 20   # 16:00–20:00 ET
ALERT_THRESHOLD_CLOSED     = 35   # Wochenende / außerhalb der Handelszeit

# ── Pre/Post-Market + Earnings-Sofort-Alert ──────────────────────────────────
USE_PREPOST_DATA         = True   # prepost=True im 1m-Intraday-Download
EARNINGS_IMMEDIATE_ALERT = True   # Sofort-Alert bei frischer Earnings-Meldung
EARNINGS_IMMEDIATE_HOURS = 2      # 8-K/News muss innerhalb N Stunden liegen

# ── Score-Punkte je Einzelsignal ─────────────────────────────────────────────
SCORE_PRICE_UP_3       = 15   # Kurs +3 % intraday
SCORE_PRICE_UP_7       = 25   # Kurs +7 % intraday
SCORE_RVOL_2X          = 15   # Rel. Volumen ≥ 2×
SCORE_RVOL_4X          = 25   # Rel. Volumen ≥ 4×
SCORE_INTRADAY_RANGE   = 10   # (Hoch-Tief)/Open ≥ 5 %
SCORE_REDDIT_5         = 10   # Reddit-Erwähnungen ≥ 5 in 4h
SCORE_REDDIT_15        = 20   # Reddit-Erwähnungen ≥ 15 in 4h
SCORE_REDDIT_SENTIMENT = 10   # Positiver Sentiment ≥ 0.3
SCORE_SEC_8K           = 15   # Neue 8-K in letzten 24h
SCORE_SEC_8K_RELEVANT  = 25   # 8-K mit Earnings/FDA-Keywords
SCORE_NEWS_KEYWORD     = 15   # News-Keyword-Treffer (je Treffer, Cap 30)

# ── KI-Sentiment (Claude Haiku für News-Headlines statt Keyword-Zählung) ──
# Falls ANTHROPIC_API_KEY in der Umgebung vorhanden ist und KI_SENTIMENT_ENABLED
# gesetzt ist, werden die letzten 3 Schlagzeilen per Claude Haiku ausgewertet.
# Fällt bei API-Fehlern/fehlendem Key automatisch auf Keyword-Zählung zurück.
KI_SENTIMENT_ENABLED = True
KI_SENTIMENT_MODEL   = "claude-haiku-4-5-20251001"
KI_SENTIMENT_MAX_TOKENS = 50
KI_SENTIMENT_MAX_SCORE  = 30   # Cap (gleich wie Keyword-Zählung)
KI_SENTIMENT_HEADLINES  = 3    # letzte N Schlagzeilen senden

# ── Auslöse-Schwellen (Trigger) ──────────────────────────────────────────────
TRIGGER_PRICE_UP_3 = 2.0   # ab +2 % → SCORE_PRICE_UP_3
TRIGGER_PRICE_UP_7 = 5.0   # ab +5 % → SCORE_PRICE_UP_7
TRIGGER_RVOL_2X    = 1.5   # ab 1.5× → SCORE_RVOL_2X
TRIGGER_RVOL_4X    = 3.0   # ab 3× → SCORE_RVOL_4X

# ── Earnings-Nähe (Tage bis Termin) ──────────────────────────────────────────
SCORE_EARNINGS_NEAR = 25   # ≤ EARNINGS_NEAR_DAYS
SCORE_EARNINGS_MID  = 15   # ≤ EARNINGS_MID_DAYS
SCORE_EARNINGS_FAR  = 8    # ≤ EARNINGS_FAR_DAYS
EARNINGS_NEAR_DAYS  = 3
EARNINGS_MID_DAYS   = 7
EARNINGS_FAR_DAYS   = 45

# ── FDA PDUFA-Nähe ───────────────────────────────────────────────────────────
SCORE_PDUFA_NEAR = 25   # PDUFA in 1–7 Tagen
SCORE_PDUFA_MID  = 15   # PDUFA in 8–30 Tagen

# ── Konfidenz-Berechnung ─────────────────────────────────────────────────────
MAX_SIGNAL_TYPES      = 6    # Anzahl betrachteter Signalkategorien
CONFIDENCE_CAP_SINGLE = 40   # max. Konfidenz bei nur 1 Signaltyp aktiv
CONFIDENCE_MIN_MULTI  = 70   # min. Konfidenz bei ≥ 3 Signaltypen aktiv

# ── Tägliche Zusammenfassung ─────────────────────────────────────────────────
SEND_DAILY_SUMMARY       = True
DAILY_SUMMARY_HOUR_ET    = 16
DAILY_SUMMARY_MINUTE_ET  = 30
DAILY_SUMMARY_WINDOW_MIN = 5    # ±Minuten Toleranzfenster

# ── News-/SEC-Keywords + Reddit-Konfiguration ────────────────────────────────
NEWS_KEYWORDS = {
    "squeeze", "short squeeze", "short interest",
    "analyst upgrade", "earnings beat",
    "short seller", "covering", "gamma squeeze", "options activity",
    "unusual volume", "breakout", "catalyst", "fda approval",
    "merger", "acquisition", "buyout", "takeover", "partnership",
    "contract", "revenue beat", "guidance raised", "insider buying",
    "institutional buying", "short covering", "forced liquidation",
    "margin call", "halt", "circuit breaker", "activist investor",
}
SEC_RELEVANT_KEYWORDS = {
    "earnings", "revenue", "results", "approval", "fda",
    "pdufa", "nda", "bla", "guidance", "outlook",
}
REDDIT_POSITIVE   = {"squeeze", "moon", "calls", "breakout", "short"}
REDDIT_NEGATIVE   = {"puts", "short", "crash", "dump"}
REDDIT_SUBS       = ["wallstreetbets", "stocks", "shortsqueeze"]
REDDIT_LOOKBACK_H = 4

# ── OpenInsider — Insider-Käufe ──────────────────────────────────────────────
INSIDER_LOOKBACK_DAYS = 30
SCORE_INSIDER_BUY     = 20   # beliebiger Insider
SCORE_INSIDER_CSUITE  = 30   # C-Suite (CEO/CFO/President/…)

# ── FINRA Daily Short Sale Volume (ki_agent) ─────────────────────────────────
FINRA_DAILY_SSR_MID  = 0.50   # Short-Vol-Anteil ≥ 50 %
FINRA_DAILY_SSR_HIGH = 0.70   # Short-Vol-Anteil ≥ 70 %
SCORE_FINRA_SSR_MID  = 15
SCORE_FINRA_SSR_HIGH = 25

# ── SEC Form 4 — Insider-Transaktionen ───────────────────────────────────────
FORM4_LOOKBACK_DAYS  = 7
SCORE_FORM4_ANY      = 10   # beliebige Form-4-Einreichung
SCORE_FORM4_PURCHASE = 20   # Form-4 mit Kauf ("Purchase"/"Acquisition")

# ── Dateipfade + URL ─────────────────────────────────────────────────────────
STATE_FILE   = Path("agent_state.json")
SIGNALS_FILE = Path("agent_signals.json")
INDEX_HTML   = Path("index.html")   # die AUSGELIEFERTE Seite (wird in Phase 1 zur Bootstrap-Shell)
# Bootstrap-Shell-Vorbau (Phase 0): app.html ist der KANONISCHE Content-/
# Parse-Pfad. Der Daily-Run schreibt die volle Seite nach BEIDE (index.html +
# app.html, byte-identisch); ki_agent/alert/S9 lesen app.html (mit Fallback auf
# index.html für die erste Zyklus-Runde). Phase 1 ersetzt index.html durch die
# Weiche auf app.html?v=. NICHT INDEX_HTML umgewidmet — die Trennung „Seite vs.
# Content-Parse-Pfad" ist forward-kompatibel zum Shell-Flip.
APP_HTML     = Path("app.html")
PWA_URL      = "https://easywebb911.github.io/Aktien-Update/"

# ── Zeitzonen ────────────────────────────────────────────────────────────────
BERLIN  = ZoneInfo("Europe/Berlin")
EASTERN = ZoneInfo("America/New_York")

# ── US-Börsenfeiertage (Single-Source, Python-Spiegel der JS-Liste) ───────────
# Gespiegelt aus ``US_HOLIDAYS`` im Frontend-Template (generate_report.py
# generate_html_v1, ~Z. 10908). Observed-Daten (Mo wenn So, Fr wenn Sa).
# Konsumenten: (1) health_check S4 (kein backtest-Append an Feiertagen →
# kein Fehlalarm), (2) ki_agent.process_exit_signals (kein Exit-Push an
# Nicht-Handelstagen), (3) cluster_purge.previous_trading_day (Handelstag-
# Rückwärts-Arithmetik).
#
# VOLLSTÄNDIG ALGORITHMISCH seit PR (s6b, 07.10.2026) — alle 10 NYSE-
# Feiertage/Jahr werden über Nth-Weekday-of-Month- bzw. Last-Weekday-of-
# Month-Formeln berechnet (analog zum Good-Friday-Fix aus PR #407, der
# denselben "algorithmisch statt hartcodiert"-Ansatz für EINEN beweglichen
# Feiertag etabliert hat). Die vorherige Wartungs-Bombe (MLK/Presidents/
# Memorial/Labor/Thanksgiving hartcodiert bis 2027, Auslaufen 2028) ist
# damit beseitigt — KEIN manueller Pflege-Bedarf mehr für 2028+. Range
# 2020–2050 (wie zuvor bei Good Friday). Exakt gegen die bisherige
# hartcodierte 2025–2027-Liste verifiziert (Mengen-Diff leer, Test A in
# ``scripts/mock_test_us_holidays_algorithmic.py``).
from datetime import date as _date, timedelta as _timedelta


def _nth_weekday_of_month(year: int, month: int, weekday: int, n: int) -> _date:
    """N-ter <weekday> im Monat (1-indexiert: n=1 erster, n=3 dritter, …).

    ``weekday``-Konvention identisch zu ``datetime.date.weekday()``:
    0=Montag … 6=Sonntag. Pure Datums-Arithmetik, kein I/O, deterministisch.
    """
    first = _date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + _timedelta(days=offset + 7 * (n - 1))


def _last_weekday_of_month(year: int, month: int, weekday: int) -> _date:
    """Letzter <weekday> im Monat (z. B. Memorial Day = letzter Montag Mai).

    ``weekday``-Konvention wie ``_nth_weekday_of_month``. Pure, kein I/O.
    """
    if month == 12:
        next_month_first = _date(year + 1, 1, 1)
    else:
        next_month_first = _date(year, month + 1, 1)
    last_day = next_month_first - _timedelta(days=1)
    offset = (last_day.weekday() - weekday) % 7
    return last_day - _timedelta(days=offset)


def _observed_weekend(d: _date, *, new_years_exception: bool = False) -> _date:
    """NYSE-Wochenend-Beobachtungsregel: Samstag → Freitag davor, Sonntag →
    Montag danach.

    AUSNAHME ``new_years_exception=True`` (nur Neujahr, 01.01.): fällt der
    Tag auf einen Samstag, gibt es KEINEN Ersatztag am 31.12. des Vorjahres
    — NYSE verlegt den Feiertag nicht ins Vorjahr (belegt am realen
    Beispiel: Neujahr 2022 fiel auf Samstag, 31.12.2021 war reguläter
    Handelstag — kein Ersatz). Der Sonntags-Fall (→ folgender Montag) ist
    von der Ausnahme nicht betroffen, kommt aber für Neujahr mangels
    Sonntags-Vorkommen in der Praxis nie vor diese Regel.
    """
    if d.weekday() == 5:  # Samstag
        if new_years_exception:
            return d
        return d - _timedelta(days=1)
    if d.weekday() == 6:  # Sonntag
        return d + _timedelta(days=1)
    return d


def _easter_sunday(year: int) -> _date:
    """Ostersonntag im Gregorianischen Kalender (Meeus/Jones/Butcher).

    Etablierte Standardformel für den Gregorianischen Osterkalender,
    bit-exakt ab 1583. Deterministisch, pure stdlib. Reine Datums-Arithmetik,
    kein I/O.

    Gute Nachweise (öffentlich einsehbar auf NYSE-Feiertagsseiten für den
    Freitag davor = Good Friday): 2020 → 12.04.; 2025 → 20.04.; 2026 →
    05.04.; 2027 → 28.03.; 2030 → 21.04.

    Args:
        year: 4-stelliges Kalenderjahr im Gregorianischen Kalender (≥ 1583).

    Returns:
        ``datetime.date`` des Ostersonntags dieses Jahres.
    """
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return _date(year, month, day)


def _us_market_holidays_for_year(year: int) -> frozenset[str]:
    """Alle 10 NYSE-Feiertage eines Kalenderjahres, ISO-Strings.

    Reihenfolge der Berechnung (jede Zeile ist eine eigenständige Regel):
    Neujahr (Fixdatum + Wochenend-Beobachtung MIT Neujahrs-Ausnahme),
    MLK Day (3. Montag Januar), Presidents Day (3. Montag Februar),
    Karfreitag (Ostersonntag − 2, Meeus/Jones/Butcher via `_easter_sunday`),
    Memorial Day (letzter Montag Mai), Juneteenth (Fixdatum + Wochenend-
    Beobachtung), Independence Day (Fixdatum + Wochenend-Beobachtung),
    Labor Day (1. Montag September), Thanksgiving (4. Donnerstag November),
    Christmas (Fixdatum + Wochenend-Beobachtung). MLK/Presidents/Memorial/
    Labor fallen per Konstruktion immer auf einen Montag, Thanksgiving immer
    auf einen Donnerstag, Karfreitag immer auf einen Freitag — keiner dieser
    fünf kann je auf ein Wochenende fallen, daher keine Beobachtungsregel
    nötig. Pure, kein I/O, deterministisch.
    """
    return frozenset({
        _observed_weekend(_date(year, 1, 1), new_years_exception=True).isoformat(),
        _nth_weekday_of_month(year, 1, 0, 3).isoformat(),   # MLK Day
        _nth_weekday_of_month(year, 2, 0, 3).isoformat(),   # Presidents Day
        (_easter_sunday(year) - _timedelta(days=2)).isoformat(),  # Good Friday
        _last_weekday_of_month(year, 5, 0).isoformat(),     # Memorial Day
        _observed_weekend(_date(year, 6, 19)).isoformat(),  # Juneteenth
        _observed_weekend(_date(year, 7, 4)).isoformat(),   # Independence Day
        _nth_weekday_of_month(year, 9, 0, 1).isoformat(),   # Labor Day
        _nth_weekday_of_month(year, 11, 3, 4).isoformat(),  # Thanksgiving
        _observed_weekend(_date(year, 12, 25)).isoformat(), # Christmas
    })


# ── Vollständig algorithmisch, Range 2020–2050 ───────────────────────────────
# Deckt vergangene 5 Jahre + zukünftige 25 Jahre ab — für die Set-Membership-
# Checks der Konsumenten (previous_trading_day, S4, Exit-Push-Pipeline,
# FINRA-pub_date) reichlich. Exakt gegen die vormals hartcodierte 2025–2027-
# Liste verifiziert (Mengen-Diff leer — siehe
# ``scripts/mock_test_us_holidays_algorithmic.py`` Test A). KEIN manueller
# Pflege-Bedarf mehr für 2028+ (löst die vormalige Wartungs-Bombe der
# bewegliche-Feiertage-Hartcodierung, analog zum Good-Friday-Präzedenzfall
# aus PR #407). Range-Obergrenze 2050 bewusst identisch zur vorherigen
# Good-Friday-Range — bei Bedarf (nach 2050) `range(...)` hier UND im
# JS-Spiegel (`generate_html_v1`) synchron erweitern.
US_MARKET_HOLIDAYS = frozenset(
    iso
    for _y in range(2020, 2051)
    for iso in _us_market_holidays_for_year(_y)
)

# Verkürzte US-Handelstage (Easy-Entscheid 23.11.2026): {ISO-Datum: Schluss ET
# "HH:MM"}. Wirkt AUSSCHLIESSLICH im Fenster-Gate von options_intraday
# (Fensterende = Schluss − 30 min). Quelle: offizieller NYSE-Kalender
# https://www.nyse.com/trade/hours-calendars („Early Closings“, 1:00 p.m. ET),
# nachgeschlagen von Claude (claude.ai) am 23.11.2026, übergeben durch Easy.
# EINSCHRÄNKUNG: gelesen wurden die Fußnoten, nicht die ganze Tabelle; für
# 2027 nennt keine Fußnote einen weiteren verkürzten Tag (kein 24.12.2027 —
# der ist voller Feiertag, Christmas observed, siehe US_MARKET_HOLIDAYS).
# Aus der Code-Sitzung selbst war die Seite nicht erreichbar; nichts aus dem
# Gedächtnis ergänzt. Fehlt für das laufende Kalenderjahr ein Eintrag, meldet
# der Digest „Liste verkürzter Handelstage veraltet“.
US_EARLY_CLOSE_DAYS: dict[str, str] = {
    "2026-11-27": "13:00",   # Tag nach Thanksgiving
    "2026-12-24": "13:00",   # Heiligabend
    "2027-11-26": "13:00",   # Tag nach Thanksgiving
    "2028-07-03": "13:00",   # Tag vor Independence Day
    "2028-11-24": "13:00",   # Tag nach Thanksgiving
}

# ── Staleness-Banner (Frontend-Anzeige, Daily-Run-Frische) ───────────────────
# Dezenter Header-Hinweis, WIE ALT die angezeigten Daily-Run-Daten (Top-10)
# sind. Anker ist ein server-eingebrannter Render-Timestamp (_DAILY_RUN_TS),
# NICHT app_data.generated_at (das ki_agent stündlich überschreibt → würde
# Frische vortäuschen). Kalibriert gegen die belegte Scheduled-Run-Verspätung
# (Diagnose 22.06.2026): Postclose landet ~22:14–23:11 UTC, nächster Premarket
# ~10:40–12:43 UTC → normaler Werktags-Deploy-Abstand bis ~13,5 h. Die
# FRISCH-Schwelle MUSS darüber liegen, sonst Dauer-Alarm jeden Morgen
# (Alarm-Müdigkeit). 24 h = ein voller Handelstag-Zyklus → Wochenende bzw.
# übersprungener Run fällt sauber in STALE. REIN ANZEIGE — kein Score-/
# Conviction-/Backtest-Effekt.
STALENESS_FRESH_MAX_HOURS = 15   # < 15 h → frisch (kein Hinweis, dezent versteckt)
STALENESS_STALE_MIN_HOURS = 24   # 15–24 h → verspätet (gelb) · > 24 h → stale (rot)

# ── KI-Agent-Stand-Alter (Frontend-Kopf „· KI HH:MM", Easy-Entscheid 02.11.2026) ─
# Alter des KI-Agent-Stands (agent_signals.updated, im Browser berechnet →
# wirkt auch bei GitHub-Zeitplan-Stillstand). Kalibriert gegen die Actions-
# Messung 16.09.–02.11.2026: der stündliche Cron startet faktisch nur 3–7×/Tag,
# normale Lücken zwischen KI-Läufen 3–10,6 h (Maximum 10,6 h am 12.10.). Gelb
# MUSS darüber liegen, sonst Dauer-Gelb. 24 h = ein voller Tag ohne KI-Lauf.
# REIN ANZEIGE — kein Score-/Push-/Exit-/Freeze-Effekt.
KI_AGENT_AGE_WARN_HOURS  = 12   # < 12 h → normal · 12–24 h → gelb „(N h alt)"
KI_AGENT_AGE_STALE_HOURS = 24   # ≥ 24 h → rot „(N Tag(e) alt)"

# ── Watchlist-Karten: Earnings-Termin für Ticker außerhalb der Top-10 ────────
# (02.11.2026, Easy-Entscheid). Der Daily-Run holt Earnings-Termine nur für
# die US-Top-10; Watchlist-Ticker außerhalb tragen deshalb keinen Termin auf
# der Karte. Quelle für die Lücke ist das BEREITS vorhandene
# agent_signals.json (Feld ``earnings`` = "in N Tagen (TT.MM.JJJJ)" aus dem
# letzten ki_agent-Tick) — KEIN neuer Abruf. Nur das DATUM wird übernommen,
# die Tage werden beim Rendern neu berechnet. Ist die Datei älter als diese
# Schwelle (Feld ``updated``), wird nichts angezeigt (Frische-Gate; ki_agent
# tickt stündlich, 36 h decken einen ausgefallenen Tag ab). REIN ANZEIGE —
# kein Score-/Filter-/Push-/Exit-Effekt.
WL_EARNINGS_FALLBACK_MAX_AGE_HOURS = 36

# ── Markt-Stress-Banner (§6h, Anzeige-only, 08.08.2026) ──────────────────────
# Dezenter Header-Hinweis, wenn der heutige S&P-500-Tagesmove schwach/panisch
# ist. Quelle ist der BEREITS gefetchte ^GSPC-Tagesmove (spx_daily_perf, aus
# der 20T-Relativstärke-Historie abgeleitet — KEINE neue Datenquelle, kein
# neuer Fetch). REIN ANZEIGE: KEIN Filter, KEIN Push-Gate, KEINE Score-/
# Conviction-/Backtest-Berührung. Begründung (Diagnose §6h 08.08.2026): ein
# Panik-Tag ist der Moment zum Hinsehen, NICHT zum Auto-Unterdrücken — ein
# harter Filter würde echte, gerade in Panik zündende Squeezes töten. Zwei
# Stufen analog Staleness/Run-Phase-Pill (mild=gelb, stark=rot).
MARKET_STRESS_STRONG_PCT = -3.0  # SPY-Tagesmove ≤ −3 % → starke Warnung (rot)
MARKET_STRESS_MILD_PCT   = -2.0  # −3 % < move ≤ −2 % → milde Warnung (gelb)

# ── Service-spezifische HTTP-Header ──────────────────────────────────────────
REDDIT_HEADERS = {"User-Agent": "SqueezeAgent/1.0"}
# EDGAR Fix (a), Easy-Entscheid 17./18.11.2026: User-Agent aus dem Secret
# EDGAR_USER_AGENT (wie 13D/G, material_8k, erkundungsfeld) statt einer festen
# Kontaktadresse im öffentlichen Repo. Gesetzt in ki_agent.yml (Run KI-Agent) und
# daily-squeeze-report.yml (Generate squeeze report). Rückfall nur für Tests/Forks.
SEC_HEADERS    = {"User-Agent": os.environ.get("EDGAR_USER_AGENT")
                  or "Squeeze Report contact@example.com"}

# ── ntfy.sh Push-Notifications ───────────────────────────────────────────────
# Leer = deaktiviert. Topic frei wählbar (z.B. "squeeze-xk7q2m9p"); auf
# https://ntfy.sh/<topic> oder per ntfy-App abonnieren.
NTFY_TOPIC   = os.environ.get("NTFY_TOPIC", "")
NTFY_ENABLED = True

# ── Push-Gating: unvalidierte Trading-Signal-Pushes (Easy-Entscheid 06.09.2026) ──
# Solange keine der zugrundeliegenden Scores/Trigger eine bewiesene Edge hat
# (siehe SCORE_STATUS_LABELS — "OoS-kollabiert" / "OoS falsifiziert" / seit
# 08.12.2026 Setup/KI nur „Teilbeleg: 5-Tage-Treffer“, 1 Fenster, kein
# Kaufsignal), soll nichts davon als Handlungs-
# aufforderung aufs Handy kommen. Reine SENDE-Gates — jeder Sender prüft sein
# Flag als ALLERERSTES und returnt dann ohne HTTP-Call. Die zugrundeliegende
# Berechnung/Persistierung (push_history, agent_signals, exit_state,
# score_inflation_log, backtest_history etc.) läuft UNVERÄNDERT weiter, für
# eine spätere Edge-Validierung. Rückweg: einzelnes Flag (oder alle) auf
# True zurücksetzen — keine Logik-Änderung nötig, reiner Flag-Flip.
#
# NICHT betroffen (Infrastruktur-/Housekeeping-Pushes, keine Trading-
# Handlungsaufforderung — eigene, unveränderte ENABLED-Flags weiter unten):
# Health-Check-Digest, HTML-Sanity-CRIT-Notfallnetz, Status-Review-Wecker,
# Lit-Check-Reminder.
PUSH_EARNINGS_IMMEDIATE_NTFY_ENABLED = False  # 1) Earnings-Sofort-Alert (ki_agent.send_ntfy_alert)
PUSH_EXIT_P2_NTFY_ENABLED            = False  # 2) Exit Phase 2, beide Kanäle (ki_agent._send_exit_p2_push)
PUSH_ANOMALY_NTFY_ENABLED            = False  # 3) alle 7 Anomalie-Trigger inkl. conviction_high (ki_agent._send_anomaly_ntfy)
PUSH_EXIT_P1_NTFY_ENABLED            = False  # 4) Exit Phase 1, exit_alert + profit_take (generate_report._send_exit_ntfy)
PUSH_ALERT_LEGACY_NTFY_ENABLED       = False  # 5) Legacy Alert-Monitor (alert.send_ntfy_alert) — bereits faktisch tot, formal mit

# ── Lit-Check-Reminder (wöchentlicher Freitags-Ping, KEIN Trade-Bezug) ────────
# Eigenständiger standalone-Push (scripts/lit_reminder.py + lit_reminder.yml),
# der komplett AUSSERHALB der Trade-Push-Pipeline läuft: kein Cooldown, kein
# Silence-Filter, keine push_history, kein agent_state — reiner zeitgesteuerter
# Fixtext-Reminder. Eigene Kategorie/Severity, klar als Reminder markiert, damit
# er NICHT wie ein Trade-Alert aussieht. Priority bewusst niedrig (default), Tag
# `books` (📚) als visuelle Abgrenzung zu Trade-Tags (rotating_light/warning).
LIT_REMINDER_ENABLED  = True
LIT_REMINDER_KIND     = "lit_reminder"   # eigene Kategorie, disjunkt zu Trade-kinds
LIT_REMINDER_TITLE    = "📚 Lit-Check-Reminder"
LIT_REMINDER_BODY     = "📚 Wöchentlicher Reminder: Squeeze-Forschung Web-Check fällig."
LIT_REMINDER_PRIORITY = "default"        # NICHT high/urgent — kein Aktions-Signal
LIT_REMINDER_TAGS     = "books"

# ── Health-Check (Phase 1 — State-Invariants) ────────────────────────────────
# Frühwarnsystem für stille Datenausfälle (Pipeline grün, Artefakt kaputt).
# Spec: docs/health_check_spec.md. Persistenz: health_check_log.jsonl im
# Repo-Root, 30-Tage-Cutoff (analog score_inflation_log.jsonl).
HEALTH_CHECK_S2_MIN_TICKERS         = 8    # setup_scores ≥ 8 Tickers
HEALTH_CHECK_S5_MIN_INFLATION_LINES = 10   # neue Zeilen in score_inflation_log
HEALTH_CHECK_S6_MIN_MONSTER_NONZERO = 3    # monster_scores > 0
HEALTH_CHECK_S7_MIN_AGENT_OVERLAP   = 5    # |agent_signals ∩ top10|
HEALTH_CHECK_S8_MAX_AGE_HOURS       = 26   # max Alter last_digest_sent
                                            # (>26 h = mindestens ein
                                            #  Daily-Digest-Slot verpasst)
HEALTH_CHECK_S14_MAX_AGE_HOURS      = 26   # max Alter last_successful_gist_pull
                                            # (>26 h = Gist-Pull seit über
                                            #  einem Tag nicht erfolgreich —
                                            #  Token-Tod ODER mehrtägiger
                                            #  Workflow-Ausfall, Composite-
                                            #  Liveness. Eigene Konstante,
                                            #  nicht S8 teilen — getrennt
                                            #  justierbar. ki_agent schreibt
                                            #  den Marker stündlich 7×/Woche,
                                            #  daher kein Wochenend-Bias.)
# S11/S12 — Phasen-Sammel-Frequenz-Wächter (additiv zu S1–S10/S8).
# Erkennen stillen Tod der Sammel-Mechanik: mehrere Werktage ohne
# echten premarket-/postclose-Run (run_phase == tsp == 'premarket'
# bzw. 'postclose' im score_inflation_log). Holiday-/WE-robust durch
# „absence of state-write"-Pattern — an Feiertagen/Wochenenden feuert
# der Cron strukturell nicht, daher keine Erwartung → keine false-positives.
HEALTH_CHECK_S11_MAX_WORKDAYS_NO_PREMARKET = 5   # warn ab Werktagen ohne echten premarket-Run
HEALTH_CHECK_S12_MAX_WORKDAYS_NO_POSTCLOSE = 2   # crit (NUR-REPORTING) ab Werktagen ohne echten postclose-Run
# S16 Wahrheits-Abgleich (08.11.2026, liest nur truth_check_log.jsonl):
HEALTH_CHECK_S16_CRIT_ROWS          = 3    # crit ab so vielen Abweichungs-Zeilen in EINEM Lauf
HEALTH_CHECK_S16_UNKNOWN_PCT        = 30.0 # warn, wenn > so viel % der Zeilen unbekannt
HEALTH_CHECK_S16_UNKNOWN_STREAK     = 5    # warn, wenn derselbe Ticker so oft in Folge unbekannt
HEALTH_CHECK_S16_MAX_TRADING_DAYS   = 2    # warn „läuft nicht", wenn letzter Lauf älter
HEALTH_CHECK_CUTOFF_DAYS            = 30   # JSONL-Prune-Cutoff

# Quote-Proxy-Probe (Tier-2-Provider, 1× pro Daily-Run):
QUOTE_PROXY_PROBE_TICKER            = "NVDA"   # Bench-Ticker für Worker-Ping
QUOTE_PROXY_PROBE_TIMEOUT_S         = 5.0      # Sekunden HTTP-Timeout
# Origin-Header: identisch zum echten Client-Browser. Drift zwischen
# diesem Wert und der Worker-ALLOWED_ORIGINS-Liste würde die Probe
# weiterhin durchlaufen lassen (Worker fällt auf Allowlist[0] zurück
# statt 403), aber so simuliert die Probe den Client möglichst genau.
QUOTE_PROXY_PROBE_ORIGIN            = "https://easywebb911.github.io"

# Phase 2 — Provider-Health-Instrumentierung. Tier-Zuordnung (1=crit,
# 2=warn-3-in-Folge, 3=warn-3-in-Folge) gemäß
# docs/health_check_spec.md. Phase 2 PR 1 instrumentiert nur Tier-1;
# Tier-2/3 werden in Folge-PRs ergänzt.
HEALTH_CHECK_PROVIDER_TIER = {
    # Tier 1 (crit, sofortiger Alarm bei Fail)
    "yahoo_screener":      1,
    "yfinance_batch":      1,   # Pool-Batch (OHLCV/RSI/EMA21/change_2d_3d)
    "yfinance_singletons": 1,   # ^VIX + ^GSPC (SPY) + EURUSD=X
    # Tier 2 (warn, 3-in-Folge-Trigger — Konsekutiv-Persistenz in Phase 3)
    "finviz":              2,   # Stufe-3-Fallback (v161+v111+Quote-Page), nicht primär — herabgestuft 19.05.2026
    "finra":               2,   # FINRA Short-Volume Sums (3 File-Downloads)
    "stockanalysis":       2,   # NUR SI-Pfad (Borrow seit 01.06.2026 separat, s.u.)
    "borrow":              2,   # Borrow-Orchestrator (iBorrowDesk-JSON +
                                # Stockanalysis-tot-primary). Eigener Akku/
                                # Provider-Key seit Quellenwechsel 01.06.2026
                                # — sonst würde Borrow-Tod nur 50 % coverage
                                # drücken, knapp unter Tier-2-Schwelle.
    "earningswhispers":    2,   # RSS Calendar (1× pro Daily-Run)
    "quote_proxy":         2,   # Cloudflare-Worker → Yahoo v8 chart-Probe
                                # (Frontend-Live-Quote-Pipeline-Health; 1×
                                # pro Daily-Run; CORS bewusst ungeprüft —
                                # Browser-only; nur Worker-tot + Yahoo-Bruch)
    # Tier 3 (warn, 3-in-Folge-Trigger — Konsekutiv-Persistenz in Phase 3).
    # Klärung 15.05.2026: getrennte Provider-Keys statt Spec-Wortlaut-
    # Aggregate, für saubere Coverage-Granularität.
    "stocktwits":          3,   # Social-Sentiment (per-Top-10, KI-Agent)
    "uoa":                 3,   # Unusual Options Activity (per-Top-10)
    "news_rss":            3,   # 5+ RSS-Quellen (Finviz/Google/Yahoo/UW/MB/SA)
    "edgar_13f":           3,   # SEC 13F-Filings (per-Top-10)
    "edgar_8k":            3,   # SEC 8-K-Filings (per-Top-10, KI-Agent)
    "edgar_form4":         3,   # SEC Form 4 Insider (per-Top-10, KI-Agent)
    "edgar_13d_g":         3,   # SEC 13D/G-Filings (1× pro KI-Agent-Tick)
}

# Erwartete Item-Counts pro Provider — Basis für Coverage-Berechnung.
# ``None`` = variabel (Coverage-Berechnung übersprungen, coverage_pct
# bleibt null in der JSONL-Zeile).
HEALTH_CHECK_PROVIDER_EXPECTED = {
    "yahoo_screener":      None,   # Pool-Größe schwankt natürlich
    "finviz":              None,   # v161 + v111-Pool variabel
    "yfinance_batch":      None,   # ticker-abhängig (Pool-Größe)
    "yfinance_singletons": 3,      # ^VIX + ^GSPC + EURUSD=X
    # Tier 2
    "finra":               None,   # Universum aller US-Tickers, Subset variabel
    "stockanalysis":       None,   # N pro Top-10 (ENABLED-gated, NUR SI)
    "borrow":              None,   # N pro Top-10 (Borrow-Orchestrator)
    "earningswhispers":    None,   # RSS-Feed-Größe schwankt (~30–80)
    "quote_proxy":         1,      # genau 1 Probe-Quote (Bench-Ticker NVDA)
    # Tier 3 — alle Coverage-variabel (per-Top-10-Aufrufe schwanken)
    "stocktwits":          None,
    "uoa":                 None,
    "news_rss":            None,   # 5+ RSS-Quellen × N Top-10
    "edgar_13f":           None,
    "edgar_8k":            None,
    "edgar_form4":         None,
    "edgar_13d_g":         None,
}


# ── Datenquellen-Anzeige: Label-Map (Methodik-Panel, REIN ANZEIGE) ────────────
#
# Mappt Provider-Registry-Keys → menschenlesbare Anzeige-Texte für das
# „Datenquellen"-Methodik-Panel. Status (live/stale/disabled) kommt dynamisch
# aus provider_health.jsonl + den ENABLED-Flags (health_check.provider_liveness);
# die kuratierten Detail-Strings (Screener-Anzahl, Handelstage, „Cost-to-Borrow")
# bleiben hier handgepflegt. KEIN Score-/Filter-Effekt.
#
# DREI Quellen-Klassen:
#  (a) telemetrie-geprüft: hat einen Provider-Key in HEALTH_CHECK_PROVIDER_TIER
#      → Status dynamisch (live wenn frische Erfolge, stale bei N-in-Folge-Fail,
#      disabled wenn config-Flag aus). Mehrere Keys ↔ EINE Zeile möglich
#      (z.B. yfinance = batch + singletons).
#  (b) static: aktive Quelle OHNE eigenen Provider-Key (nicht via
#      record_provider_call instrumentiert) → immer „live" angezeigt, da kein
#      Tot-Signal verfügbar (Claude Haiku, FDA RSS, ntfy, FINRA Daily SSR,
#      Insider/Form4-Anzeige). Ehrlich: „nicht überwacht", nicht „garantiert ok".
#  (c) ENTFERNT: Sektor-ETFs (16.05.2026 komplett raus, RS-vs-SPY ersetzt) —
#      tauchen GAR NICHT in dieser Map auf (kein Provider, kein Code).
#
# Jeder Eintrag: (anzeige_text, provider_keys-Tuple, config_flag-Name|None).
#  - provider_keys leer () → static (Klasse b).
#  - config_flag None → kein ENABLED-Gate (Quelle nicht abschaltbar).
# Reihenfolge = Anzeige-Reihenfolge.
DATASOURCE_LABELS = [
    # Pool/Screener + strukturelle Daten
    ("Yahoo Finance (5 US-Screener)",                ("yahoo_screener",),       None),
    ("Finviz Screener (Fallback)",                   ("finviz",),               "FINVIZ_SCREENER_ENABLED"),
    (f"FINRA Short Interest ({SI_TREND_PERIODS} Handelstage, 3 CDN-Feeds)",
                                                     ("finra",),                None),
    ("yfinance (Kurse/Indikatoren)",                 ("yfinance_batch",
                                                      "yfinance_singletons"),   None),
    ("Stockanalysis.com (wöchentl. SI)",             ("stockanalysis",),        "STOCKANALYSIS_SI_ENABLED"),
    ("iBorrowDesk (Cost-to-Borrow)",                 ("borrow",),               "IBKR_BORROW_ENABLED"),
    ("EarningsWhispers RSS",                         ("earningswhispers",),     "EARNINGSWHISPERS_ENABLED"),
    # KI-Agent-Quellen
    ("KI-Agent: Claude Haiku",                       (),                        None),
    ("News-Sentiment (5+ RSS-Feeds)",                ("news_rss",),             None),
    ("StockTwits API",                               ("stocktwits",),           "STOCKTWITS_ENABLED"),
    ("yfinance Options-Chains (UOA)",                ("uoa",),                  "UOA_ENABLED"),
    ("SEC EDGAR (8-K · Form 4 · 13D/13G)",           ("edgar_8k", "edgar_form4",
                                                      "edgar_13d_g"),           "EDGAR_FILINGS_ENABLED"),
    ("FDA RSS · FINRA Daily SSR · Insider",          (),                        None),
    ("ntfy.sh (Push-Notifications)",                 (),                        None),
]


# ── Digest-Konsekutiv-Schwelle: provider-spezifische Overrides ────────────
#
# Basis-Konstante ``DIGEST_CONSECUTIVE_THRESHOLD = 3`` lebt aus historischen
# Gründen in ``health_check.py:1116`` (zusammen mit den Coverage-Schwellen
# DIGEST_COVERAGE_THRESHOLD_TIER1/TIER23). Bewusste Inkonsistenz akzeptiert
# — die Override-Konstante lebt hier zentral in config.py, der Default wird
# in health_check.py weiter direkt verwendet (Override-Lookup via
# ``.get(prov, DIGEST_CONSECUTIVE_THRESHOLD)`` in
# ``aggregate_provider_fails``).
#
# WAS:
#   Pro-Provider-Override für die N-in-Folge-Schwelle, ab der ein
#   Tier-2/3-Provider als ``warn`` aggregiert wird. Default bleibt 3.
#
# WARUM finviz:
#   - finviz ist seit 19.05.2026 dokumentiert von Tier 1 → Tier 2 herab-
#     gestuft (HEALTH_CHECK_PROVIDER_TIER["finviz"]=2, oben).
#   - Empirisch (28.05.2026): finviz speist als SF-Quelle 0/100 der letzten
#     backtest_history-Einträge — yfinance deckt 100/100 ab, kein finviz-
#     only Score-/Conviction-/Filter-Feld existiert (verifiziert per
#     Source-Inspection).
#   - Der 22-in-Folge-Alarm ist daher Mechanik-Rauschen (Provider zählt
#     Failures agnostisch zur Wirkung), keine Datenqualitäts-Frage.
#   - Schwelle 100 lässt einen ECHTEN Tier-1-Rückkehr-Ausfall weiterhin
#     sichtbar (33× Lag gegenüber Default ist akzeptabel, weil finviz
#     dokumentiert Tier-2 ist).
#
# 30.06.-BACKLOG (Option α aus der Diagnose 28.05.):
#   Strukturelle Aufräumung — Provider zurückbauen (finviz-Pfade entfernen,
#   Aggregator-Emit am Daily-Run-Ende konditional). Diese Schwelle hier
#   wird damit obsolet und sollte entfernt werden.
#
# Pflege:
#   Neuer Provider-Override → einfach Schlüssel ergänzen, KEIN Code-Touch
#   in health_check.py nötig (Lookup ist dict-getrieben). Override-Dict
#   leer/fehlend → fällt sauber auf Default 3 zurück.
DIGEST_CONSECUTIVE_THRESHOLD_OVERRIDES = {
    "finviz": 100,
}


# ── Health-Check S10 — Daten-Integritäts-Check (Phase 1, additiv) ──────────
#
# Erkennt wenn ein MUSS-gefülltes Feld in ``backtest_history.json`` dauerhaft
# leer bleibt (Pattern hist_5d-Bug 14.05.–21.05.2026: drei Trend-Felder zu
# 100 % null, eine Woche unbemerkt). Premium-Ziel-Baustein: das System fragt
# sich selbst, ob die Daten-Mechanik durchläuft.
#
# Phase 1 ist bewusst minimal — nur die hist_5d-Bug-Klasse + die wahr-
# scheinlichste rolling-Update-Bug-Klasse (return_3d/5d). Phase 2 wird die
# Listen erweitern (restliche V4-MUSS-Felder, return_10d, agent_signals.json,
# score_history.json), sobald 2–4 Wochen Betrieb gezeigt haben, dass die
# Schwellen + false-positive-Rate beherrscht sind.
#
# Schwellen-Logik:
#   - MUSS-Felder: pct_null in letzten 20 V4-Einträgen → warn ≥ warn_pct,
#     crit ≥ crit_pct. CRIT nur für die „stiller-Tod"-Klasse.
#   - LAG-Felder: pct_null in gealterten Einträgen (≥ lag_trading_days alt)
#     → warn ≥ warn_pct. **Nie crit** (fehlende Outcomes ärgerlich, nicht akut).
#   - Wochenend-Filter beim Laden: Einträge mit weekday() ≥ 5 werden
#     ausgeklammert (die 96 Bestands-Leichen würden sonst LAG-Pfad
#     dauerhaft false-positive machen).

S10_MUSS_FIELDS = {
    # Vier Trend-Felder aus PR #142 (Schema v4). hist_5d-Propagation seit
    # PR #244 wieder funktional → Felder sollen ab nächstem postclose-Run
    # gefüllt sein.
    "rvol_buildup_5d":     {"warn_pct": 30.0, "crit_pct": 70.0},
    "vol_stability_5d":    {"warn_pct": 30.0, "crit_pct": 70.0},
    "coiled_spring_score": {"warn_pct": 30.0, "crit_pct": 70.0},
    "si_trend_5d_slope":   {"warn_pct": 30.0, "crit_pct": 70.0},
}

S10_LAG_FIELDS = {
    "return_3d": {"lag_trading_days": 3, "warn_pct": 20.0},
    "return_5d": {"lag_trading_days": 5, "warn_pct": 20.0},
}

# Negativliste: bekannte V4-Felder, die wir bewusst NICHT prüfen.
# Wer ein NEUES Feld einführt, das hier nicht steht, löst Auto-Detect-WARN
# aus („Feld X aufgetaucht, nicht klassifiziert") und wird dadurch zur
# Klassifikation gezwungen. Genau das Premium-Ziel-Prinzip: das System
# bemerkt, was es nicht versteht.
#
# Liste wurde aus den 37 keys aller V4-Einträge in backtest_history.json
# am 21.05.2026 abgeleitet. Minus die 6 in S10_MUSS_FIELDS + S10_LAG_FIELDS.
# ── Sammel-Felder-Status-Panel (Frontend-Anzeige, Datenerhebungs-Fortschritt) ──
# REIN ANZEIGE: das Backtesting-Panel (#bt-section) rendert daraus eine read-only
# Kachel mit non-null-Zählern pro Feld. KEIN Score-/Filter-/Push-Effekt.
# Bewusst HIER (config.py) statt in generate_report.py: so tauchen die Backtest-
# Feldnamen NICHT als Literale im Score-Pfad-Source auf → die Look-Ahead-
# Isolations-Guards (mock_test_{si_velocity_pub,days_to_earnings,
# entry_past_return_5d}) bleiben unberührt grün. generate_report.py injiziert
# den Wert nur als JS-Render-Konstante (json.dumps). config.py nennt diese
# Feldnamen ohnehin schon (S10_OBSERVED_FIELDS) — kein neuer Leak-Surface.
# Format je Eintrag: (roh_feldname, anzeige_label, status_text). Der Zähler (n)
# wird dynamisch clientseitig aus _btData berechnet — NICHT hier.
COLLECT_STATUS_FIELDS = [
    ("max_gain_pct",
     "Spanne Tief→Hoch, Tag 0–10 (max_gain_pct)",
     "Ziel-/Ergebnisgröße inkl. Einstiegstag, nicht ab Einstiegskurs · "
     "kein Prädiktor · unvalidiert"),
    ("conviction_score",
     "Conviction-Aggregat (conviction_score)",
     # #468-Single-Source: die Auswertbarkeits-/Validierungs-Aussage lebt NUR in
     # SCORE_STATUS_LABELS["conviction"] (seit #487 korrekt). Diese Sammel-Zeile
     # behauptet KEINE Reife-Schwelle/Bereitschaft mehr — die live „N gereift"
     # (aus _btData) überschritt die alte 100er-Schwelle und las sich fälschlich
     # als „bereit", während die Status-Zeile (seit 08.12.2026 „Kein Mehrwert
     # belegt") nichts davon sagt. Sie zählt nur.
     # Anti-Drift (#488): kein hartkodiertes Datum.
     "zählt nur, wie viel gesammelt und wie viel davon fertig ist — ein "
     "Eintrag wird erst rund 2 Wochen nach dem Kauftag fertig"),
    ("days_to_earnings",
     "Kalendertage bis Earnings (days_to_earnings)",
     "sammelt · unvalidiert · auswertbar ab ~Q4 2026 (Ziel n ≥ 40 gereift)"),
    ("entry_past_return_5d",
     "Kursbewegung 5 Handelstage vor Entry (entry_past_return_5d)",
     "sammelt · unvalidiert · auswertbar ab ~Q4 2026 (Ziel n ≥ 40 gereift, nur OoS-vorwärts — Backfill nicht gepoolt)"),
    ("si_velocity_pub",
     "Short-Interest-Änderungsrate (si_velocity_pub)",
     "sammelt · unvalidiert · auswertbar ab ~Q4 2026 (Ziel n ≥ 40 gereift)"),
]

# Sechster Sammel-Status-Eintrag: SI-Positions-Zeitreihe. SEPARATE Datei
# (si_position_history.json, dict-of-lists {ticker:[punkte]}), NICHT im
# backtest_history-Record — daher eigener clientseitiger Fetch + eigene
# Zähl-Logik (Ticker mit ≥ 2 Serienpunkten = auswertbares 1-Monats-Delta;
# Gesamt-Ticker als Kontext). Label/Status/Dateiname zentral hier (Weg-A-
# Muster analog COLLECT_STATUS_FIELDS) → KEIN Feldname-/Dateiname-Literal im
# generate_report-Frontend-Source, Look-Ahead-Isolations-Guards bleiben grün.
# Format: (anzeige_label, status_text, dateiname). REIN ANZEIGE, kein Signal.
SI_POSITION_STATUS_ROW = (
    "Short-Interest-Position (si_position_history)",
    "sammelt · unvalidiert · auswertbar ab ~Q4 2026 (mehrere Settlement-Zyklen)",
    SI_POSITION_HISTORY_FILE,
)

# Siebter Sammel-Status-Eintrag: materielle-8-K-Sammelfeld (§6c). Das Feld
# ``material_8k_events`` liegt IM backtest_history-Record (wie die 5 Felder
# oben), ist aber ein WRAPPER-Dict ({collected, reason, cik, truncated,
# events[]}) statt eines Skalars → eigene Zähl-Semantik (kein non-null/
# return_10d-Reife-Zähler): „N gesammelt" = Records mit collected===true
# (Collector lief erfolgreich; fail-soft collected=false zählt NICHT),
# „M mit Event" = davon mit ≥1 gesammeltem 8-K. Format (feldname, label,
# status) analog COLLECT_STATUS_FIELDS → KEIN Feldname-Literal im generate_
# report-Frontend-Source (Look-Ahead-Isolations-Guard material_8k H1 bleibt
# grün, Feldname wird injiziert). REIN ANZEIGE, kein Signal, keine Bewertung.
MATERIAL_8K_STATUS_ROW = (
    "material_8k_events",
    "Materielle 8-K (material_8k_events)",
    "sammelt forward seit 18.07. · unvalidiert · kein Signal · FDA-Teilmenge "
    "dünn (Auswertung ~2027), breite Katalysator-Auswertung früher",
)

# ── attention_wiki: Wikipedia-Pageviews Attention-Feed (Spec: docs/) ─────────
# Forward-only S10_OBSERVED-Sammlung (Svoboda SI × Attention). Kein Score/
# Filter/Push. Wrapper-Dict pro Record ({substrate, article_qid, article_title,
# views_t_minus_1, views_t, ..., baseline_30d_median, delta_ratio}) — eigene
# Zähl-Semantik (kein Skalar): „N gesammelt" = Records mit attention_wiki-
# Wrapper, „M mit Artikel" = davon substrate==='en'. Format (feldname, label,
# status) analog MATERIAL_8K_STATUS_ROW → KEIN Feldname-Literal im generate_
# report-Frontend-Source (Look-Ahead-Isolations-Guard bleibt grün, Feldname
# wird injiziert). REIN ANZEIGE, kein Signal.
WIKI_ATTENTION_ENABLED         = True    # Master-Switch (Sammlung im postclose)
WIKI_ATTENTION_HTTP_TIMEOUT    = 20      # Sekunden pro HTTP-Call
WIKI_ATTENTION_SLEEP_S         = 0.3     # Delay zwischen Calls (Rate-Limit-Schutz)
WIKI_ATTENTION_RUN_BUDGET_S    = 60.0    # Wall-Clock-Budget der Sammlung (fail-soft)
WIKI_ATTENTION_BASELINE_DAYS   = 30      # Baseline-Fenster (Kalendertage, bis T-2)
WIKI_ATTENTION_BASELINE_MIN_N  = 10      # Baseline null, wenn weniger Tage Daten
WIKI_ATTENTION_BACKFILL_WINDOW_DAYS = 3  # T+1-Nachtrag-Fenster (Retry-Toleranz)
WIKI_ATTENTION_MAP_FILE        = "wiki_ticker_map.json"  # eingefrorene Auflösung
WIKI_ATTENTION_STATUS_ROW = (
    "attention_wiki",
    "Wikipedia-Attention (attention_wiki)",
    "sammelt forward · unvalidiert · kein Signal · Abdeckung ~½ (tiefe Micro-"
    "Caps ohne Artikel = substrate none, ehrlicher Normalfall)",
)

# ── Score-Status-Kennzeichnung + Status-Drift-Wecker (Single-Source) ────────
# EINZIGE Validierungs-Wahrheit für Panel UND Karten-Badges. Vorher gab es zwei
# Quellen (compute_score_confidence-Stufen + diese Labels), die driften konnten
# (Setup „robust" im Panel vs. „unvalidiert" auf der Karte). Jetzt: der
# VALIDIERUNGS-Status kommt NUR von hier; compute_score_confidence liefert nur
# noch die DATEN-Dimension (n gereift). Rein anzeigend/erinnernd — KEIN Score-/
# Ranking-/Filter-Effekt. Der Text lebt AUSSCHLIESSLICH hier (Single-Source,
# analog COLLECT_STATUS_FIELDS) — NIE als Literal im generate_report-Template.
#
# Felder je Eintrag:
#   status      : epistemischer Stand des SCORES (beschreibt Methodik, nicht die
#                 Aktie). Karten-Badge (setup/monster/ki/conviction) UND Panel-
#                 Status-Zeile (alle 6) lesen daraus.
#   status_date : Datum des REGISTRIERTEN Befunds (ISO) — trägt seine EIGENE
#                 Aktualität, NICHT der Render-Zeitstempel.
#   review_by   : nächste Re-Test-Fälligkeit (ISO) oder None. Der tägliche
#                 Daily-Run-Wecker pusht, sobald heute > review_by. None = kein
#                 Kalender-Re-Test (falsifiziert oder datengetrieben) → kein Push.
#   review_cond : optionaler Klartext, wenn review_by None (Bedingung/Grund).
#
# PFLEGE-PFLICHT (EINE Liste, ersetzt die alte selektive Pflege): bei JEDEM
# Re-Test-Befund status + status_date + review_by hier anpassen. Der Wecker
# erinnert automatisch an fällige Reviews — kein manuelles Nachhalten mehr.
# Registrierte Befunde (Quelle SESSION_HANDOVER, Stand 21.07.2026):
#   setup      30.06.: AUC ~0.40 invertiert, kein Edge → Re-Test über den
#              Setup-Edge-Re-Test-Freeze (eingefroren 10.10.2026, automatisch
#              bei n≥250, kein Kalendertermin mehr — siehe review_cond)
#   earliness  30.06. (#394): AUC 0.77 (13.05.) fällt OoS auf 0.47–0.52 → falsif.
#   monster    30.06./04.07.: AUC 0.76→0.51 kollabiert
#   ki         15.07.: kein belegter Effekt (AUC 0.61/0.58, CI<0.5); Re-Test
#              über den KI-Score-Edge-Test-Freeze (eingefroren 13.10.2026,
#              automatisch bei n≥250 — siehe review_cond)
#   conviction 30.06. (Prüfpunkt P3): Aggregat, Edge unbelegt — Re-Test über
#              Test c (Conviction-Zusatznutzen) im Setup-Edge-Freeze (Erratum
#              10.10.2026, automatisch bei n≥250 — siehe review_cond)
#   exit       01.07. Exit-Timing B.1: Δ~+4pp Hinweis, Holm-negativ. Der
#              exit_pressure-SCORE selbst hat KEINEN Validierungs-Pfad (Closed-
#              Trades-Schema offen) — review_by ans Exit-Timing-Sept-Fenster
#              gehängt (Erinnerung), Wortlaut hält Score≠Timing auseinander.
# Keys = conf_key aus compute_score_confidence.
# ── Status-Farbsemantik (Folge-PR zu #468) ─────────────────────────────────
# `status_kind` gibt dem Status-Text einen SEMANTISCHEN Zustand (Zweitkanal
# Farbe; der Text bleibt Erstkanal). GENAU vier erlaubte Werte, jeder mit
# EINER Farbe (Farbwert lebt einzig in head.jinja `.conf-kind-*` — hier nur
# der Schlüssel, keine Hex-Codes):
#   falsified → ROT   — geprüft und durchgefallen (OoS-kollabiert/falsifiziert)
#   pending   → BLAU  — noch ungeprüft, Re-Test terminiert/bedingt (Info-Blau
#                        aus der Panel-Palette, KEINE Warnung)
#   heuristic → GRAU  — Heuristik, beansprucht keinen Edge
#   validated → GRÜN  — Holm + Bootstrap-CI belegt (Erfolgs-Definition).
#                        Heute unvergeben (paper_c 07.–12.11.2026 grün, dann
#                        zurück auf blau). Nur erlaubt mit `eval_ref` auf eine
#                        eval_results.jsonl-Zeile mit verdict "Beleg" (Wächter
#                        im Mock-Test).
# PFLEGE-PFLICHT (unverändert Single-Source): ein Status-Wechsel nach einem
# Re-Test ändert Text UND status_kind UND status_date UND review_by (bzw.
# review_cond) in DEMSELBEN Eintrag — nie nur eins davon. Konkrete Termine
# leben NUR im Eintrag, nicht als Datums-Literal in diesem Kommentar (Drift-Falle).
SCORE_STATUS_LABELS = {
    "setup": {
        # 08.12.2026 (Easy-Entscheid 06.12.): Setup-Edge-Freeze ausgewertet
        # 03.12.2026 (eval_results setup_edge_a „Beleg“, setup_edge_b
        # „Unklar“). Farbe unverändert blau — GRÜN bleibt unvergeben (nur Teil-
        # beleg: 1 Fenster, nur Ziel a, nach Kosten schließt das CI 0,5 ein).
        # Zahlen aus eval_results.jsonl / Protokolleintrag 04.12.2026.
        "status":      "Teilbeleg: 5-Tage-Treffer",
        "status_kind": "pending",
        "status_date": "2026-12-03",
        "review_by":   None,
        "review_cond": "Getestet, ob eine Aktie nach 5 Handelstagen mindestens "
                       "5 % im Plus steht: AUC 0,61 [0,53; 0,69], n = 250 "
                       "(131 Aktien, 1 Fenster). 0,61 heißt: Von einer "
                       "Treffer-Aktie und einer Nicht-Treffer-Aktie hat in 61 "
                       "von 100 Fällen die Treffer-Aktie den höheren Score. "
                       "Nicht belegt: Rendite nach 10 Tagen; nach Handelskosten "
                       "schließt das Intervall 0,5 ein (0,59 [0,49; 0,67]). "
                       "Hinweis ohne Prüfurteil (n = 20): in unruhigen "
                       "Marktphasen (VIX 25–35) zeigte der Score in die "
                       "Gegenrichtung (0,20 [0,03; 0,43]). Kein Kaufsignal.",
    },
    "monster": {
        "status":      "OoS-kollabiert",
        "status_kind": "falsified",
        "status_date": "2026-06-30",
        "review_by":   None,
        "review_cond": "falsifiziert (AUC-Kollaps 0.76→0.51) — kein Re-Test geplant",
    },
    "ki": {
        # 08.12.2026 (Easy-Entscheid 06.12.): KI-Score-Freeze ausgewertet
        # 03.12.2026 (ki_score_a „Beleg“, ki_score_b „Unklar“). Alle 250 Zeilen
        # über den Stichwort-Weg (ki_sentiment_source = keyword) — daher der
        # Zusatz im Schild. Farbe unverändert grau.
        "status":      "Teilbeleg: 5-Tage-Treffer (Stichwort-Weg)",
        "status_kind": "heuristic",
        "status_date": "2026-12-03",
        "review_by":   None,
        "review_cond": "Getestet, ob eine Aktie nach 5 Handelstagen mindestens "
                       "5 % im Plus steht: AUC 0,64 [0,57; 0,71], n = 250 "
                       "(131 Aktien, 1 Fenster). 0,64 heißt: Von einer "
                       "Treffer-Aktie und einer Nicht-Treffer-Aktie hat in 64 "
                       "von 100 Fällen die Treffer-Aktie den höheren Score. Er "
                       "rechnet derzeit vor allem mit Tagesbewegung und Volumen, "
                       "dazu Stichwörtern in den Nachrichten; die KI-Bewertung "
                       "fließt praktisch nicht ein. Nicht belegt: Rendite nach "
                       "10 Tagen. Hinweis ohne Prüfurteil (n = 20): in unruhigen "
                       "Marktphasen (VIX 25–35) eher Gegenrichtung (0,28 "
                       "[0,07; 0,53], unsicher). Kein Kaufsignal.",
    },
    "conviction": {
        # 08.12.2026 (Easy-Entscheid 06.12.): Test c ausgewertet 03.12.2026
        # (setup_edge_conviction_c „Unklar“). Farbe unverändert blau.
        "status":      "Kein Mehrwert belegt",
        "status_kind": "pending",
        "status_date": "2026-12-03",
        "review_by":   None,
        "review_cond": "Getestet, ob Conviction 5-Tage-Treffer besser trennt "
                       "als der Setup-Score: Unterschied −0,06 [−0,14; +0,03], "
                       "n = 250 (1 Fenster) — kein belegter Zusatznutzen. Kein "
                       "Kaufsignal.",
    },
    "earliness": {
        "status":      "OoS falsifiziert (AUC 0.77 → 0.47–0.52)",
        "status_kind": "falsified",
        "status_date": "2026-06-30",
        "review_by":   None,
        "review_cond": "falsifiziert 30.06. — kein Re-Test im Kalender",
    },
    "exit_pressure": {
        # 07.11.2026: Status-Text an das §4-Ergebnis angeglichen (Exit-B.1
        # beide Arme „Unklar“, Nachfolger-Freeze n=500). review_by bleibt als
        # historischer Beleg stehen (Opt-Out-Entscheid 30.10.2026,
        # STATUS_REVIEW_WECKER_SKIP_LABELS).
        "status":      "unvalidiert · Score-Edge unbelegt · Exit-Timing-Re-Test "
                       "07.11. „Unklar“, Nachfolger-Test läuft (n=500)",
        "status_kind": "pending",
        "status_date": "2026-11-07",
        "review_by":   "2026-09-30",
    },
    # Paper C (Momentum 5T → Spanne Tief→Hoch ≥ 30 % in Tag 0–10). Verlauf:
    # 07.11.2026 GRÜN ("validated", Easy-Entscheid nach dem formalen Beleg);
    # 12.11.2026 zurück auf BLAU ("pending", Easy-Entscheid 11.11. nach dem
    # Gipfel-Bericht): der Beleg misst max_gain_pct = Spanne laufendes Tief →
    # Hoch INKLUSIVE Einstiegstag, nicht den Gewinn ab Einstiegskurs. Die
    # handelbare Variante ist eingefroren (Freeze „Paper C handelbar“,
    # 12.11.2026) und wird NACH der Replikation ausgewertet (Auslöser n ≥ 500).
    # 27.12.2026: Replikation der Spanne am 25.12.2026 „Unklar“ — Status und
    # Texte nennen das; bleibt BLAU, weil der handelbare Test läuft.
    # eval_results.jsonl und Verdikt bleiben unverändert — nur die Anzeige ändert sich.
    # GRÜN-REGEL (unverändert): "validated" NUR mit `eval_ref` auf eine
    # eval_results-Zeile mit verdict "Beleg" (Wächter test_15/test_17 in
    # scripts/mock_test_score_status_badges.py). Heute ist GRÜN unvergeben.
    # `eval_ref` bleibt als Verweis auf den formalen Befund stehen (färbt nicht).
    # Rein Anzeige — kein Score-/Filter-/Push-Effekt.
    "paper_c": {
        "status":      "Replikation nicht bestätigt (Unklar, 25.12.2026) · "
                       "handelbare Variante: Test läuft, ~Ende Jan. 2027",
        "status_kind": "pending",
        "status_date": "2026-12-25",
        "review_by":   None,
        "review_cond": "erster Befund 07.11.2026 nur für die Spanne Tief→Hoch "
                       "inkl. Einstiegstag (AUC 0,61 [0,56–0,66], n=668, "
                       "1 Fenster). Replikation auf neuen Daten 25.12.2026: "
                       "Unklar (AUC 0,49 [0,42–0,56], n=310) — der erste Befund "
                       "hat sich nicht wiederholt; kein Beleg für Gewinn ab "
                       "Einstieg. Handelbare Variante eingefroren 12.11.2026, "
                       "Auslöser n ≥ 500 (Stand 26.12.: 310; Schätzung ~Ende "
                       "Jan. 2027, nicht bindend)",
        "eval_ref":    {"file": "eval_results.jsonl", "test_id": "paper_c_gipfel"},
    },
    # Hypothesen-Runde November 2026, Stufe 1 (Einstiege 21.07.–23.10.2026,
    # Familie hyp_nov26_s1, Freeze PR #684). Anzeige-PR Teil B (Easy-Auftrag
    # 13.11.2026): H-I BLAU (Beleg nur für das Gipfel-Ziel, 1 Fenster — Rendite-
    # Test läuft); H-G/H-K „Unklar“ (keine Widerlegung, laut Block kein Stufe-2-
    # Lauf) → GRAU (beansprucht nichts). Die Zahlen im Panel kommen zur Render-
    # Zeit aus eval_results.jsonl (`eval_ref`), nicht aus diesem Text. GRÜN
    # bleibt unvergeben (eval_ref färbt nicht). Rein Anzeige.
    "h_i": {
        "status":      "Beleg (Gipfel), 1 Fenster — Rendite-Test läuft",
        "status_kind": "pending",
        "status_date": "2026-11-12",
        "review_by":   None,
        "review_cond": "niedrigere Inst-Beteiligung → häufiger +30 % im Hoch ab "
                       "Eröffnung Tag 1; kein Beleg für Rendite. Bestätigung "
                       "(Stufe 2) und Rendite-Test laufen blind ab 24.10.2026 "
                       "(Auslöser n ≥ 500)",
        "eval_ref":    {"file": "eval_results.jsonl", "test_id": "hi_s1"},
    },
    "h_g": {
        "status":      "Unklar (1 Fenster) · kein Folgetest",
        "status_kind": "heuristic",
        "status_date": "2026-11-12",
        "review_by":   None,
        "review_cond": "Gewinnziel +30 % ab Eröffnung Tag 1 vs. Halten bis "
                       "Schluss Tag 10 — keine Widerlegung, kein Beleg",
        "eval_ref":    {"file": "eval_results.jsonl", "test_id": "hg_s1"},
    },
    "h_k": {
        "status":      "Unklar (1 Fenster) · kein Folgetest",
        "status_kind": "heuristic",
        "status_date": "2026-11-12",
        "review_by":   None,
        "review_cond": "8-K-Meldung ja/nein → +30 % im Hoch ab Eröffnung Tag 1 "
                       "— keine Widerlegung, kein Beleg",
        "eval_ref":    {"file": "eval_results.jsonl", "test_id": "hk_s1"},
    },
    # Treffer-Score (SUW, „Leerverkäufer unter Wasser“) — eingefroren 15.11.2026
    # (Block „VORABREGISTRIERUNG — SUW“, Easy-Entscheid). Anzeige-Stufe
    # „Eingefroren, Test läuft“ → GRAU (heuristic) mit „in Prüfung“. Der Zähler
    # „Test läuft: x von 60 Einstiegstagen“ kommt zur Render-Zeit aus
    # scripts/suw_eval.count_trigger_days (nur date/grund). Die Zahl in
    # review_cond stammt aus dem Freeze-Block (Erkundung, Einstiege ≤ 23.10.).
    # Keine Rendite-/Trefferzahl aus Einstiegen ab 24.10.2026. Rein Anzeige.
    "suw": {
        "status":      "in Prüfung · eingefroren 15.11.2026",
        "status_kind": "heuristic",
        "status_date": "2026-11-15",
        "review_by":   None,
        "review_cond": "Erkundung Juli–Okt. 2026: obere minus untere Tageshälfte "
                       "+4,48 Pkt (10-Tage-Rendite) — Erkundung, kein Beleg. "
                       "Auswertung bei 60 Einstiegstagen (ca. Februar 2027); "
                       "Gegenprobe an anderen Aktien: nicht bestätigt, Richtung offen",
    },
}

# Reihenfolge + Anzeigename der Befund-Zeilen ohne Daten-Dimension im
# Konfidenz-Panel (nach den sechs Scores). Rein Anzeige.
SCORE_STATUS_EXTRA_ROWS = (
    ("paper_c", "Momentum 5T (Paper C)"),
    ("h_i",     "Inst-Beteiligung (H-I)"),
    ("h_g",     "Gewinnziel +30 % (H-G)"),
    ("h_k",     "8-K-Meldung (H-K)"),
    ("suw",     "Treffer-Score (SUW)"),
)

# Hinweis unter dem Wert „Institutioneller Anteil“ (Detailbereich der Karte),
# Easy-Auftrag 13.11.2026 (open_item inst-anzeige-farbe): Farbe neutral, keine
# Schwellen, kein Marker im Kartenkopf. Wortlaut von Easy vorgegeben.
INST_OWNERSHIP_HINT = (
    "Niedrigere Beteiligung: belegt sind häufigere Sprünge über +30 % im Hoch "
    "(1 Zeitfenster) — NICHT eine höhere Rendite. Kein Kaufsignal."
)

# Explorative Zeile im Konfidenz-Panel (Easy-Auftrag 13.11.2026, Teil B).
# HERKUNFT: Rendite-Landkarte (Bericht 13.11.2026, 00:43 UTC), main 26b7edfa,
# 669 forward-Einstiege 21.07.–23.10.2026, Kauf Eröffnung Tag 1 → Schluss
# Tag 10, Bootstrap N = 2000, Seed 42, 69 Vergleiche. KEIN Beleg — die
# Bestätigung ist K1 (Freeze „Landkarte K1/K2“, blind ab 24.10.2026).
# Zahlen nur mit Kennzeichnung „explorativ, 1 Fenster“.
K1_EXPLORATIVE_ROW = {
    "label": "Top-10 als Kaufliste",
    "text":  ("Juli–Okt. 2026: vor Kosten etwa null (−1,1 % [−2,6; +0,5]), nach "
              "angenommenen Kosten im Minus (−5,0 % [−6,4; −3,4] bei −4 %) — "
              "Bestätigung läuft (K1)"),
    "note":  ("explorativ, 1 Fenster · n = 669, Kauf Eröffnung Tag 1 bis Schluss "
              "Tag 10 · Quelle Rendite-Landkarte 13.11.2026"),
}

# Erlaubte status_kind-Werte (Single-Source für Anzeige + Mock-Test-Wächter).
SCORE_STATUS_KINDS = ("falsified", "pending", "heuristic", "validated")

# Karten-Zeile „Momentum 5T“ (Easy-Entscheid 07.11.2026, rein Anzeige). Der
# Wert kommt LIVE aus dem Enrichment (price gegen close_5td_before_entry), NIE
# aus entry_past_return_5d in backtest_history/Export (Look-Ahead-Konvention).
# `status_key` zeigt auf den SCORE_STATUS_LABELS-Eintrag (Farbe), `text` ist
# der Befund-Zusatz. Rückweg: PAPER_C_BADGE = {} → die Zeile verschwindet.
# 12.11.2026 (Easy-Entscheid 11.11.): Text ohne Beleg-Behauptung — „Spanne“
# misst inkl. Einstiegstag, die handelbare Variante wird noch getestet.
# Nach der Replikation NUR hier (und im Label-Eintrag "paper_c") anpassen.
PAPER_C_BADGE = {
    "status_key": "paper_c",
    # Kurz gehalten: 2 Zeilen auf dem iPhone bei Standardschrift (15 px,
    # 375–390 px Breite, Playwright-gemessen 12.11.2026).
    # 27.12.2026 (Easy-Entscheid): Replikation der Spanne am 25.12.2026
    # ausgewertet — Verdikt „Unklar“ (AUC 0,49 [0,42–0,56], n = 310,
    # eval_results `paper_c_replikation_gipfel`). Kein „höher = größere
    # Spanne“ mehr; der Punkt bleibt blau (handelbarer Test läuft).
    "text": "Spanne: Replikation nicht bestätigt · "
            "ab Einstieg: Test läuft, ~Jan.",
}

# Kopfzeile im Konfidenz-Panel (Produkt-Text, einfache Sprache). Zahlen nur
# aus eval_results.jsonl bzw. den Freeze-Blöcken; Termine sind Schätzungen.
# Platzhalter {n_tests} / {belege} / {stand} füllt der Renderer aus
# eval_results.jsonl (Zeilen = ausgewertete Bestätigungstests, verdict
# „Beleg“, jüngstes evaluated_at) — Teil B 13.11.2026, statt fester „4“.
# PFLEGE: Der feste Satzteil nennt die Ziele der „Beleg“-Zeilen in
# eval_results (Stand 27.12.2026: Gipfel-Ziele paper_c_gipfel, hi_s1;
# 5-Tage-Treffer setup_edge_a, ki_score_a; je 1 Fenster; 10-Tage-Rendite
# „Unklar“). Kommt ein neuer Beleg oder eine Replikation dazu, Text anpassen.
# 27.12.2026: Replikation Paper C (paper_c_replikation_gipfel) „Unklar“ ergänzt.
VALIDATION_SUMMARY_TEXT = (
    "Stand {stand}: {n_tests} Bestätigungstests ausgewertet, {belege} "
    "— je 1 Fenster: Gipfel-Ziele (Hoch ≥ 30 %) und 5-Tage-Treffer "
    "(Setup, KI: nach 5 Handelstagen mindestens 5 % im Plus); kein Beleg für "
    "die Rendite nach 10 Tagen, Conviction ohne belegten Mehrwert. Paper C: "
    "der erste Befund zur Spanne hat sich auf neuen Daten nicht wiederholt "
    "(Replikation 25.12.2026: Unklar); handelbare Variante (ab "
    "Einstiegskurs) Schätzung ~Ende Jan. 2027. H-I: Bestätigung und "
    "Rendite-Test laufen. Exit-B.1 „Unklar“ — Nachfolger-Test läuft (n=500, "
    "Schätzung ~Mitte 2027). Kein Kaufsignal."
)

# Status-Drift-Wecker (Teil 2): der TÄGLICHE Daily-Run (generate_report.main)
# ruft status_review_reminder.run() → erinnert per ntfy an fällige Re-Tests.
# Reine Erinnerung, ändert NICHTS. GEDROSSELT deterministisch via Wochentag-Gate
# (kein State-File): feuert nur am WECKER-Wochentag im POSTCLOSE-Lauf → im
# Cron-Regelbetrieb 1×/Woche/Score (ein zweiter postclose-Lauf am selben Tag,
# z. B. manueller Dispatch, würde erneut erinnern — akzeptiert, reine
# Erinnerung). ntfy-Mechanik-Muster analog scripts/lit_reminder.py.
STATUS_REVIEW_WECKER_ENABLED  = True
STATUS_REVIEW_WECKER_WEEKDAY  = 0            # 0 = Montag (datetime.weekday())
STATUS_REVIEW_WECKER_TITLE    = "⏰ Status-Review fällig"
STATUS_REVIEW_WECKER_TAGS     = "alarm_clock"
STATUS_REVIEW_WECKER_PRIORITY = "default"    # Erinnerung, kein Aktions-Signal

# Per-Label-Opt-Out (Easy-Entscheid 30.10.2026, Variante B für exit_pressure):
# exit_pressure hat laut eigenem Kommentar in SCORE_STATUS_LABELS keinen
# automatischen n>=250-Freeze-Auslöser (anders als setup/conviction/ki) —
# `review_by` blieb seit 30.09.2026 überfällig und der Wecker feuerte
# wöchentlich ohne Aussicht auf Auflösung. Bewusst ALS FLAG statt Löschen
# von `review_by`: das überfällige Datum bleibt als historischer Beleg im
# Dict stehen (find_due_reviews erkennt es weiterhin korrekt als "fällig" —
# das ist nach wie vor ein wahrer Fakt), nur der tatsächliche Push in
# status_review_reminder.run() wird für Labels in dieser Liste unterdrückt.
# Rückweg: Label aus der Liste entfernen (leere Liste = altes Verhalten).
STATUS_REVIEW_WECKER_SKIP_LABELS = frozenset({"exit_pressure"})

S10_OBSERVED_FIELDS = frozenset({
    # Core (immer gesetzt)
    "date", "ticker", "score", "entry_price", "rvol", "dtc",
    "short_float", "si_trend", "backtest_schema_version",
    "short_float_source", "si_trend_source",
    # V4-Setup-Snapshot
    "score_struct", "score_catalyst", "score_timing", "score_raw",
    "combo_bonus", "finra_bonus", "agent_boost_factor",
    "perfect_storm_mult", "score_trend_bonus",
    "pool_member", "pool_position", "pool_size",
    "market_regime", "vix_level",
    # PR-γ-1 Marker (additiv, kein Score-Effekt) — siehe SCORE_NORMALIZATION_VERSION.
    # Ohne diesen Eintrag wuerde S10-Auto-Detect am ersten Daily-Run nach
    # γ-1-Merge ein false-positive WARN "Unklassifiziert: score_normalization_version"
    # ausloesen (PR #246).
    "score_normalization_version",
    # Entry-Score-Vorarbeit (21.05.2026): zwei Sub-Signale fuer das Entry-
    # Timing-Modul (geplant 10.06.). Beide LEGITIM-leer-tolerant, daher
    # nur OBSERVED (kein MUSS-Check, kein LAG-Check). rvol_acceleration
    # ist None wenn rel_volume_yesterday fehlt/0. uoa_atm_ratio ist None
    # wenn Ticker nicht im KI-Agent-monitored-Pool.
    "rvol_acceleration", "uoa_atm_ratio",
    # Entry-Modul-Vorarbeit (Shadow-Persist 25.05.2026): zwei weitere
    # vorgezogene Felder für die Entry-AUC ~30.06. Beide LEGITIM-leer-
    # tolerant (None möglich) → nur OBSERVED, kein MUSS-/LAG-Check.
    # score_delta_t1 ist None bei < 2 Sparkline-Werten; anomaly_freshness
    # ist None wenn der Ticker nie gepusht wurde (0.0 = Push älter 72 h).
    "score_delta_t1", "anomaly_freshness",
    # Twin-Roh-Felder (Shadow-Persist 29.05.2026): ungecappte/un-
    # transformierte Pendants für die Cap-vs-Perzentil-Auswertung ~30.06.
    # score_delta_t1_raw = score_delta_t1 OHNE ±15-Clamp; anomaly_push_age_h
    # = rohes Push-Alter h VOR der Decay-/0-Floor-Transform. Beide leer-
    # tolerant (None) → nur OBSERVED. Schema bleibt v4.
    "score_delta_t1_raw", "anomaly_push_age_h",
    # Cost-to-Borrow-Persistenz (01.06.2026): CTB ins backtest_history für
    # die CTB-Edge-Auswertung ~30.06. LEGITIM-leer (None bei Smallcaps ohne
    # iBorrowDesk-Eintrag) → nur OBSERVED, KEIN MUSS-/LAG-Check (sonst
    # Smallcap-None-WARN). Schema bleibt v4 (additiv).
    "cost_to_borrow",
    # Entry-Timing-Score (Shadow-Mode 06.06.2026): finaler 0–100-Score +
    # Komponenten-Sub-Dict + Anzahl eingehender Komponenten + push_history-
    # Verfügbarkeits-Flag (Option (c) Daten-Ausfall-Marker). KEIN Push/keine
    # Anzeige/kein Score-Effekt → nur OBSERVED, kein MUSS-/LAG-Check
    # (entry_score/-components leer-tolerant bei 0 eingehenden Komponenten).
    # Schema bleibt v4 (additiv).
    "entry_score", "entry_components", "entry_n_components",
    "push_history_available",
    # KI-/Monster-Edge-Persistenz (11.06.2026): zwei additive Felder für die
    # 30.06.-Auswertung, ob der KI-Pfad eigenständigen Edge trägt.
    # monster_score = KI-×1.20/×0.80-Transform des Setup (apply_monster_score);
    # ki_signal_score = roher ki_agent-Score (apply_agent_boost). Beide LEGITIM-
    # leer (None): monster_score fehlt auf Alt-Einträgen vor diesem PR,
    # ki_signal_score ist None ohne agent_signals-Eintrag → nur OBSERVED,
    # KEIN MUSS-/LAG-Check. Schema bleibt v4 (additiv).
    "monster_score", "ki_signal_score",
    # LLM-Fallback-Provenienz (16.07.2026): "llm"/"keyword"/"none" — Confound-
    # Flag für den ki_signal-Re-Test (LLM- vs. Keyword-gescorte News, 15.07.
    # nicht bestimmbar). LEGITIM None auf Alt-Records (forward-only, rückwirkend
    # NICHT rekonstruierbar) → nur OBSERVED, KEIN MUSS/LAG. Schema bleibt v4
    # (additiv). Look-Ahead-frei (reine Analyse-Persistenz, kein Score-Read).
    "ki_sentiment_source",
    # Conviction-Edge-Persistenz (28.06.2026, VORWÄRTS-ERHEBUNG): zwei
    # additive Felder für die spätere Edge-Validierung der Conviction-Achse
    # (Cockpit-Donut, ≥75-Push-Gating). conviction_score = Composite 0..100;
    # conviction_components = {setup, earliness, anomaly, regime}. Beide
    # LEGITIM-leer (None) auf Alt-Einträgen (Erhebung beginnt mit diesem PR)
    # → OBSERVED-Whitelist (NICHT MUSS/LAG: kein min_n/lag-Check sinnvoll bei
    # einem rein neu eingeführten Feld). Schema bleibt v4 (additiv).
    "conviction_score", "conviction_components",
    # LAG-Felder, später (Phase 2)
    "entry_price_t1",
    "return_10d", "return_10d_t1",
    "return_3d_t1", "return_5d_t1",
    "max_drawdown_pct",
    # Hypothese-C-Vorbau (02.07.2026): Spiegel zu max_drawdown_pct — reine
    # Outcome-Persistenz, rolling-Update über dieselbe ≤10-Handelstage-Slice.
    # Nur OBSERVED (KEIN MUSS/LAG-Check, kein min_n sinnvoll bei
    # Fenster erst nach ≥ 10 Handelstagen vollständig; seit 05.11.2026 ist
    # "zu wenig Daten" None statt 0.0 — open_item daily-maxgain-null-statt-0).
    # Schema bleibt v4 (additiv). Pflicht laut Lehre #388, sonst feuert
    # _s10_check_unknown_fields am ersten Record ein WARN.
    "max_gain_pct",
    # Fix 13.11.2026 (open_item max-gain-rolling-fenster-abgeschnitten): Zahl
    # der finalen Tageszeilen, aus denen max_gain_pct/max_drawdown_pct zuletzt
    # gerechnet wurden (≤ 11). None bis zum ersten Rolling-Update → nur OBSERVED.
    "rolling_window_n",
    # Fix "Tag 10 endgültig" (open_item rolling-tag10-nicht-endgueltig): True,
    # sobald das Fenster 11 vollständige Zeilen aus ENDGÜLTIGEN Schlusskursen hat
    # (Lesegrenze last_settled_close_date). Fehlt auf Zeilen, deren Tag 10 noch
    # am Abend von Tag 10 gelesen wurde (Naht je Zeile ablesbar). Nur Kennzeichen.
    "rolling_tag10_endgueltig",
    # Variante A Berichtsdatum (14.11.2026): Laufzeit (ET, ISO) eines
    # Postclose-Laufs NACH Mitternacht ET, der für den letzten Handelstag D
    # schreibt. Nur auf solchen Zeilen gesetzt (KI-/News-/OI-/VIX-Werte aus
    # der Nacht vor der Eröffnung von Tag 1); Abendläufe: Feld fehlt → nur
    # OBSERVED, KEIN MUSS/LAG-Check. Schema bleibt v4 (additiv).
    "nacht_lauf_et",
    # Fix B (14.11.2026, forward-only): Herkunft der letzten Tageszeile im
    # Postclose ("vollstaendig" / "aus_info_gefuellt"; "vortag_rueckfall"
    # entsteht nicht, weil der Guard solche Einträge verwirft) und von ^GSPC
    # ("vollstaendig" / "aus_info_gefuellt" / "unvollstaendig_wie_bisher").
    # Nur OBSERVED, KEIN MUSS/LAG-Check, kein Score-/Filter-Einfluss.
    "letzte_zeile",
    "spx_letzte_zeile",
    # Hypothese-A-Vorbau (05.07.2026, Stufe A — Live-Vorwärts-Erhebung):
    # 5-Trading-Day-Past-Return VOR Entry, aus yfinance-Adj-Close beidseitig
    # (Split-Konsistenz, Reverse-Splits bei Squeeze-Small-Caps häufig).
    # Reine Analyse-/Outcome-Persistenz für die Reversal-Entry-Auswertung
    # („trennt schwacher Past-Return bessere Forward-Returns?"). LEGITIM leer
    # (None) bei IPO < 6 Bars vor Entry oder Delisting → nur OBSERVED, KEIN
    # MUSS/LAG-Check.
    # Look-Ahead-Konvention EINGEFRIEREN (siehe
    # backtest_history._compute_entry_past_return_5d-Docstring): dieses Feld
    # darf NIEMALS als Score-Feature gelesen werden. Falls je live-
    # scharfgeschaltet, MUSS der Score-Input aus dem Live-Enrichment-Dict
    # stock["close_5td_before_entry"] gelesen werden, NICHT aus diesem
    # Backtest-Field (sonst Trainings-/Test-Overlap bei Backfilled Records).
    # Schema bleibt v4 (additiv). Backfill ist separater Stufe-B-PR.
    "entry_past_return_5d",
    # Katalysator-Vorbau (05.07.2026, Stufe A — Hypothese H5): Kalendertage
    # bis zum nächsten AM Report-Tag bekannten Earnings-Termin. Snapshot aus
    # dem Live-Enrichment-Dict s["earnings_days"] (gesetzt in Step 3c von
    # generate_report.py:16502-16540, EarningsWhispers-Cache + yfinance-
    # Fallback). Rohwert = Kalendertage (`(edate - _today_et).days`),
    # konsistent zum Live-Score-Konsumenten _compute_sub_scores:3746-3749
    # (Bucket-Schwellen ≤7 / ≤14).
    # Point-in-time-sauber: Fetch AM Report-Tag → keine später-angekündigten
    # Termine leaken (belegt in Diagnose 05.07.2026).
    # LEGITIM leer (None) bei fehlendem Earnings-Kalender (Micro-Caps ohne
    # öffentliche Termine, ETFs, Non-US) → nur OBSERVED, KEIN MUSS/LAG-Check.
    # Look-Ahead-Konvention EINFROREN (analog entry_past_return_5d): dieses
    # Feld darf NIEMALS als Score-Feature gelesen werden. Live-Score liest
    # bereits stock["earnings_days"] aus dem Enrichment — dieser Pfad bleibt
    # der KANONISCHE Score-Read. Backfill STRUKTURELL NICHT MÖGLICH (heutiger
    # Fetch ≠ damaliger). Nur Vorwärts-Erhebung. Schema bleibt v4 (additiv).
    "days_to_earnings",
    # si_velocity_pub (09.07.2026, PR-3 — VORWÄRTS-ERHEBUNG, Look-Ahead-frei):
    # Relative SI-Änderungsrate über die letzten SI_VELOCITY_PUB_N_REPORTS (=3)
    # PUBLIZIERTEN Reports vor entry_date (Filter ``pub_date <= entry_date``,
    # basiert auf finra_publication_date-Fundament #408). Der ``_pub``-Suffix
    # grenzt bewusst gegen das ältere Displayfeld ``finra_data.si_shares_per_day`` in
    # generate_report.py ab (dort: absolute Shares/Tag über die volle FINRA-
    # History, KEIN pub_date-Filter — bleibt unverändert). Reine Analyse-/
    # Outcome-Persistenz für die si_velocity_pub-Edge-Auswertung. LEGITIM leer
    # (None) bei jungen Tickern mit < 3 SI-Reports oder Tickern ohne FINRA-
    # Coverage → nur OBSERVED, KEIN MUSS/LAG-Check.
    # Look-Ahead-Konvention EINFROREN (analog entry_past_return_5d #402,
    # days_to_earnings #404): dieses Feld darf NIEMALS als Score-Feature
    # aus dem Backtest-Field gelesen werden. Bei je live-Scharfschaltung
    # MUSS der Score-Input aus dem Live-Enrichment
    # ``s["finra_data"]["history"]`` neu berechnet werden — sonst
    # Trainings-/Test-Overlap bei backgefüllten Alt-Records.
    # Schema bleibt v4 (additiv).
    "si_velocity_pub",
    # Materielle-8-K-Sammelfeld (§6c, 19.07.2026, VORWÄRTS-ERHEBUNG,
    # forward-only): Wrapper-Dict {collected, reason, cik, truncated, events[]}
    # mit den point-in-time-sauber gesammelten materiellen 8-K aus SEC-EDGAR
    # (acceptance_datetime <= Report-Zeit, qualifizierende item_codes, matched_
    # terms = FDA-CORE-Annotation). REINE Analyse-/Outcome-Persistenz, KEIN
    # Score-/Filter-/Push-/Anzeige-Effekt → nur OBSERVED, KEIN MUSS/LAG-Check
    # (LEGITIM leer: collected=false bei EDGAR-Ausfall, events=[] bei „keine
    # materiellen 8-K im Fenster"). Look-Ahead-Konvention EINGEFROREN: darf
    # NIEMALS als Score-Feature gelesen werden. Schema bleibt v4 (additiv).
    # Isolierter Rückweg: scripts/purge_material_8k_events.py poppt exakt
    # diesen einen Key (kein Manifest nötig — benannter Key ist eindeutig).
    "material_8k_events",
    # verwaesserung (22.11.2026, Easy-Entscheid, SAMMLUNG): Block mit 424B5-/
    # 424B-Kennzeichen (180 Tage, ET-Datum, Point-in-time) + Rohliste 365 Tage
    # aus dem submissions-JSON von material_8k. KEIN Score-/Filter-/Push-/
    # Anzeige-Effekt, kein Score-Input (Look-ahead-Konvention). Unbekannt = null
    # + Grund. Rückweg: benannter Key, einzeln entfernbar (Muster
    # purge_material_8k_events).
    "verwaesserung",
    # attention_wiki (24.07.2026, VORWÄRTS-ERHEBUNG, forward-only): Wrapper-Dict
    # {substrate, article_qid, article_title, views_t_minus_1, views_t,
    # views_t_backfilled_at, baseline_30d_median, baseline_30d_n, delta_ratio}
    # — Wikipedia-Pageviews als point-in-time Attention-Proxy (Svoboda SI ×
    # Attention). Spec: docs/attention_wiki_spec.md. REINE Analyse-/Outcome-
    # Persistenz, KEIN Score-/Filter-/Push-Effekt → nur OBSERVED, KEIN MUSS/LAG
    # (LEGITIM leer: substrate=none bei Micro-Caps ohne Artikel = null überall;
    # `null` ≠ `0`, hart). Look-Ahead-Konvention EINGEFROREN: darf NIEMALS als
    # Score-Feature gelesen werden (Grep-Test mock_test_attention_wiki).
    # Isolierter Rückweg: scripts/purge_attention_wiki.py poppt diesen Key +
    # löscht wiki_ticker_map.json (beide Artefakte). Schema bleibt v4 (additiv).
    "attention_wiki",
    # source_pools (25.07.2026, VORWÄRTS-ERHEBUNG, forward-only): sortierte LISTE
    # der granularen Kandidaten-Herkunfts-Pools (Vokabular SOURCE_POOL_*), aus
    # denen der Ticker beim postclose-Sammeln stammte — inkl. Multi-Membership
    # (day_gainers ∩ most_shorted etc.; beim Dedupe wird MERGED, nicht first-win).
    # Motiv (Exzellenz-Review): der day_gainers-Screener konditioniert Kandidaten
    # auf bereits erfolgte Bewegung (Universe-Bias); ohne Herkunfts-Feld kann
    # keine Auswertung Pool-Effekte je trennen. REINE DESKRIPTIVE Entry-Zeit-
    # Provenienz, KEIN Score-/Filter-/Ranking-/Push-/Anzeige-Effekt → nur
    # OBSERVED, KEIN MUSS/LAG-Check (LEGITIM leer [] falls ein Ticker ohne
    # getaggten Collector einläuft; Alt-Records vor diesem PR haben den Key gar
    # nicht → reader-tolerant). Look-Ahead unkritisch (Entry-Zeit-Fakt, kein
    # Outcome) — Konvention dennoch EINGEFROREN: von KEINEM Score-/Filter-Pfad
    # gelesen (Grep-Test mock_test_source_pool.py). Sortiert = deterministisch
    # (stabile Golden/Diffs). Isolierter Rückweg: scripts/purge_source_pool.py.
    # Schema bleibt v4 (additiv).
    "source_pools",
    # ssr (28.07.2026, VORWÄRTS-ERHEBUNG, forward-only): Rule-201-Short-Sale-
    # Restriction-Status am Entry-Tag T aus dem Cboe-Jahres-Kumulativ, EINMAL
    # zum Entry eingefroren. Wrapper {collected, reason, source, restricted_t,
    # triggered_today, carry_over, trigger_date, trigger_time_et, end_date,
    # rescinded_date, fetched_at, source_latest_trigger}. None wenn
    # SSR_RESTRICTION_ENABLED=False ODER Ticker nicht in der Sammel-Liste (Re-Run-Dedup) →
    # reader-tolerant; Zustandsfelder None bei Fetch-Fail (= unbekannt, ≠ False).
    # REINE Analyse-/Outcome-Persistenz, KEIN Score-/Filter-/Ranking-/Push-/
    # Anzeige-Effekt → nur OBSERVED, KEIN MUSS/LAG (LEGITIM leer: die meisten
    # Ticker sind nie short-restricted). Look-Ahead-Konvention EINGEFROREN
    # (analog material_8k / entry_past_return_5d #402): von KEINEM Score-/
    # Filter-Pfad gelesen (Grep-Test mock_test_ssr.py). Isolierter Rückweg:
    # scripts/purge_ssr_restriction.py. Schema bleibt v4 (additiv).
    "ssr_restriction",
    # Netto-Renditefelder (12.09.2026, Ausführungskosten-Haircut): parallele
    # "_net"-Geschwisterfelder zu return_3d/5d/10d und max_gain_pct, reduziert
    # um HAIRCUT_ROUND_TRIP_PCT (konservative Literaturschätzung, siehe dort).
    # REINE Zusatz-Persistenz, KEIN Score-/Filter-/Push-Effekt, existierende
    # Brutto-Felder unverändert → nur OBSERVED, KEIN MUSS/LAG (dieselbe
    # 0.0/None-Reifegrad-Problematik wie ihre Brutto-Geschwister — kein
    # sinnvoller min_n/lag-Check auf einer reinen Transformation). LEGITIM
    # None solange das Brutto-Geschwisterfeld selbst None/nicht gereift ist.
    # Schema bleibt v4 (additiv). Ob/wie diese Felder in bestehende oder
    # künftige Vorabregistrierungen (§4 Exit-B.1, H5) einfließen, ist NICHT
    # Teil dieser Änderung — bleibt eine offene Entscheidung.
    "return_3d_net", "return_5d_net", "return_10d_net", "max_gain_pct_net",
    # SPY-Benchmark-Geschwisterfelder (18.09.2026): return_Nd_vs_spy =
    # return_Nd (BRUTTO) minus die SPY-Rendite über dasselbe Entry-Datum-
    # Fenster. Strukturell identisch zu return_Nd_net oben — eine reine
    # Transformation/Differenz des Brutto-Feldes, kein eigenständiges
    # Primärfeld → nur OBSERVED, KEIN MUSS/LAG (dieselbe Begründung wie bei
    # den _net-Feldern: kein sinnvoller min_n/lag-Check auf einer reinen
    # Transformation). LEGITIM None solange return_Nd selbst None ist ODER
    # der separate SPY-Fetch/die SPY-Datumssuche fehlschlägt. Bewusst gegen
    # den BRUTTO-Wert (return_Nd), nicht gegen return_Nd_net gerechnet.
    # Kein Backfill bestehender Alt-Records — wird nur berechnet, wenn
    # return_Nd in DERSELBEN update_backtest_returns()-Iteration frisch
    # gesetzt wird (analog entry_past_return_5d-Präzedenz: Backfill wäre
    # ein separater Stufe-B-PR). Schema bleibt v4 (additiv). Fließt NICHT
    # automatisch in bestehende Vorabregistrierungen (§4 Exit-B.1, H5) ein.
    "return_3d_vs_spy", "return_5d_vs_spy", "return_10d_vs_spy",
    # KI-Score-Coverage-Fix (11.10.2026): Berechnungs-Zeitstempel (UTC-ISO)
    # des frisch im selben postclose-Lauf berechneten ki_signal_score (siehe
    # FRESH_KI_SIGNAL_* oben + generate_report._compute_fresh_ki_signals_
    # for_backtest). LEGITIM None auf alten Records (vor diesem Fix) UND
    # auf allen premarket-Records (Fix läuft nur im postclose-Append-Pfad)
    # → nur OBSERVED, KEIN MUSS/LAG. Schema bleibt v4 (additiv). Reine
    # Analyse-/Diagnose-Persistenz, KEIN Score-/Filter-/Push-Effekt —
    # dient künftig als Populations-Marker: Records MIT ki_signal_ts sind
    # die Population für einen späteren KI-Freeze, Records ohne bleiben
    # explorativ (siehe SESSION_HANDOVER.md).
    "ki_signal_ts",
    # KI-Schatten v2 (Variante 0, Easy-Entscheid 06.12./14.12.2026, Weg A):
    # stilles Vergleichsfeld nur aus dem frischen Postclose-Pfad. v1_agent =
    # v1 aus demselben Lauf (Stichwort-Weg), v2 = Haiku-Zahl (auch aus
    # abgeschnittener Antwort) + Form-425-Korrektur. LEGITIM None (premarket,
    # alte Records, Haiku-Ausfall) → nur OBSERVED. NIEMALS Score-/Boost-/
    # Auswahl-/Anzeige-/Push-Leser. Schema bleibt v4 (additiv).
    "ki_signal_score_v1_agent", "ki_signal_score_v2",
    "ki_v2_quelle", "ki_v2_grund",
    # Gewinn-Felder (Easy-Entscheid 14.11.2026, forward-only, additiv): die
    # Gewinn-Überraschung so, wie sie zum Laufzeitpunkt vorliegt (+ Quelle,
    # Quartalsende, Abrufzeit, letztes 8-K Item 2.02) und ein zweites 8-K-
    # Fenster mit 14 Kalendertagen. LEGITIM leer (Wrapper mit collected=False /
    # None) → nur OBSERVED, KEIN MUSS/LAG. Kein Score-/Filter-/Push-Effekt,
    # NIEMALS als Score-Feature lesen. Schema bleibt v4 (additiv).
    "earnings_surprise_pit", "material_8k_events_14d",
    # Datenprüfung Aktienbasis / Short Float (Easy-Entscheid 17.11.2026, PR C,
    # forward-only, additiv): Rohwerte (Marktkap, Float, Aktienzahl, FINRA-
    # Bestand + Stichtag, FINRA-Short-Float) und zwei Kennzeichen. LEGITIM
    # „nicht_pruefbar“ → nur OBSERVED. Kein Score-/Filter-/Push-Effekt.
    "aktienbasis_pruefung",
})

S10_WINDOW_SIZE          = 20    # Letzte N V4-Einträge für MUSS-Check
S10_MUSS_MIN_N           = 5     # Unter dieser Stichprobengröße → skip (zu früh)
S10_LAG_MIN_AGED_N       = 10    # Unter dieser Stichprobengröße → skip

