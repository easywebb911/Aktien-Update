"""Health-Check Daily Digest (Phase 3).

Liest die letzten 24 h aus ``health_check_log.jsonl`` und
``provider_health.jsonl``, aggregiert State-Fails + Provider-Fails
(mit Konsekutiv-Counter für Tier-2/3), sendet **einen** ntfy-Push
pro Tag und persistiert die Konsekutiv-Counter in
``health_check_digest_state.json``.

Drei Push-Klassen:
  - „✅ Health-Check OK"             (default-priority) bei 0 Fails
  - „⚠️ Health-Check-Digest"          (high) bei ≥ 1 crit oder ≥ 3 warn
  - „📭 Health-Check ohne Daten"     (high) bei leeren JSONL-Files

Trigger: GitHub-Actions Cron ``13 8 * * *`` (analog ki_agent xx:17,
gegen GitHub-Actions-Last-Peak abgesichert).

Spec: ``docs/health_check_spec.md`` Sektion „Daily-Digest-Format".
Architektur-Anker: CLAUDE.md „Health-Check (Phase 3)".
"""
from __future__ import annotations

import json
import logging
import os
import pathlib
import sys
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
BLOCK1_ROOT = ROOT  # Repo-Wurzel für die Block-1-Prüfung (Tests patchen das)
# scripts/ selbst zusätzlich voranstellen (22.10.2026) — ``freeze_eval``
# (scripts/freeze_eval.py) wird lazy innerhalb von main() importiert; beim
# Laden dieses Moduls über ``importlib.util.spec_from_file_location``
# (Test-Harness-Muster, siehe scripts/mock_test_digest.py) fügt Python NICHT
# automatisch das eigene Skript-Verzeichnis zu sys.path hinzu (anders als
# beim direkten ``python scripts/health_check_digest.py``-Aufruf) — ohne
# diese Zeile würde der Test-Import scheitern.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import health_check as hc           # noqa: E402
from handover_block1 import digest_line as handover_block1_digest_line  # noqa: E402
from config import (                # noqa: E402
    HEALTH_CHECK_PROVIDER_TIER,
    NTFY_ENABLED,
    NTFY_TOPIC,
    EVAL_AUTORUN_ENABLED,
    EVAL_AUTORUN_PAUSE_REASON,
    SETUP_EDGE_FREEZE_N_TARGET,
    KI_SCORE_FREEZE_N_TARGET,
    EVAL_RESULTS_FILE,
)

try:
    import requests
except ImportError:
    requests = None   # type: ignore  # lokale Mock-Tests benötigen requests nicht

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("health_check_digest")

DIGEST_STATE_FILE = ROOT / "health_check_digest_state.json"
# options_intraday stillgelegt 16.12.2026 (feste Digest-Zeile, Mess-Warnung aus).
OPTIONS_INTRADAY_STILLGELEGT_LINE = "🧾 Optionen Handelszeit: stillgelegt 16.12.2026 (Wiedervorlage erledigt)"
_OI_MESS_WARN_PREFIX = "🟡 Optionen Handelszeit:"
# Vollständige Digests (17.11.2026), eine Datei je Tag, nie gelöscht.
ARCHIVE_DIR = ROOT / hc.DIGEST_ARCHIVE_DIR
# Outbox zwischen Phase prepare und send (nicht im Repo).
DEFAULT_OUTBOX = pathlib.Path(os.environ.get("RUNNER_TEMP") or "/tmp") / "health_check_digest_outbox.json"
DIGEST_WINDOW_HOURS = 24

# Position-ohne-Watchlist-Wächter (31.10.2026): eigene Modul-Attribute statt
# inline ``ROOT / "..."`` im Call, damit Tests sie per
# ``mock.patch.object(dg, "...", tmp_path)`` umlenken können — exakt das
# Pattern von ``DIGEST_STATE_FILE`` oben.
APP_DATA_FILE_FOR_WATCHDOG = ROOT / "app_data.json"
WATCHLIST_PERSONAL_FILE_FOR_WATCHDOG = ROOT / hc.WATCHLIST_PERSONAL_FILE_FOR_WATCHDOG
POSITION_WATCHLIST_STATE_FILE = ROOT / hc.POSITION_WATCHLIST_STATE_FILE


# ── State-Datei (Konsekutiv-Counter + Mehrfach-Trigger-Schutz) ─────────────


def _load_digest_state() -> dict:
    """Lädt ``health_check_digest_state.json``. Fail-soft: bei Fehler
    oder fehlender Datei → leeres Default-Dict. Datei wird vom Digest-
    Workflow allein verwaltet (keine Schreibe-Conflicts mit ki_agent
    oder Daily-Run)."""
    if not DIGEST_STATE_FILE.exists():
        return {
            "consecutive_failures": {},
            "last_seen":             {},
            "last_digest_sent":      None,
            "last_successful_run":   None,
        }
    try:
        return json.loads(DIGEST_STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        log.warning("digest-state lese-fail (start mit leerem state): %s", exc)
        return {
            "consecutive_failures": {},
            "last_seen":             {},
            "last_digest_sent":      None,
            "last_successful_run":   None,
        }


def _save_digest_state(state: dict) -> bool:
    """Schreibt State atomar (tmp + os.replace). Fail-soft."""
    tmp = DIGEST_STATE_FILE.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n",
                       encoding="utf-8")
        os.replace(tmp, DIGEST_STATE_FILE)
        return True
    except OSError as exc:
        log.warning("digest-state schreibe-fail: %s", exc)
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass
        return False


# ── JSONL-Reader mit Fenster-Filter ────────────────────────────────────────


def _parse_ts(ts_str: str) -> datetime | None:
    """ISO-8601-Parser tolerant gegen Z-Suffix. None bei Fehler."""
    if not ts_str or not isinstance(ts_str, str):
        return None
    s = ts_str[:-1] + "+00:00" if ts_str.endswith("Z") else ts_str
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, TypeError):
        return None


def _load_jsonl_window(path: pathlib.Path,
                      cutoff: datetime) -> list[dict]:
    """Liest JSONL-File und gibt Einträge mit ``run_ts >= cutoff`` zurück.

    Kaputte Zeilen werden geskippt (log.warning) — keine Pipeline-
    Crashes wegen einer korrupten Zeile.
    """
    if not path.exists():
        return []
    out: list[dict] = []
    try:
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    log.warning("%s: kaputte Zeile übersprungen", path.name)
                    continue
                ts = _parse_ts(obj.get("run_ts", ""))
                if ts is None:
                    continue
                if ts >= cutoff:
                    out.append(obj)
    except OSError as exc:
        log.warning("%s: lese-fehler (skipped): %s", path.name, exc)
    return out


def _latest_run_ts(entries: list[dict]) -> str | None:
    """Letzten run_ts-String aus den entries (oder None)."""
    timestamps = [e.get("run_ts") for e in entries if e.get("run_ts")]
    return max(timestamps) if timestamps else None


# ── ntfy-Send (Mock-fähig) ────────────────────────────────────────────────


def _sens_results_path() -> pathlib.Path:
    """``eval_results_sensitivity.jsonl`` liegt immer NEBEN
    ``eval_results.jsonl`` (Produktion: Repo-Root; Tests: deren Temp-Ordner)."""
    import s4_sensitivity_eval as s4  # noqa: E402
    return pathlib.Path(ROOT / EVAL_RESULTS_FILE).with_name(s4.SENS_RESULTS_FILE)


def _exit_b1_with_sensitivity(trig: dict, now_ts) -> str:
    """§4 direkt nach der Hauptauswertung: Sensitivität rechnen, Ergebnis-
    zeilen in ``eval_results_sensitivity.jsonl`` anhängen und EINEN Push mit
    dem Gesamturteil senden. Scheitert irgendetwas daran, wird KEIN Ergebnis
    gemeldet, sondern die Zurückhalte-Zeile (Push + Digest). Returnt den Text
    für die Digest-Zeile."""
    import freeze_eval  # noqa: E402
    import s4_sensitivity_eval as s4  # noqa: E402
    try:
        res = hc._read_matured_export_rows(str(ROOT / hc.MATURED_EXPORT_FILE))
        rows = res[1] if res is not None else []
        gap_rows = s4._read_jsonl(ROOT / "hist_5d_gap_log.jsonl")
        main_verdicts = {tid: v for tid, (v, _r) in trig["verdicts"].items()}
        flat = s4.sensitivity_for_trigger(rows, main_verdicts, gap_rows=gap_rows, now=now_ts)
        freeze_eval._append_results(str(_sens_results_path()), flat)
        text = s4.combined_summary(flat)
    except Exception as exc:  # noqa: BLE001 — kein Ergebnis ohne Sensitivität
        log.warning("§4-Sensitivität fehlgeschlagen: %r", exc)
        try:
            _ntfy_send("Freeze-Auswertung: Exit-B.1 (§4)", s4.HOLD_BACK_LINE, "high", "warning")
        except Exception as _push_exc:  # pragma: no cover
            log.warning("§4-Zurückhalte-Push fehlgeschlagen: %r", _push_exc)
        return s4.HOLD_BACK_LINE
    try:
        _ntfy_send("Freeze-Auswertung: Exit-B.1 (§4)",
                   f"Auslöser n>=250 erreicht (Exit-B.1). Gesamturteil je Test: {text}. "
                   f"Details in {EVAL_RESULTS_FILE} und {s4.SENS_RESULTS_FILE}.",
                   "high", "science")
    except Exception as _push_exc:  # pragma: no cover
        log.warning("Eval-Autorun-Push fehlgeschlagen (exit_b1): %r", _push_exc)
    return text


def _ntfy_send(title: str, body: str, priority: str,
               tags: str | None) -> bool:
    """Sendet Push via ntfy.sh URL-Pattern (POST /{topic}). Fail-soft:
    Netzwerk-Fehler werden geloggt, kein Re-Raise.

    ``NTFY_TOPIC`` leer oder ``NTFY_ENABLED=False`` → no-op
    (graceful skip), Body wird geloggt für Diagnose.

    URL-Pattern-Adoption (17.05.2026): die JSON-API-Variante
    (``POST https://ntfy.sh/`` + ``json={"topic": ...}``) hat auf
    ntfy.sh nicht zuverlaessig gepusht — ``last_digest_sent`` blieb
    seit 15.05. trotz Workflow-Runs auf ``null``. Andere ntfy-Sender
    im Tool (``ki_agent._send_anomaly_ntfy``, ``_send_exit_p2_push``)
    nutzen das URL-Pattern und funktionieren zuverlaessig — analog
    adoptiert. Title MUSS ASCII-only sein (HTTP-Header-Limit per
    RFC 7230 latin-1); Emoji-Reste aus ``format_digest_body`` werden
    via ``.encode("ascii", "ignore")`` herausgefiltert. Body bleibt
    UTF-8 (laeuft als ``data=``-Body, kein Header).
    """
    if not NTFY_ENABLED or not NTFY_TOPIC:
        log.info("ntfy disabled — Body würde sein:\n%s", body)
        return False
    if requests is None:
        log.warning("requests-Modul fehlt — ntfy-Push übersprungen")
        return False
    # ASCII-clean title: HTTP-Header-Konstraints umgehen. Body bleibt UTF-8.
    title_ascii = title.encode("ascii", "ignore").decode("ascii").strip()
    if not title_ascii:
        title_ascii = "Health-Check"
    headers = {
        "Title":    title_ascii,
        "Priority": priority,
    }
    if tags:
        headers["Tags"] = tags
    try:
        resp = requests.post(
            f"https://ntfy.sh/{NTFY_TOPIC}",
            data=body.encode("utf-8"),
            headers=headers,
            timeout=10,
        )
        # Diagnose-Erweiterung (15.05.2026): HTTP-Status auch bei Success
        # loggen — beim ersten ausbleibenden Push konnten wir nicht
        # zwischen "Push gesendet, ntfy hat es geschluckt" und "Push
        # gefailed, return False" unterscheiden. INFO-Level damit in
        # Workflow-Logs sichtbar.
        if resp.status_code >= 400:
            log.warning("ntfy-Push HTTP %d (FAIL): %s",
                        resp.status_code, resp.text[:200])
            return False
        log.info("ntfy-Push HTTP %d (OK) — title=%r priority=%s",
                 resp.status_code, title_ascii, priority)
        return True
    except Exception as exc:
        # Diagnose-Erweiterung (15.05.2026): Exception-Type mit-loggen,
        # damit zwischen Timeout / ConnectionError / SSL-Fehler /
        # DNS-Fail unterschieden werden kann.
        log.warning("ntfy-Push Netzwerk-Fehler %s: %s",
                    type(exc).__name__, exc)
        return False


# ── Mehrfach-Trigger-Schutz ─────────────────────────────────────────────


# Digest-Tag (17.11.2026, Anstoß am Ende des Postclose-Laufs): der Tag beginnt
# um DIGEST_DAY_START_UTC_HOUR UTC statt um Mitternacht. Ein Postclose (Plan
# 21:37 UTC) endet je nach Verspätung vor ODER nach Mitternacht UTC — beide
# Fälle gehören zum Digest des Folgetags, damit der verspätete Rückfall-Lauf
# (08:47 UTC, real ~15–19 UTC) desselben Tags nicht ein zweites Mal sendet.
DIGEST_DAY_START_UTC_HOUR = 21


def digest_day(now_ts: datetime) -> str:
    """ISO-Datum des Digest-Tags: ab 21:00 UTC zählt schon der Folgetag."""
    return (now_ts + timedelta(hours=24 - DIGEST_DAY_START_UTC_HOUR)).strftime("%Y-%m-%d")


# Anstoß aus dem Daily-Run (workflow_dispatch-Inputs, über env): Status des
# Postclose-Laufs. Nur einfache Werte (GitHub job.status / Run-Nummer).
_UPSTREAM_STATUS_OK = frozenset({"success", "failure", "cancelled"})
# Tap-Weg zum Nachholen (Kurzplan B, PR 1, 01.12.2026): Workflow-Seite des Tageslaufs.
_NACHHOL_URL = ("https://github.com/easywebb911/Aktien-Update/actions/workflows/"
                "daily-squeeze-report.yml")


def upstream_fail(status: str | None, run_id: str | None) -> dict | None:
    """Synthetischer crit-Eintrag, wenn der anstoßende Postclose-Lauf NICHT
    erfolgreich war. ``None`` bei Erfolg, ohne Anstoß oder unbekanntem Wert."""
    st = str(status or "").strip().lower()
    rid = str(run_id or "").strip()
    if st not in _UPSTREAM_STATUS_OK or st == "success":
        return None
    if not rid.isdigit():
        rid = "?"
    wort = "fehlgeschlagen" if st == "failure" else "abgebrochen"
    return {"id": "POSTCLOSE", "severity": "crit", "count": 1,
            "detail": f"Postclose-Lauf {wort} (Run {rid}) — Digest per Anstoß gesendet. "
                      f"Nachholen ohne Datei-Arbeit: {_NACHHOL_URL} → Run workflow → run_phase "
                      f"postclose (bis 09:30 ET)"}


def _already_sent_today(state: dict, today_iso: str) -> bool:
    """True wenn der Digest heute bereits gesendet wurde. Verhindert
    doppelten Push bei ``workflow_dispatch`` am selben Tag."""
    return state.get("last_digest_sent") == today_iso


# ── Main ─────────────────────────────────────────────────────────────────


def main(*, now_ts: datetime | None = None,
         force: bool = False,
         dry_run: bool = False,
         phase: str = "all",
         outbox_path=None) -> int:
    """Returnt Exit-Code:
      0 = OK (Push gesendet / ntfy disabled / dry-run / skip)
      1 = ntfy-Send-Fail bei aktivem NTFY_TOPIC (16.05.2026 — macht
          GitHub-Actions-Run rot, Email-Notification an Easy).

    ``force=True`` umgeht den Mehrfach-Trigger-Schutz (für Debug).
    ``dry_run=True`` schreibt State nicht zurück und sendet keinen
    Push — nur Stdout-Print für lokale Tests.

    State-Datei wird IMMER vor dem Exit-Code-Return geschrieben
    (außer dry_run), damit Cooldown-Logik auch bei ntfy-Fail wirkt
    und der Workflow-Commit-Step (``if: always()``) den Stand
    persistieren kann.
    """
    now_ts = now_ts or datetime.now(timezone.utc)
    today_iso = digest_day(now_ts)
    cutoff = now_ts - timedelta(hours=DIGEST_WINDOW_HOURS)

    state = _load_digest_state()
    _up = upstream_fail(os.environ.get("UPSTREAM_STATUS"), os.environ.get("UPSTREAM_RUN"))
    if _already_sent_today(state, today_iso) and not force:
        if _up is not None:
            # Ein nicht erfolgreicher Postclose darf nie von der Tages-Sperre
            # verschluckt werden (Guardian #740) → trotzdem senden.
            log.info("Digest heute (%s) schon gesendet, aber Postclose nicht "
                     "erfolgreich — sende trotzdem.", today_iso)
        else:
            log.info("Digest heute (%s) bereits gesendet — skip.", today_iso)
            # Liveness (17.11.2026): wie im Normalpfad last_successful_run auf den
            # letzten Pipeline-Lauf aus den Logs (nicht auf „jetzt“ — S8 misst
            # weiter die Pipeline, Guardian #740). Sonst meldet S8 am Wochenende
            # (Freitag-Postclose-Digest Sa ~02 UTC, nächster Versand So ~15 UTC)
            # fälschlich „> 26 h“, obwohl ki_agent-Ticks laufen.
            if not dry_run:
                _skip_entries = _load_jsonl_window(ROOT / hc.LOG_FILE, cutoff)
                _skip_last = _latest_run_ts(_skip_entries)
                if _skip_entries and _skip_last:
                    state["last_successful_run"] = _skip_last
                    _save_digest_state(state)
            return 0

    state_entries = _load_jsonl_window(
        ROOT / hc.LOG_FILE, cutoff)
    prov_entries = _load_jsonl_window(
        ROOT / hc.LOG_FILE_PROVIDER, cutoff)

    state_fails = hc.aggregate_state_fails(state_entries)
    if _up is not None:
        state_fails = [_up] + list(state_fails)
    prov_fails  = hc.aggregate_provider_fails(
        prov_entries, state,
        tier_map=HEALTH_CHECK_PROVIDER_TIER,
        now_ts=now_ts,
    )

    n_runs = len(state_entries)
    last_run_iso = _latest_run_ts(state_entries) or _latest_run_ts(prov_entries)

    # §4-Re-Test-Zähler (fail-soft, backend-only): eine Zeile im Push-Body.
    # retest_counter_line ist bereits raise-frei; der try/except ist reine
    # Absicherung, damit der Digest durch diese Zeile unter KEINEN Umständen
    # scheitert (fällt sonst auf „keine Zeile" zurück).
    try:
        retest_line = hc.retest_counter_line(ROOT / hc.MATURED_EXPORT_FILE)
    except Exception as _rc_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("retest_counter_line unerwartet: %r", _rc_exc)
        retest_line = None

    # Setup-Edge/Conviction-Freeze-Zähler (fail-soft, backend-only, 11.10.2026):
    # eine Zeile "🧪 Freeze-Zähler" im Push-Body, analog zum §4-Zähler oben —
    # freeze_counter_line ist bereits raise-frei (eigener Außen-Guard); der
    # try/except ist reine Absicherung, damit der Digest durch diese Zeile
    # unter KEINEN Umständen scheitert.
    try:
        freeze_line = hc.freeze_counter_line(
            ROOT / hc.MATURED_EXPORT_FILE, ROOT / hc.BACKTEST_FILE)
    except Exception as _fz_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("freeze_counter_line unerwartet: %r", _fz_exc)
        freeze_line = None

    # Wahrheits-Abgleich (S16, 08.11.2026): eine Zeile aus dem letzten Lauf von
    # scripts/truth_check.py. Die S16-Wertung selbst läuft im Daily-Run
    # (health_check_log) und erscheint hier über state_fails. raise-frei;
    # try/except ist reine Absicherung.
    try:
        truth_check_line = hc.truth_check_digest_line(ROOT / hc._S16_DEFAULT_LOG)
    except Exception as _tc_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("truth_check_digest_line unerwartet: %r", _tc_exc)
        truth_check_line = None

    # inst_ownership_history-Liveness (fail-soft, backend-only): eine Zeile im
    # Body. Zeigt LIVENESS (läuft/noch-nie/kaputt), nicht Änderungen — 13F ist
    # quartalsweise. WICHTIG: der Sammler läuft NUR im Daily-Run, NICHT im
    # stündlichen ki_agent-Tick — deshalb die Frische gegen
    # latest_daily_run_ts (premarket/postclose) messen, NICHT gegen das
    # generische last_run_iso (das der stündliche ki_agent frisch hält und damit
    # einen toten Daily-Run maskieren würde). inst_ownership_liveness_line ist
    # raise-frei; try/except ist reine Absicherung, damit der Digest durch diese
    # Zeile NIE scheitert.
    try:
        # DEDIZIERTES weiteres Fenster: der 24h-``state_entries``-Cutoff könnte
        # den letzten Daily-Run (Wochenende/Montag-Morgen ≈ 82 h) NICHT sehen →
        # latest_daily_run_ts wäre dann None → Fehlalarm jeden Sonntag/Montag.
        # Deshalb den Daily-Run-Liveness-Anker gegen ein 96h-Fenster laden (>
        # der 90h-Schwelle, damit der Freitag-postclose am Montag noch sichtbar).
        _liveness_entries = _load_jsonl_window(
            ROOT / hc.LOG_FILE,
            now_ts - timedelta(hours=hc._INST_OWN_LOOKBACK_HOURS))
        _daily_run_iso = hc.latest_daily_run_ts(_liveness_entries)
        inst_own_line = hc.inst_ownership_liveness_line(
            ROOT / hc.INST_OWNERSHIP_HISTORY_FILE,
            last_run_iso=_daily_run_iso, now_ts=now_ts)
    except Exception as _io_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("inst_ownership_liveness_line unerwartet: %r", _io_exc)
        inst_own_line = None

    # options_oi-Liveness: KEIN Daily-Run-Fenster nötig — der Sammler läuft nur
    # postclose und die Frische kommt aus dem neuesten ``date`` in der Datei selbst
    # (postclose-aware). raise-frei; try/except ist reine Absicherung.
    try:
        options_oi_line = hc.options_oi_liveness_line(
            ROOT / hc.OPTIONS_OI_HISTORY_FILE, now_ts=now_ts)
    except Exception as _oi_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("options_oi_liveness_line unerwartet: %r", _oi_exc)
        options_oi_line = None

    # Kursverlauf ab Einstieg (outcome_path.jsonl, 12.11.2026): nur Zählungen.
    try:
        outcome_path_line = hc.outcome_path_liveness_line(
            ROOT / hc.OUTCOME_PATH_FILE, ROOT / hc.OUTCOME_PATH_STATE_FILE, now_ts=now_ts)
    except Exception as _op_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("outcome_path_liveness_line unerwartet: %r", _op_exc)
        outcome_path_line = None

    # Minutenkurse Tag 1 (minute_bars/, 13.11.2026): nur Zählungen.
    try:
        minute_bars_line = hc.minute_bars_liveness_line(
            ROOT / hc.MINUTE_BARS_DIR, ROOT / hc.MINUTE_BARS_STATE_FILE, now_ts=now_ts)
    except Exception as _mb_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("minute_bars_liveness_line unerwartet: %r", _mb_exc)
        minute_bars_line = None

    # Gewinn-Felder (14.11.2026): Abdeckungszeile, nur Zählungen.
    try:
        earnings_fields_line = hc.earnings_fields_digest_line(
            ROOT / hc.BACKTEST_FILE)
    except Exception as _ef_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("earnings_fields_digest_line unerwartet: %r", _ef_exc)
        earnings_fields_line = None

    # Halbzeilen-Anteil Kurs-Batch (nan_pct, Schritt 2 14.11.2026): Hinweis-
    # Zeile, kein Alarm. raise-frei; try/except ist reine Absicherung.
    try:
        halfrow_line = hc.batch_halfrow_line(prov_entries)
    except Exception as _hr_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("batch_halfrow_line unerwartet: %r", _hr_exc)
        halfrow_line = None
    try:
        unfillable_line = hc.unfillable_entries_line(ROOT / "vintage_guard_log.jsonl",
                                                     now_ts=now_ts)
    except Exception as _uf_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("unfillable_entries_line unerwartet: %r", _uf_exc)
        unfillable_line = None

    # options_chain_raw-Liveness (17.10.2026): analog options_oi, eigene Datei
    # (JSONL). raise-frei; try/except ist reine Absicherung.
    try:
        chain_raw_line = hc.options_chain_raw_liveness_line(
            ROOT / hc.OPTIONS_CHAIN_RAW_FILE, now_ts=now_ts)
    except Exception as _ocr_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("options_chain_raw_liveness_line unerwartet: %r", _ocr_exc)
        chain_raw_line = None

    # News-Coverage-Watchdog (21.10.2026): analog options_chain_raw, eigene
    # Datei (JSONL). raise-frei; try/except ist reine Absicherung.
    try:
        news_coverage_line = hc.news_coverage_liveness_line(
            ROOT / hc.NEWS_COVERAGE_LOG_FILE, now_ts=now_ts)
    except Exception as _ncov_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("news_coverage_liveness_line unerwartet: %r", _ncov_exc)
        news_coverage_line = None
    try:
        news_coverage_warn = hc.news_coverage_warn_line(
            ROOT / hc.NEWS_COVERAGE_LOG_FILE, now_ts=now_ts)
    except Exception as _ncovw_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("news_coverage_warn_line unerwartet: %r", _ncovw_exc)
        news_coverage_warn = None

    # Reddit-Aufmerksamkeits-Schattensammlung (ApeWisdom, 23.10.2026): eigene
    # Digest-Zeile analog news_coverage_line — rein deskriptiv, KEIN Score-/
    # Push-/Top-10-Bezug. raise-frei; try/except ist reine Absicherung.
    try:
        apewisdom_line = hc.apewisdom_attention_digest_line(
            ROOT / hc.APEWISDOM_ATTENTION_LOG_FILE, now_ts=now_ts)
    except Exception as _apew_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("apewisdom_attention_digest_line unerwartet: %r", _apew_exc)
        apewisdom_line = None

    # Generischer Daten-Abdeckungs-Wächter (21.10.2026): je Quelle eine
    # Liveness-Zeile + optionale Warnzeile, plus EINE Übersichtszeile.
    # raise-frei; try/except ist reine Absicherung.
    coverage_lines: list[str] = []
    coverage_warns: list[str] = []
    coverage_silent_empty_warns: list[str] = []
    # Bekannt tote Quellen (Wächter, Easy-Entscheid 23.10.2026): ℹ️-Zeile
    # statt Liveness + ⚠️, solange das open_item offen/beobachtet ist und
    # die Quelle keine Daten liefert. raise-frei (fail-soft → {}).
    try:
        _known_dead = hc.known_dead_coverage_quellen(
            ROOT / hc.OPEN_ITEMS_FILE, ROOT / hc.COVERAGE_LOG_FILE, now_ts=now_ts)
    except Exception as _kd_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("known_dead_coverage_quellen unerwartet: %r", _kd_exc)
        _known_dead = {}
    for _q in hc.COVERAGE_QUELLEN:
        if _q in _known_dead:
            coverage_lines.append(hc.coverage_known_dead_line(_q, _known_dead[_q]))
            continue
        try:
            _recovered = hc.coverage_recovered_line(
                _q, ROOT / hc.OPEN_ITEMS_FILE, ROOT / hc.COVERAGE_LOG_FILE,
                now_ts=now_ts)
            if _recovered:
                coverage_warns.append(_recovered)
        except Exception as _rec_exc:  # pragma: no cover — Helper ist raise-frei
            log.warning("coverage_recovered_line(%s) unerwartet: %r", _q, _rec_exc)
        try:
            coverage_lines.append(hc.coverage_liveness_line(
                _q, ROOT / hc.COVERAGE_LOG_FILE, now_ts=now_ts))
        except Exception as _cov_exc:  # pragma: no cover — Helper ist raise-frei
            log.warning("coverage_liveness_line(%s) unerwartet: %r", _q, _cov_exc)
        try:
            _warn = hc.coverage_warn_line(_q, ROOT / hc.COVERAGE_LOG_FILE, now_ts=now_ts)
            if _warn:
                coverage_warns.append(_warn)
        except Exception as _covw_exc:  # pragma: no cover — Helper ist raise-frei
            log.warning("coverage_warn_line(%s) unerwartet: %r", _q, _covw_exc)
        # Stiller-Leer-Ausfall (22.10.2026): misst n_mit_daten statt
        # n_erhalten — fängt Fälle, in denen der Call antwortet, aber
        # inhaltlich immer leer bleibt (das Karten-News-Muster, #593).
        try:
            _silent_warn = hc.coverage_silent_empty_warn_line(
                _q, ROOT / hc.COVERAGE_LOG_FILE, now_ts=now_ts)
            if _silent_warn:
                coverage_silent_empty_warns.append(_silent_warn)
        except Exception as _covs_exc:  # pragma: no cover — Helper ist raise-frei
            log.warning("coverage_silent_empty_warn_line(%s) unerwartet: %r", _q, _covs_exc)
    try:
        coverage_overview = hc.coverage_overview_line(
            ROOT / hc.COVERAGE_LOG_FILE, now_ts=now_ts,
            exclude=set(_known_dead))
    except Exception as _covo_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("coverage_overview_line unerwartet: %r", _covo_exc)
        coverage_overview = None

    # FTD-Liveness: Heartbeat-basiert (Sidecar-State), kein Daily-Run-Fenster nötig.
    try:
        ftd_line = hc.ftd_liveness_line(
            ROOT / hc.FTD_HISTORY_FILE, ROOT / hc.FTD_HISTORY_STATE_FILE, now_ts=now_ts)
    except Exception as _ftd_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("ftd_liveness_line unerwartet: %r", _ftd_exc)
        ftd_line = None

    # Reg-SHO-Liveness: heartbeat-basiert (Sidecar-State), analog FTD.
    try:
        reg_sho_line = hc.reg_sho_liveness_line(
            ROOT / hc.REG_SHO_HISTORY_FILE, ROOT / hc.REG_SHO_HISTORY_STATE_FILE,
            now_ts=now_ts)
    except Exception as _rs_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("reg_sho_liveness_line unerwartet: %r", _rs_exc)
        reg_sho_line = None

    # Fällige Wiedervorlagen (22.10.2026, TÄGLICH — kein Montag-Gate wie der
    # Wochenblock unten): liest ``faellig_am`` aus open_items.json. raise-frei;
    # try/except ist reine Absicherung.
    try:
        due_items_lines_ = hc.due_items_lines(now_ts, path=ROOT / hc.OPEN_ITEMS_FILE)
    except Exception as _due_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("due_items_lines unerwartet: %r", _due_exc)
        due_items_lines_ = []

    # Freeze-Auswertungs-Autorun (Erratum 22.10.2026, scripts/freeze_eval.py):
    # EINMALIGER automatischer Auslöser für die Setup-Edge/Conviction- und
    # KI-Score-Edge-Test-Freezes, sobald n>=250 erreicht ist. Master-Switch
    # ``EVAL_AUTORUN_ENABLED`` (Default False) — bei False bleiben nur die
    # Vor-Auslöser-Zähler-Zeilen aktiv (reine Zählung, kein Auswertungs-
    # Versuch, kein eval_results.jsonl-Write). try/except ist DOPPELTE
    # Absicherung zusätzlich zu den fail-soft-Bausteinen in freeze_eval.py
    # selbst (BAU-Vorgabe: Fehler im Skript -> Digest-Warnung, kein
    # Ergebnis-Eintrag, Report unberührt).
    eval_lines: list[str] = []
    try:
        setup_pop = hc._count_setup_edge_freeze_population(ROOT / hc.MATURED_EXPORT_FILE)
        setup_rate = hc._freeze_rate_last_14d(ROOT / hc.MATURED_EXPORT_FILE, now=now_ts)
        ki_pop = hc._count_ki_score_freeze_population(ROOT / hc.MATURED_EXPORT_FILE)
        ki_rate = hc._ki_score_freeze_rate_last_14d(ROOT / hc.MATURED_EXPORT_FILE, now=now_ts)
        # Exit-B.1 (§4): datumsfrei, kein eigener Rate-Helper nötig — der
        # tägliche §4-Zähler (retest_counter_line) zeigt die Rate bereits
        # separat im Digest.
        exit_b1_pop = hc.retest_counter_value(ROOT / hc.MATURED_EXPORT_FILE)

        setup_verdict_text = None
        ki_verdict_text = None
        exit_b1_verdict_text = None

        if EVAL_AUTORUN_ENABLED:
            import freeze_eval  # noqa: E402  (lazy — nur wenn Autorun aktiv)
            eval_out = freeze_eval.run_due_evaluations(
                export_path=ROOT / hc.MATURED_EXPORT_FILE,
                results_path=ROOT / EVAL_RESULTS_FILE,
                now=now_ts,
            )
            for trig in eval_out["just_triggered"]:
                if trig["family"] == "exit_b1":
                    # §4: Sensitivität im SELBEN Lauf direkt nach der
                    # Hauptauswertung (Easy-Entscheid 03.11.2026). Gemeldet
                    # wird NUR das Gesamturteil + beide Einzel-Verdikte; scheitert
                    # die Sensitivität, wird kein Ergebnis gemeldet.
                    exit_b1_verdict_text = _exit_b1_with_sensitivity(trig, now_ts)
                    continue
                summary = "; ".join(
                    f"{tid}: {verdict}" for tid, (verdict, _reason) in trig["verdicts"].items())
                push_body = (
                    f"Auslöser n>=250 erreicht ({trig['label']}). Verdikt je Test: "
                    f"{summary}. Details in {EVAL_RESULTS_FILE}.")
                try:
                    _ntfy_send(f"Freeze-Auswertung: {trig['label']}", push_body,
                              "high", "science")
                except Exception as _push_exc:  # pragma: no cover
                    log.warning("Eval-Autorun-Push fehlgeschlagen (%s): %r",
                               trig["family"], _push_exc)
                if trig["family"] == "setup_edge_conviction":
                    setup_verdict_text = summary
                elif trig["family"] == "ki_score":
                    ki_verdict_text = summary
                elif trig["family"] == "exit_b1":
                    exit_b1_verdict_text = summary
            # Status nach einem evtl. gerade erfolgten Trigger neu lesen
            # (verdict_text gewinnt gegen die Vor-Auslöser-Zahlen).
            if eval_out["setup_edge_locked"] and setup_verdict_text is None:
                # Bereits in einem früheren Lauf ausgewertet — Verdikt aus
                # eval_results.jsonl für die Zeile nachladen.
                setup_verdict_text = freeze_eval.summarize_existing_verdict(
                    ROOT / EVAL_RESULTS_FILE,
                    {"setup_edge_a", "setup_edge_b", "setup_edge_conviction_c"})
            if eval_out["ki_score_locked"] and ki_verdict_text is None:
                ki_verdict_text = freeze_eval.summarize_existing_verdict(
                    ROOT / EVAL_RESULTS_FILE, {"ki_score_a", "ki_score_b"})
            if eval_out["exit_b1_locked"] and exit_b1_verdict_text is None:
                # Früherer Lauf: NUR das gespeicherte Gesamturteil zeigen, nie
                # das Hauptergebnis allein. Fehlt es → Zurückhalte-Zeile.
                import s4_sensitivity_eval as s4  # noqa: E402
                exit_b1_verdict_text = (
                    s4.summarize_existing_combined(_sens_results_path())
                    or s4.HOLD_BACK_LINE)

        eval_lines.append(hc.eval_status_line(
            "Setup-Edge/Conviction", setup_pop, SETUP_EDGE_FREEZE_N_TARGET,
            setup_rate, verdict_text=setup_verdict_text))
        eval_lines.append(hc.eval_status_line(
            "KI-Score", ki_pop, KI_SCORE_FREEZE_N_TARGET, ki_rate,
            verdict_text=ki_verdict_text))
        if exit_b1_verdict_text and exit_b1_verdict_text.startswith("⚠"):
            eval_lines.append(exit_b1_verdict_text)
        else:
            eval_lines.append(hc.eval_status_line(
                "Exit-B.1 (§4)", exit_b1_pop, hc._RETEST_N_TARGET, None,
                verdict_text=exit_b1_verdict_text))
    except Exception as _eval_exc:  # pragma: no cover — äußerster Fail-Soft-Guard
        log.warning("Freeze-Eval-Autorun unerwartet: %r", _eval_exc)
        eval_lines = []
    # Paper C Replikation (Easy-Entscheid 11.12.2026): automatischer, einmaliger
    # Lauf beim Erreichen des Auslösers (n ≥ 300 nach Block Punkt 2–3), sonst nur
    # die Zählzeile. Gleicher Schalter wie freeze_eval; im dry_run nie auswerten.
    # Eigener Fail-soft-Guard (digest_hook ist raise-frei).
    try:
        import paper_c_replikation_eval as pcr  # noqa: E402  (lazy, scripts/ im sys.path)
        eval_lines.append(pcr.digest_hook(
            ROOT, auswerten=bool(EVAL_AUTORUN_ENABLED) and not dry_run, now=now_ts, log=log))
    except Exception as _pcr_exc:  # pragma: no cover — äußerster Fail-Soft-Guard
        log.warning("Paper-C-Replikation-Zeile unerwartet: %r", _pcr_exc)
    # Paper C handelbar (PR B, Frist 15.01.2027): erst nach der Replikations-
    # Zeile UND n ≥ 500; genau ein Lauf (Sperre eval_results). Danach Stufe 2
    # der Hypothesen-Runde (erst nach Paper C handelbar). Reihenfolge fest:
    # Replikation → handelbar → Stufe 2. Je eigener Fail-soft-Guard.
    try:
        import paper_c_handelbar_eval as pch  # noqa: E402
        eval_lines.append(pch.digest_hook(
            ROOT, auswerten=bool(EVAL_AUTORUN_ENABLED) and not dry_run, now=now_ts, log=log))
    except Exception as _pch_exc:  # pragma: no cover
        log.warning("Paper-C-handelbar-Zeile unerwartet: %r", _pch_exc)
    try:
        import hypothesen_nov26_eval as hyn  # noqa: E402
        eval_lines.append(hyn.digest_hook_s2(
            ROOT, auswerten=bool(EVAL_AUTORUN_ENABLED) and not dry_run, now=now_ts, log=log))
    except Exception as _hy2_exc:  # pragma: no cover
        log.warning("Hypothesen-Stufe-2-Zeile unerwartet: %r", _hy2_exc)
    # Zähler für die Push-Kurzfassung (17.11.2026) — None, falls die Zeile
    # unten scheitert.
    suw_line = treffer_line = ab_line = None
    # SUW-Freeze-Zähler (15.11.2026, Block „VORABREGISTRIERUNG — SUW“): reine
    # Zählung der Einstiegstage ≥ 24.10.2026 mit endgültigem Schluss Tag 10
    # (liest nur date/grund aus outcome_path.jsonl, keine Rendite). Kein
    # Auto-Lauf — die Auswertung startet Easy von Hand (suw_eval.yml, test).
    # Eigener Fail-soft-Guard, unabhängig von den Zeilen oben.
    try:
        import suw_eval  # noqa: E402  (lazy, scripts/ liegt im sys.path)
        suw_n = suw_eval.count_trigger_days(ROOT / hc.OUTCOME_PATH_FILE, "test")
        suw_rows = [r for r in suw_eval._read_result_rows(ROOT / EVAL_RESULTS_FILE)
                    if r.get("family") == suw_eval.FAMILY]
        suw_verdict = ("; ".join(f"{r.get('test_id')}: {r.get('verdict')}" for r in suw_rows)
                       if suw_rows else None)
        suw_line = hc.eval_status_line(
            "SUW (Einstiegstage)", (suw_n, 0), suw_eval.TRIGGER_DAYS, None,
            verdict_text=suw_verdict)
        eval_lines.append(suw_line)
    except Exception as _suw_exc:  # pragma: no cover — äußerster Fail-Soft-Guard
        log.warning("SUW-Zähler unerwartet: %r", _suw_exc)
    # Treffer-Score-Abdeckung (SUW-Schatten-Wert, 15.11.2026): „x/10 mit Wert“
    # aus dem letzten Postclose in suw_daily.jsonl. Reine Anzeige, fail-soft.
    try:
        import treffer_score  # noqa: E402  (Repo-Root liegt im sys.path)
        treffer_line = treffer_score.digest_line(ROOT / treffer_score.DAILY_FILE)
        eval_lines.append(treffer_line)
    except Exception as _ts_exc:  # pragma: no cover — äußerster Fail-Soft-Guard
        log.warning("Treffer-Score-Digest unerwartet: %r", _ts_exc)
    _oi_warn: list = []
    # Options-Sammlung in der Handelszeit: STILLGELEGT 16.12.2026 (Easy-
    # Entscheid, Spanne Median ~50 %). Statt „Kette x/10 · ATM-Paar y/x“ eine
    # feste Zeile; die Warnung „seit N Handelstagen keine Messung“ entfällt
    # (wäre ab jetzt ein Dauer-Fehlalarm). Die übrige Warnung aus
    # options_intraday.warn_lines (Liste verkürzter Handelstage) bleibt.
    eval_lines.append(OPTIONS_INTRADAY_STILLGELEGT_LINE)
    try:
        import options_intraday  # noqa: E402  (Repo-Root liegt im sys.path)
        _oi_warn = [w for w in options_intraday.warn_lines(ROOT / options_intraday.STATE_FILE, now_ts)
                    if not w.startswith(_OI_MESS_WARN_PREFIX)]
    except Exception as _oi_exc:  # pragma: no cover — äußerster Fail-Soft-Guard
        log.warning("Options-Handelszeit-Digest unerwartet: %r", _oi_exc)
    _ab_warn = None
    # Datenprüfung Short Float (PR C, 17.11.2026): „x von 10 auffällig“ mit
    # Tickern aus dem jüngsten Postclose (backtest_history.json). Hinweis-
    # Charakter (warn), zählt NICHT in die Digest-Klasse. Fail-soft.
    try:
        import aktienbasis_check  # noqa: E402  (Repo-Root liegt im sys.path)
        ab_line = aktienbasis_check.digest_line(ROOT / hc.BACKTEST_FILE)
        eval_lines.append(ab_line)
        # Totalausfall (alle Einträge des Tages nicht prüfbar) als Warnzeile
        # (22.11.2026) — erscheint in den Alarmzeilen der Kurzfassung.
        _ab_warn = aktienbasis_check.warn_line(ROOT / hc.BACKTEST_FILE)
    except Exception as _ab_exc:  # pragma: no cover — äußerster Fail-Soft-Guard
        log.warning("Datenprüfung-Short-Float-Digest unerwartet: %r", _ab_exc)
    # Verwässerung (22.11.2026, Sammlung): „X von N mit 424B5 · Y mit 424B ·
    # Z unbekannt (Gründe)“ aus dem jüngsten Postclose; alle unbekannt →
    # Warnzeile in den Alarmzeilen. Reine Zählung, fail-soft.
    _vw_warn = None
    try:
        import verwaesserung  # noqa: E402  (Repo-Root liegt im sys.path)
        eval_lines.append(verwaesserung.digest_line(ROOT / hc.BACKTEST_FILE))
        _vw_warn = verwaesserung.warn_line(ROOT / hc.BACKTEST_FILE)
    except Exception as _vw_exc:  # pragma: no cover — äußerster Fail-Soft-Guard
        log.warning("Verwässerung-Digest unerwartet: %r", _vw_exc)
    # KI-Schatten v2 (Easy-Entscheid 14.12.2026): „x/n aus Haiku“ des letzten
    # Postclose-Abends; liest NUR ki_v2_quelle/ki_v2_grund (§7·0b). 🟡/🔴 auch
    # als Alarmzeile, „kein Postclose-Eintrag“ nur als Hinweis. Raise-frei.
    _kis_warn = None
    try:
        import ki_schatten_digest  # noqa: E402  (lazy, scripts/ im sys.path)
        _kis_line, _kis_warn = ki_schatten_digest.lines(ROOT / hc.BACKTEST_FILE, now_ts)
        eval_lines.append(_kis_line)
    except Exception as _kis_exc:  # pragma: no cover — äußerster Fail-Soft-Guard
        log.warning("KI-Schatten-v2-Digest unerwartet: %r", _kis_exc)
    # Externer Auslöser (Cloudflare-Worker → nachhol_waechter.yml, 04.12.2026):
    # „letzter extern ausgelöster Wächter-Lauf vor X h“, rot ab 26 h (Alarmzeile).
    # Liest die Lauf-Liste per gh api — nur im Digest-Workflow
    # (EXTERN_AUSLOESER_CHECK=1), damit Tests ohne Netz laufen. Raise-frei.
    _ext_warn = None
    if os.environ.get("EXTERN_AUSLOESER_CHECK") == "1":
        try:
            import extern_ausloeser  # noqa: E402  (Repo-Root liegt im sys.path)
            _ext_line, _ext_warn = extern_ausloeser.lines(now_ts)
            eval_lines.append(_ext_line)
        except Exception as _ext_exc:  # pragma: no cover — äußerster Fail-Soft-Guard
            log.warning("Externer-Auslöser-Digest unerwartet: %r", _ext_exc)
    # Pool-Schatten (22.11.2026): „läuft · letzter Tag · Zeilen · Kandidaten je
    # Tag (Median)“ über alle Monatsdateien. Reine Zählung, fail-soft.
    _pool_warn = None
    pool_line = None
    try:
        import pool_schatten  # noqa: E402  (Repo-Root liegt im sys.path)
        pool_line = pool_schatten.digest_line(ROOT)
        eval_lines.append(pool_line)
        _pool_warn = pool_schatten.warn_line(ROOT, ROOT / hc.BACKTEST_FILE)
    except Exception as _ps_exc:  # pragma: no cover — äußerster Fail-Soft-Guard
        log.warning("Pool-Schatten-Digest unerwartet: %r", _ps_exc)
    # Sucher-Schatten 1 (06.12.2026): „läuft · letzter Tag · Zeilen · davon nicht
    # im Yahoo-Kreis“; 🔴 ohne Zeile an 3 Postclose-Tagen. Reine Zählung, fail-soft.
    _ss_warn = None
    try:
        import sucher_schatten  # noqa: E402  (Repo-Root liegt im sys.path)
        eval_lines.append(sucher_schatten.digest_line(ROOT))
        _ss_warn = sucher_schatten.warn_line(ROOT, ROOT / hc.BACKTEST_FILE)
    except Exception as _ss_exc:  # pragma: no cover — äußerster Fail-Soft-Guard
        log.warning("Sucher-Schatten-Digest unerwartet: %r", _ss_exc)
    # ApeWisdom-Schatten (Easy-Entscheid 17.11.2026, open_item
    # apewisdom-abdeckung): Zähler bis zur Wiedervorlage bei 500 Einstiegen
    # mit Abdeckungs-Angabe. Nur Zählung, fail-soft.
    # Haiku-Sichtbarkeit (22.11.2026, Vorschlag A): Parse-Fehler je Lauf aus
    # provider_health „ki_sentiment“. Rein beobachtend, kein Alarm.
    eval_lines.append(hc.ki_sentiment_digest_line(prov_entries))
    ape_counter_line = hc.apewisdom_shadow_counter_line(
        ROOT / hc.APEWISDOM_ATTENTION_LOG_FILE, ROOT / hc.BACKTEST_FILE)
    eval_lines.append(ape_counter_line)
    # Pause sichtbar machen (02.11.2026): bei abgeschaltetem Auto-Lauf steht
    # täglich eine eigene Zeile im Digest — AUSSERHALB des try, damit sie
    # auch dann erscheint, wenn die Zähler-Zeilen scheitern. Reine Anzeige,
    # löst nichts aus.
    if not EVAL_AUTORUN_ENABLED:
        eval_lines.insert(0, f"⏸ Freeze-Auto-Lauf pausiert "
                             f"(Grund: {EVAL_AUTORUN_PAUSE_REASON or 'nicht angegeben'})")

    # Wöchentlicher Zusammenfassungs-Block (25.09.2026, nur Montag): reine
    # Funktion, ``state`` wird NICHT direkt mutiert — die Updates werden erst
    # unten (kurz vor _save_digest_state) gemerged, damit sie im selben
    # atomaren Write landen wie alles andere (kein zweiter State-Write, keine
    # eigene Retry-/Commit-Logik). weekly_state_updates ist {} an jedem
    # Nicht-Montag (State bleibt unangetastet).
    try:
        weekly_lines, weekly_state_updates = hc.weekly_summary_lines(
            now_ts, state,
            open_items_path=ROOT / hc.OPEN_ITEMS_FILE,
            matured_export_path=ROOT / hc.MATURED_EXPORT_FILE,
        )
    except Exception as _wk_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("weekly_summary_lines unerwartet: %r", _wk_exc)
        weekly_lines, weekly_state_updates = [], {}

    # Position-ohne-Watchlist-Wächter (31.10.2026, backend-only, fail-soft):
    # gleicht app_data.json["positions"] gegen watchlist_personal.json ab,
    # meldet Positionen seit > 1 Handelstag ohne Watchlist-Eintrag.
    # position_watchlist_watchdog_lines ist bereits raise-frei (eigener
    # Außen-Guard); der try/except ist reine Absicherung.
    try:
        watchdog_lines = hc.position_watchlist_watchdog_lines(
            now_ts,
            app_data_path=str(APP_DATA_FILE_FOR_WATCHDOG),
            watchlist_path=str(WATCHLIST_PERSONAL_FILE_FOR_WATCHDOG),
            state_path=str(POSITION_WATCHLIST_STATE_FILE),
            write_state=not dry_run,
        )
    except Exception as _wd_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("position_watchlist_watchdog_lines unerwartet: %r", _wd_exc)
        watchdog_lines = []

    # Block 1 hängt nach (17.11.2026, Easy-Entscheid): passt der vom Bot
    # erzeugte Bereich in SESSION_HANDOVER.md nicht zu handover_eintraege/,
    # steht eine Warnzeile im Digest (auch im OK-Digest und in der
    # Push-Kurzfassung). Raise-frei.
    try:
        _block1_warn = handover_block1_digest_line(BLOCK1_ROOT)
    except Exception as _b1_exc:  # pragma: no cover — Helper ist raise-frei
        log.warning("handover_block1_digest_line unerwartet: %r", _b1_exc)
        _block1_warn = None
    if _block1_warn:
        watchdog_lines = list(watchdog_lines or []) + [_block1_warn]
    # Pool-Schatten leer an einem Postclose-Tag → Warnzeile (wie Block 1).
    if _pool_warn:
        watchdog_lines = list(watchdog_lines or []) + [_pool_warn]
    # Sucher-Schatten ohne Zeile an 3 Postclose-Tagen → 🔴-Zeile (06.12.2026).
    if _ss_warn:
        watchdog_lines = list(watchdog_lines or []) + [_ss_warn]
    if _ab_warn:
        watchdog_lines = list(watchdog_lines or []) + [_ab_warn]
    if _vw_warn:
        watchdog_lines = list(watchdog_lines or []) + [_vw_warn]
    if _oi_warn:
        watchdog_lines = list(watchdog_lines or []) + list(_oi_warn)
    if _ext_warn:
        watchdog_lines = list(watchdog_lines or []) + [_ext_warn]
    if _kis_warn:
        watchdog_lines = list(watchdog_lines or []) + [_kis_warn]

    body, title, priority, tags = hc.format_digest_body(
        state_fails, prov_fails,
        n_runs=n_runs,
        last_run_iso=last_run_iso,
        digest_date=today_iso,
        retest_line=retest_line,
        freeze_line=freeze_line,
        inst_own_line=inst_own_line,
        options_oi_line=options_oi_line,
        chain_raw_line=chain_raw_line,
        outcome_path_line=outcome_path_line,
        minute_bars_line=minute_bars_line,
        earnings_fields_line=earnings_fields_line,
        halfrow_line=halfrow_line,
        unfillable_line=unfillable_line,
        ftd_line=ftd_line,
        reg_sho_line=reg_sho_line,
        news_coverage_line=news_coverage_line,
        news_coverage_warn=news_coverage_warn,
        apewisdom_line=apewisdom_line,
        coverage_lines=coverage_lines,
        coverage_warns=coverage_warns,
        coverage_silent_empty_warns=coverage_silent_empty_warns,
        coverage_overview=coverage_overview,
        due_items_lines_=due_items_lines_,
        eval_lines=eval_lines,
        weekly_lines=weekly_lines,
        watchdog_lines=watchdog_lines,
        truth_check_line=truth_check_line,
    )

    log.info("Digest %s — %d state-fails, %d provider-fails, %d runs",
             today_iso, len(state_fails), len(prov_fails), n_runs)

    # ── Push-Kurzfassung (17.11.2026) ────────────────────────────────────────
    # Der vollständige ``body`` überschritt am 16.11.2026 die ntfy-Grenze
    # (4096 Bytes → verfallender Anhang). Gesendet wird seitdem nur noch die
    # Kurzfassung (≤ hc.DIGEST_PUSH_MAX_BYTES); der Volltext liegt als Datei
    # hc.DIGEST_ARCHIVE_DIR/<Datum>.txt im Repo (Phase prepare) und wird im
    # Workflow-Log ausgegeben.
    push_parts = _push_parts(
        body, state_fails, prov_fails,
        extra_warn_lines=([news_coverage_warn] if news_coverage_warn else [])
        + list(coverage_warns) + list(coverage_silent_empty_warns)
        + list(watchdog_lines or []),
        counter_lines=[freeze_line, suw_line, truth_check_line, treffer_line,
                       ab_line, ape_counter_line, pool_line],
    )
    outbox = {
        "digest_date": today_iso,
        "title": title, "priority": priority, "tags": tags,
        **push_parts,
    }

    if dry_run:
        print(f"[DRY-RUN] {title} (priority={priority})")
        print(body)
        print("--- Push-Kurzfassung ---")
        print(_short_text(outbox, published=None))
        return 0

    # ``last_successful_run`` ist ein Liveness-Marker: „wann lief der
    # Digest zuletzt überhaupt durch?". Vor 22.05.2026 wurde das Feld
    # nur bei 0 Fails gesetzt — da seit 14.05. jeder Digest mindestens
    # 1 Fail hatte, blieb es dauerhaft ``null`` und damit informations-
    # los. Lockerung auf ``n_runs > 0``: Feld wird gesetzt sobald der
    # Digest Daten im Fenster sieht und durchläuft, unabhängig vom
    # Fail-Count. Nicht ``last_digest_sent`` ersetzen (das ist der
    # ntfy-Push-Marker für S8); das hier ist der Workflow-Lauf-Marker.
    if n_runs > 0:
        state["last_successful_run"] = (
            last_run_iso or now_ts.strftime("%Y-%m-%dT%H:%M:%SZ"))

    # Wöchentlicher Block: State-Update unabhängig vom ntfy-Send-Erfolg
    # gemerged (analog last_successful_run oben) — der Snapshot muss auch
    # bei einem Push-Fail weiterrücken, sonst würde ein bereits gemeldetes
    # Item beim nächsten Montag fälschlich erneut als "neu" auftauchen.
    # {} an einem Nicht-Montag — kein Effekt auf state.update.
    state.update(weekly_state_updates)

    if phase == "prepare":
        # Volltext ablegen + ins Log; Kurzfassung in die Outbox (RUNNER_TEMP,
        # nicht ins Repo). Gesendet wird erst nach dem Ablage-Commit.
        # Positions-Ticker (S3, Watchdog) sind privat — im öffentlich
        # abgelegten Volltext und im (öffentlichen) Workflow-Log maskiert.
        # Die Push-Kurzfassung (privates ntfy-Topic) bleibt unmaskiert.
        public_body = hc.mask_tickers(body, _position_tickers())
        if _write_archive(public_body, digest_date=today_iso, now_ts=now_ts) is None:
            log.warning("Volltext nicht abgelegt — Publish findet keine Datei, "
                        "Push enthält den Hinweis statt Link.")
        log.info("Vollständiger Digest (%d Bytes, Positionen maskiert):\n%s",
                 len(body.encode("utf-8")), public_body)
        _save_digest_state(state)
        _write_outbox(outbox, outbox_path)
        return 0

    # phase == "all": senden ohne Ablage (Hinweis statt Link).
    _save_digest_state(state)
    return _send_and_mark(outbox, published=None)


# ── Kurzfassung / Ablage / Versand (17.11.2026) ─────────────────────────────


def _push_parts(body: str, state_fails: list[dict], prov_fails: list[dict], *,
                extra_warn_lines: list[str],
                counter_lines: list) -> dict:
    """Bausteine der Kurzfassung (JSON-serialisierbar, für die Outbox)."""
    head = body.split("\n")[:2]
    prompt_tail = None
    if hc._DIAGNOSE_PROMPT_SEP in body:
        prompt_tail = (hc._DIAGNOSE_PROMPT_SEP + "\n"
                       + body.split(hc._DIAGNOSE_PROMPT_SEP, 1)[1].strip())
    return {
        "head": head,
        "alarms": hc.digest_alarm_lines(state_fails, prov_fails,
                                        extra_warn_lines=extra_warn_lines),
        "counters": [c for c in counter_lines if c],
        "prompt_tail": prompt_tail,
    }


def _short_text(outbox: dict, *, published: bool | None) -> str:
    return hc.compose_digest_push(
        outbox.get("head") or [], outbox.get("alarms") or [],
        outbox.get("counters") or [],
        hc.digest_link_line(outbox.get("digest_date") or "?", published),
        prompt_tail=outbox.get("prompt_tail"))


def _write_archive(body: str, *, digest_date: str, now_ts: datetime) -> pathlib.Path | None:
    """Schreibt den vollständigen Digest nach DIGEST_ARCHIVE_DIR/<Datum>.txt.
    Fail-soft (False-y Rückgabe → der Versand meldet dann „nicht abgelegt“,
    weil der Commit-Schritt nichts zu pushen findet)."""
    try:
        ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
        path = ARCHIVE_DIR / f"{digest_date}.txt"
        path.write_text(hc.digest_archive_text(
            body, digest_date=digest_date,
            created_utc=now_ts.strftime("%Y-%m-%d %H:%M")), encoding="utf-8")
        return path
    except OSError as exc:
        log.warning("Digest-Ablage fehlgeschlagen: %s", exc)
        return None


def _position_tickers() -> list[str]:
    """Positions-Ticker aus app_data.json (+ positions.json, falls da).
    Fail-soft → leere Liste."""
    out: set[str] = set()
    for p, key in ((APP_DATA_FILE_FOR_WATCHDOG, "positions"), (ROOT / "positions.json", None)):
        try:
            data = json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
            src = data.get(key) if key else data
            if isinstance(src, dict):
                out.update(str(t) for t in src)
        except (OSError, ValueError, AttributeError):
            continue
    return sorted(out)


def _write_outbox(outbox: dict, path) -> None:
    p = pathlib.Path(path) if path else DEFAULT_OUTBOX
    p.write_text(json.dumps(outbox, ensure_ascii=False, indent=1), encoding="utf-8")


def _send_and_mark(outbox: dict, *, published: bool | None) -> int:
    """Sendet die Kurzfassung und setzt ``last_digest_sent``. Exit 1, wenn
    ntfy aktiv ist und der Versand scheitert (Fail-Visibility 16.05.2026)."""
    ntfy_active = bool(NTFY_TOPIC and NTFY_ENABLED)
    short = _short_text(outbox, published=published)
    log.info("Push-Kurzfassung: %d Bytes (Grenze %d, Deckel %d)",
             len(short.encode("utf-8")), hc.NTFY_MESSAGE_LIMIT_BYTES,
             hc.DIGEST_PUSH_MAX_BYTES)
    # ntfy-Send mit Exception-Auffang: hartes Versagen (Netzwerk-Bug,
    # Exception in requests.post) wird wie sent=False behandelt und
    # zum Workflow-Fail eskaliert. _ntfy_send selbst ist fail-soft,
    # aber wir wollen kein Silent-Fail wenn NTFY_TOPIC erwartet wird.
    try:
        sent = _ntfy_send(outbox.get("title") or "Health-Check", short,
                          outbox.get("priority") or "default", outbox.get("tags"))
    except Exception as exc:
        log.warning("ntfy-Send Exception: %s: %s", type(exc).__name__, exc)
        sent = False

    if sent or not ntfy_active:
        # ntfy aktiv UND gesendet → mark today as sent.
        # ntfy disabled / Test-Mode → trotzdem state-update, damit auch ohne
        # ntfy nicht mehrfach pro Tag gerechnet wird (lokale Test-Runs).
        state = _load_digest_state()
        state["last_digest_sent"] = outbox.get("digest_date")
        _save_digest_state(state)

    # Fail-Visibility-Fix (16.05.2026): Wenn ntfy aktiv erwartet wird
    # aber der Send fehlgeschlagen ist → exit 1. State ist bereits
    # persistiert; der `if: always()`-Commit-Step im Workflow läuft
    # trotzdem; aber der Run wird rot und Easy bekommt eine
    # GitHub-Notification. Vermeidet Silent-Fails wie am 15.05.2026.
    if ntfy_active and not sent:
        log.error("Digest-Push fehlgeschlagen — Workflow wird rot markiert.")
        return 1
    return 0


def send_phase(*, outbox_path=None, published: bool | None) -> int:
    """Phase ``send`` (Workflow, nach dem Ablage-Commit): liest die Outbox
    der Phase ``prepare``. Keine Outbox (heute schon gesendet / prepare
    gescheitert) → nichts senden, Exit 0 (prepare-Fehler macht den Lauf
    ohnehin rot)."""
    p = pathlib.Path(outbox_path) if outbox_path else DEFAULT_OUTBOX
    try:
        outbox = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log.info("Keine Digest-Outbox (%s) — nichts zu senden.", p.name)
        return 0
    return _send_and_mark(outbox, published=published)


def _cli(argv: list[str]) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Health-Check-Digest")
    ap.add_argument("--phase", choices=("all", "prepare", "send"), default="all")
    ap.add_argument("--outbox", default=None)
    ap.add_argument("--published", default="",
                    help="send: 'true' nur wenn die Ablage nach main gepusht wurde")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.phase == "send":
        return send_phase(outbox_path=a.outbox,
                          published=(a.published.strip().lower() == "true"))
    return main(force=a.force, dry_run=a.dry_run, phase=a.phase, outbox_path=a.outbox)

if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
