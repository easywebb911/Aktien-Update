"""Paper C handelbar — einmalige Freeze-Auswertung (PR B, 16.12.2026).

Setzt den Block „### VORABREGISTRIERUNG — Paper C handelbar (Gipfel ab
Einstiegskurs), eingefroren 12.11.2026“ in SESSION_HANDOVER.md um, samt der
Protokolleinträge im Block und der ERRATA dahinter:

* bindendes Ziel (Protokolleintrag 12.11.2026 spät): Einstieg = Eröffnung
  Tag 1, ``g = (max(bars[1].h … bars[10].h) / bars[1].o − 1) × 100`` aus
  DERSELBEN ``outcome_path.jsonl``-Zeile (eine Kursreihe); Treffer = g ≥ 30,0;
* Auslöser n ≥ 500 (Protokolleintrag 13.11.2026), gezählt nach den
  Ausschlüssen, nie vor dem Replikationslauf (Punkt 6);
* „ab Close D“ (``max_gain_from_entry_pct``) und Netto nur berichtet;
* Naht Fix B (#701) nur berichtet (vor/ab Naht);
* ERRATUM 11.12.2026: Doppellauf-Einträge ausgeschlossen;
* ERRATUM 17.12.2026: zweite Sensitivität ohne JEDEN Eintrag mit ``manual`` in
  ``source_pools`` (auch Mischeinträge), nur berichtet;
* ERRATUM 16.12.2026: Sensitivität ohne ``source_pools == ['manual']`` nur
  berichtet, ändert kein Verdikt.

Ablauf (die Reihenfolge IST die Schutz-Mechanik):
  1. Freeze-Block lesen, MD5 = Pin (wie ``mock_test_outcome_path``), ERRATA
     11.12./16.12. genau einmal vorhanden — sonst Abbruch.
  2. Sperre: Zeile ``family = "paper_c_handelbar"`` vorhanden → kein Lauf.
  3. Reihenfolge: ohne Zeile ``paper_c_replikation`` → kein Lauf.
  4. Zählen: nur Endlichkeit von Prädiktor und Zielbausteinen, erst nachdem
     der Riegel §7·0b für die Zeile Ja gesagt hat. n < 500 → kein Lauf.
  5. Einmal auswerten, eine Zeile anhängen, Push (nur Verdikt + n).

Kein Konsument im Tool außer dem Health-Check-Digest (``digest_hook``).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import pathlib
import re
import sys
from datetime import date, datetime, timezone
from typing import Callable, Sequence

_ROOT = pathlib.Path(__file__).resolve().parent.parent
_SCRIPTS = pathlib.Path(__file__).resolve().parent
for _p in (str(_ROOT), str(_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import config  # noqa: E402
import fenster_riegel  # noqa: E402
import freeze_eval  # noqa: E402
import health_check as hc  # noqa: E402
import paper_c_eval as pc  # noqa: E402
import paper_c_replikation_eval as pcr  # noqa: E402
from stats_helpers import mann_whitney_u_auc  # noqa: E402

SCHEMA_V = 1
FAMILY = "paper_c_handelbar"
TEST_ID = "paper_c_handelbar_gipfel"
LABEL = "Paper C handelbar"
FREEZE_DATE = "2026-11-12"
HANDOVER_FILE = "SESSION_HANDOVER.md"
FREEZE_HEADING = config.OUTCOME_PATH_FREEZE_HEADING
# Pin = mock_test_outcome_path.FREEZE_MD5 (dort NICHT ändern; Gleichheit per Test).
FREEZE_BLOCK_MD5 = "3cc1da18a0a4e57985f6f729f00820b9"
ERRATUM_HEADINGS = (
    "### ERRATUM 11.12.2026 — Technische Notiz zu „VORABREGISTRIERUNG — Paper C handelbar“ "
    "(Doppellauf-Einträge ausgeschlossen)",
    "### ERRATUM 16.12.2026 — Technische Notiz zu „VORABREGISTRIERUNG — Paper C handelbar“ "
    "(Watchlist-Einträge source_pools == ['manual'])",
    "### ERRATUM 17.12.2026 — Technische Notiz zu „VORABREGISTRIERUNG — Paper C handelbar“ "
    "(alle Einträge mit 'manual' in source_pools, auch Mischeinträge)",
)
PROTOCOL_REF = ("SESSION_HANDOVER.md, VORABREGISTRIERUNG — Paper C handelbar (Gipfel ab "
                "Einstiegskurs), eingefroren 12.11.2026, mit Protokolleinträgen 12.–14.11.2026 "
                "und ERRATA 06.12./11.12./16.12.2026")
PREREQ_FAMILY = pcr.FAMILY                    # Punkt 6: nie vor dem Replikationslauf

# Eingefrorene Vorgaben (Block-Punkte; die MD5-Prüfung sichert den Wortlaut).
PROVENANCE = "forward"                        # Punkt 4
DATE_FROM = date(2026, 10, 24)                # Punkt 4
N_TRIGGER = 500                               # Protokolleintrag 13.11.2026
TARGET_PCT = 30.0                             # Punkt 3 / Protokolleintrag 12.11. spät
N_BARS = 11                                   # bars[0] = D, bars[1..10] = Tag 1–10
BOOTSTRAP_N = 2000                            # Punkt 7
BOOTSTRAP_SEED = 42                           # Punkt 7
CI_LO_PCT, CI_HI_PCT = 2.5, 97.5              # Punkt 7
REGIME_MIN = 30                               # Punkt 7
FLOOR = 40                                    # Punkt 8
ALPHA = 0.05                                  # Punkt 9
DOPPELLAUF = pcr.DOPPELLAUF                   # ERRATUM 11.12.2026 (gleiche drei Einträge)
NAHT_FIX_B = pcr.NAHT_FIX_B                   # Protokolleintrag 14.11.2026 (#701)
VERDICT_LABELS = pc.VERDICT_LABELS


class HandelbarAbort(RuntimeError):
    """Kein Lauf / Abbruch — es wurde NICHTS ausgewertet oder geschrieben."""


# ── 1) Freeze-Block ─────────────────────────────────────────────────────
def extract_freeze_block(handover_text: str) -> str:
    """Von der Überschrift bis vor die nächste Überschrift der Ebene ≤ 3
    (wie ``mock_test_outcome_path`` und ``paper_c_eval``)."""
    lines = handover_text.split("\n")
    idx = [i for i, ln in enumerate(lines) if ln == FREEZE_HEADING]
    if len(idx) != 1:
        raise HandelbarAbort(f"Freeze-Block '{LABEL}' nicht eindeutig gefunden ({len(idx)} Treffer).")
    start = idx[0]
    end = start + 1
    while end < len(lines):
        m = re.match(r"^(#{1,6})\s", lines[end])
        if m and len(m.group(1)) <= 3:
            break
        end += 1
    return "\n".join(lines[start:end])


def read_freeze(handover_path) -> str:
    """Prüft MD5 des Blocks und das Vorhandensein der ERRATA. Returnt die MD5."""
    try:
        text = pathlib.Path(handover_path).read_text(encoding="utf-8")
    except OSError as exc:
        raise HandelbarAbort(f"Handover nicht lesbar: {exc!r}") from exc
    block = extract_freeze_block(text)
    md5 = hashlib.md5(block.encode("utf-8")).hexdigest()
    if md5 != FREEZE_BLOCK_MD5:
        raise HandelbarAbort(f"Freeze-Block weicht ab (MD5 {md5} ≠ {FREEZE_BLOCK_MD5}) — "
                             "kein Lauf ohne Protokolleintrag + Skript-Nachzug.")
    lines = text.split("\n")
    for h in ERRATUM_HEADINGS:
        if lines.count(h) != 1:
            raise HandelbarAbort(f"ERRATUM fehlt oder doppelt: {h!r} — kein Lauf.")
    return md5


# ── 2) Sperre / Reihenfolge ─────────────────────────────────────────────
def _read_result_rows(results_path) -> list[dict]:
    return pc._read_result_rows(results_path)


def lock_state(results_path) -> tuple[bool, bool, int, list[dict]]:
    """(gesperrt, Replikation vorhanden, Zahl bisheriger Test-Zeilen, eigene Zeilen)."""
    rows = _read_result_rows(results_path)
    own = [r for r in rows if r.get("family") == FAMILY or r.get("test_id") == TEST_ID]
    repl = any(r.get("family") == PREREQ_FAMILY for r in rows)
    return bool(own), repl, sum(1 for r in rows if r.get("test_id")), own


# ── 3) Daten (nur nach Freeze-Check + Sperre) ───────────────────────────
def _finite(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _read_outcome(outcome_path) -> dict:
    """(ticker, date) → Zeile, nur Einstiege ≥ DATE_FROM; sonst sofort verworfen."""
    out: dict = {}
    try:
        fh = open(outcome_path, "r", encoding="utf-8")
    except OSError as exc:
        raise HandelbarAbort(f"outcome_path nicht lesbar: {exc!r}") from exc
    with fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            try:
                z = json.loads(s)
            except (json.JSONDecodeError, TypeError, ValueError):
                continue
            if not isinstance(z, dict):
                continue
            d = pc._parse_date(z.get("date"))
            if d is None or d < DATE_FROM:
                continue
            out.setdefault((z.get("ticker"), z.get("date")), z)
    return out


def _usable(z: dict | None) -> str | None:
    """Ausschlussgrund nach Protokolleintrag 12.11.2026 (spät) oder None.
    Prüft nur Endlichkeit — rechnet KEIN Ergebnis."""
    if z is None:
        return "zeile_fehlt"
    if z.get("grund") is not None:
        return f"grund:{z.get('grund')}"
    bars = z.get("bars")
    if not isinstance(bars, list) or len(bars) != N_BARS or not all(isinstance(b, dict) for b in bars):
        return "bars_unvollstaendig"
    if not all(_finite(b.get("h")) for b in bars[1:]):
        return "bars_unvollstaendig"
    o1 = bars[1].get("o")
    if not _finite(o1) or o1 <= 0:
        return "open_tag1_fehlt"
    return None


def _is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d.isoformat() not in {str(x) for x in config.US_MARKET_HOLIDAYS}


def load_sample(export_path, outcome_path) -> dict:
    """Zählt und filtert. Zielbausteine werden nur auf Endlichkeit geprüft,
    und erst nachdem der Riegel §7·0b für die Zeile Ja gesagt hat."""
    res = hc._read_matured_export_rows(str(export_path))
    if res is None:
        raise HandelbarAbort(f"Export nicht lesbar: {export_path}")
    window = []
    for r in res[1]:
        if r.get("provenance") != PROVENANCE:
            continue
        d = pc._parse_date(r.get("date"))
        if d is None or d < DATE_FROM:
            continue
        window.append(r)
    window = freeze_eval._dedup_rows(window)
    doppel = [r for r in window if (r.get("ticker"), r.get("date")) in DOPPELLAUF]
    rest = [r for r in window if (r.get("ticker"), r.get("date")) not in DOPPELLAUF]
    # Einträge an Nicht-Handelstagen: im Block NICHT als Ausschluss registriert —
    # nur gezählt und berichtet (Export trägt kein bar_date).
    n_non_trading = sum(1 for r in rest if not _is_trading_day(pc._parse_date(r.get("date"))))
    epr_missing = [r for r in rest if not _finite(r.get("entry_past_return_5d"))]
    rest = [r for r in rest if _finite(r.get("entry_past_return_5d"))]
    for r in rest:
        if not fenster_riegel.folgekurse_erlaubt(
                pc._parse_date(r.get("date")), quelle=fenster_riegel.QUELLE_TOP10,
                freeze_family=FAMILY, block_md5_geprueft=True):
            raise HandelbarAbort(f"Riegel §7·0b verweigert Zeile ({r.get('ticker')}, "
                                 f"{r.get('date')}) — Abbruch.")
    op = _read_outcome(outcome_path)
    excl: dict[str, int] = {}
    used = []
    for r in rest:
        z = op.get((r.get("ticker"), r.get("date")))
        why = _usable(z)
        if why:
            excl[why] = excl.get(why, 0) + 1
            continue
        row = dict(r)
        row["_z"] = z
        used.append(row)
    return {"n_window": len(window), "n_doppellauf": len(doppel),
            "n_nicht_handelstag": n_non_trading, "n_epr_missing": len(epr_missing),
            "excl_target": excl, "used": used}


# ── 4) Statistik ────────────────────────────────────────────────────────
def _g(row: dict) -> float:
    bars = row["_z"]["bars"]
    return (max(b["h"] for b in bars[1:]) / bars[1]["o"] - 1) * 100


def _haircut_fn() -> Callable[[float | None], float | None]:
    """``backtest_history.apply_round_trip_haircut`` ohne Modul-Import (yfinance) —
    derselbe AST-Lader wie die Hypothesen-Runde, keine zweite Formel."""
    import hypothesen_nov26_eval as hy  # noqa: E402 — lazy
    return hy._haircut_fn()


def _groups(rows: Sequence[dict], key: Callable[[dict], float | None]):
    a, b, excl = [], [], 0
    for r in rows:
        v = key(r)
        if not _finite(v):
            excl += 1
            continue
        (a if v >= TARGET_PCT else b).append(r)
    return a, b, excl


def _boot(a, b) -> dict:
    return freeze_eval.bootstrap_auc_ci(pc._epr(a), pc._epr(b), n_iter=BOOTSTRAP_N,
                                        seed=BOOTSTRAP_SEED, lo_pct=CI_LO_PCT, hi_pct=CI_HI_PCT)


def _auc_fn(key):
    def _fn(rows):
        a, b, _ = _groups(rows, key)
        if not a or not b:
            return {"auc": None}
        return {"auc": mann_whitney_u_auc(pc._epr(a), pc._epr(b))["auc"]}
    return _fn


def _part(rows, key) -> dict:
    """Nur berichtet (vor/ab Naht Fix B)."""
    a, b, _ = _groups(rows, key)
    if not a or not b:
        return {"n_a": len(a), "n_b": len(b), "auc": None, "p_two_sided": None}
    m = mann_whitney_u_auc(pc._epr(a), pc._epr(b))
    return {"n_a": len(a), "n_b": len(b), "auc": m["auc"], "p_two_sided": m["p_two_sided"]}


def _short(rows, key) -> dict:
    a, b, excl = _groups(rows, key)
    bt = _boot(a, b)
    return {"n_a": len(a), "n_b": len(b), "n_ohne_wert": excl, "auc": bt["point_auc"],
            "ci_lo": bt["ci_lo"], "ci_hi": bt["ci_hi"], "p_two_sided": bt["p_two_sided"],
            "note": bt["note"]}


def _nur_watchlist(r: dict) -> bool:
    """ERRATUM 16.12.2026: nur persönliche Watchlist = ``source_pools == ['manual']``.
    Mischeinträge (manual + Yahoo-Pool) zählen nicht dazu."""
    return r.get("source_pools") == [config.SOURCE_POOL_MANUAL]


def _mit_watchlist(r: dict) -> bool:
    """ERRATUM 17.12.2026: JEDER Eintrag mit ``manual`` in ``source_pools`` —
    auch Mischeinträge (manual + Yahoo-Pool). Ohne das Feld: bleibt drin."""
    sp = r.get("source_pools")
    return isinstance(sp, list) and config.SOURCE_POOL_MANUAL in sp


def evaluate(sample: dict, *, md5: str, now: datetime | None = None, tests_before: int = 0,
             haircut: Callable | None = None) -> dict:
    """Reine Auswertung (keine Datei-/Netz-Zugriffe). Returnt EINE Zeile."""
    now = now or datetime.now(timezone.utc)
    haircut = haircut or _haircut_fn()
    used = sample["used"]
    a, b, _ = _groups(used, _g)
    boot = _boot(a, b)
    floor_ok = len(a) >= FLOOR
    p_raw = boot["p_two_sided"]
    p_input = p_raw if (floor_ok and p_raw is not None) else 1.0
    p_ok = p_input < ALPHA
    ci_ok = boot["ci_lo"] is not None and boot["ci_lo"] > 0.5
    reg_status, reg_detail = pc.regime_split(a, b, boot["point_auc"], REGIME_MIN)
    cluster = freeze_eval.cluster_double_run(list(used), _auc_fn(_g), point_key="auc", baseline=0.5)
    verdict, reason = pcr.verdict_for(floor_ok, p_ok, ci_ok, reg_status)
    if cluster.get("same_direction") is False:
        reason += " (Einschränkung: Cluster-Doppellauf zeigt andere Richtung — ändert das Verdikt nicht)"
    net_key = lambda r: haircut(_g(r))  # noqa: E731
    close_d_key = lambda r: r["_z"].get("max_gain_from_entry_pct")  # noqa: E731
    vor = [r for r in used if pc._parse_date(r.get("date")) < NAHT_FIX_B]
    ab = [r for r in used if pc._parse_date(r.get("date")) >= NAHT_FIX_B]
    ohne_wl = [r for r in used if not _nur_watchlist(r)]
    sens = _short(ohne_wl, _g)
    sens.update({"nur_berichtet": True, "aendert_verdikt": False,
                 "regel": "ohne source_pools == ['manual'] (ERRATUM 16.12.2026)",
                 "n_entfernt": len(used) - len(ohne_wl),
                 "n_ohne_source_pools_feld": sum(1 for r in used if "source_pools" not in r),
                 "n_used": len(ohne_wl)})
    ohne_jede = [r for r in used if not _mit_watchlist(r)]
    sens2 = _short(ohne_jede, _g)
    sens2.update({"nur_berichtet": True, "aendert_verdikt": False,
                  "regel": ("ohne jeden Eintrag mit 'manual' in source_pools, auch Mischeinträge "
                            "mit Yahoo-Pool (ERRATUM 17.12.2026)"),
                  "n_entfernt": len(used) - len(ohne_jede),
                  "n_ohne_source_pools_feld": sum(1 for r in used if "source_pools" not in r),
                  "n_used": len(ohne_jede)})
    return {
        "schema_v": SCHEMA_V,
        "family": FAMILY,
        "test_id": TEST_ID,
        "target": "g = max(High Tag 1–10) / Open Tag 1 − 1 >= 30 %",
        "freeze_date": FREEZE_DATE,
        "protocol_ref": PROTOCOL_REF,
        "evaluated_at": now.isoformat(),
        "n_trigger": N_TRIGGER,
        "n_window": sample["n_window"],
        "n_doppellauf_excluded": sample["n_doppellauf"],
        "n_nicht_handelstag_gezaehlt": sample["n_nicht_handelstag"],
        "n_excluded_predictor": sample["n_epr_missing"],
        "n_excluded_target": dict(sorted(sample["excl_target"].items())),
        "n_used": len(used),
        "n_a": len(a), "n_b": len(b),
        "floor": FLOOR, "floor_ok": floor_ok,
        "statistic": {"auc": boot["point_auc"], "ci_lo": boot["ci_lo"],
                      "ci_hi": boot["ci_hi"], "note": boot["note"]},
        "p_raw": p_raw,
        "p_input": p_input,
        "alpha": ALPHA,
        "holm": "kein Holm-Schritt (eigene Familie, k = 1)",
        "criteria": {"p_below_alpha": p_ok, "ci_lo_above_0_5": ci_ok,
                     "regime_split_status": reg_status},
        "regime_split": {"status": reg_status, "min_per_group": REGIME_MIN, "detail": reg_detail},
        "cluster_double_run": {
            "auc_with": cluster["with_cluster"].get("auc"),
            "auc_without": cluster["without_cluster"].get("auc"),
            "n_cluster_followups_removed": cluster["n_cluster_followups_removed"],
            "same_direction": cluster["same_direction"],
            "nur_berichtet": True},
        "net_supplement": dict(_short(used, net_key), nachrangig_nicht_bindend=True),
        "ab_close_d": dict(_short(used, close_d_key), nur_berichtet=True,
                           feld="max_gain_from_entry_pct"),
        "naht_fix_b": {"naht": NAHT_FIX_B.isoformat(), "nur_berichtet": True,
                       "vor_naht": _part(vor, _g), "ab_naht": _part(ab, _g)},
        "sensitivitaet_ohne_watchlist": sens,
        "sensitivitaet_ohne_jede_watchlist": sens2,
        "n_split_im_fenster": sum(1 for r in used if r["_z"].get("split_im_fenster") is True),
        "n_dividende_im_fenster": sum(1 for r in used if r["_z"].get("dividende_im_fenster") is True),
        "verdict": verdict,
        "verdict_reason": reason,
        "bootstrap_seed": BOOTSTRAP_SEED,
        "bootstrap_n": BOOTSTRAP_N,
        "ci_method": f"95% zweiseitig, Perzentil {CI_LO_PCT}/{CI_HI_PCT}, je Gruppe",
        "data_hash": freeze_eval._data_hash(used),
        "freeze_block_md5": md5,
        "script_commit_hash": freeze_eval._git_commit_hash(),
        "confirmatory_tests_before": tests_before,
        "confirmatory_tests_total": tests_before + 1,
    }


def push_body(row: dict) -> str:
    """Nur Verdikt + Zahl der Zeilen + Gesamtzahl Bestätigungstests."""
    return (f"{LABEL} ausgewertet (einmaliger Lauf, n = {row['n_used']}). "
            f"Verdikt: {row['verdict']}. Bestätigungstests bisher gesamt: "
            f"{row['confirmatory_tests_total']}. Details in {config.EVAL_RESULTS_FILE}.")


# ── 5) Orchestrierung ───────────────────────────────────────────────────
def _location_guard(env=None) -> None:
    env = os.environ if env is None else env
    if env.get("GITHUB_ACTIONS") != "true" or env.get("GITHUB_REF") != "refs/heads/main":
        raise HandelbarAbort("Lauf nur im GitHub-Workflow auf main erlaubt "
                             "(GITHUB_ACTIONS=true, GITHUB_REF=refs/heads/main).")


def run_if_due(*, handover_path, results_path, export_path, outcome_path, auswerten: bool,
               now: datetime | None = None, env=None,
               send_push: Callable[[str, str], object] | None = None) -> dict:
    """Status {"status": "gesperrt"|"wartet_replikation"|"nicht_faellig"|"faellig"|
    "ausgewertet"}; dazu ``n``/``n_trigger`` bzw. ``verdict``. Nie ein Ergebniswert."""
    locked, repl, tests_before, own = lock_state(results_path)
    if locked:
        return {"status": "gesperrt", "verdict": own[0].get("verdict"), "n": own[0].get("n_used")}
    md5 = read_freeze(handover_path)
    if not repl:
        return {"status": "wartet_replikation"}
    sample = load_sample(export_path, outcome_path)
    n = len(sample["used"])
    if n < N_TRIGGER:
        return {"status": "nicht_faellig", "n": n, "n_trigger": N_TRIGGER}
    if not auswerten:
        return {"status": "faellig", "n": n, "n_trigger": N_TRIGGER}
    _location_guard(env)
    row = evaluate(sample, md5=md5, now=now, tests_before=tests_before)
    freeze_eval._append_results(str(results_path), [row])
    if send_push is not None:
        send_push(f"Freeze-Auswertung: {LABEL}", push_body(row))
    return {"status": "ausgewertet", "verdict": row["verdict"], "n": n}


def status_line(status: dict | None) -> str:
    """Digest-Zeile — Zählung oder Verdikt, nie eine Kennzahl."""
    st = (status or {}).get("status")
    if st == "gesperrt":
        return f"🧪 {LABEL}: ausgewertet — {status.get('verdict')} (n = {status.get('n')})"
    if st == "ausgewertet":
        return (f"🧪 {LABEL} ausgewertet: {status.get('verdict')}, "
                f"n = {status.get('n')} (Details eval_results.jsonl)")
    if st == "wartet_replikation":
        return f"🧪 {LABEL}: wartet auf den Replikationslauf (n ≥ {N_TRIGGER} danach)"
    if st == "faellig":
        return (f"🧪 {LABEL}: n = {status.get('n')}/{N_TRIGGER} — fällig, "
                "Auswertung pausiert (EVAL_AUTORUN_ENABLED aus oder Testlauf)")
    if st == "nicht_faellig":
        return f"🧪 {LABEL}: n = {status.get('n')}/{N_TRIGGER}"
    return f"⚠ {LABEL}: Fehler — nichts ausgewertet ({(status or {}).get('fehler', '?')})"


def _default_push(title: str, body: str) -> None:
    import health_check_digest as hcd  # noqa: E402 — lazy, nur im echten Lauf
    hcd._ntfy_send(title, body, "high", "science")


def digest_hook(root: pathlib.Path, *, auswerten: bool, now: datetime | None = None,
                log=None, env=None, send_push: Callable | None = None) -> str:
    """Raise-frei: Statuszeile für den Digest; wertet bei erreichtem Auslöser
    genau einmal aus (``auswerten`` = EVAL_AUTORUN_ENABLED und kein dry_run)."""
    try:
        st = run_if_due(handover_path=root / HANDOVER_FILE,
                        results_path=root / config.EVAL_RESULTS_FILE,
                        export_path=root / config.MATURED_EXPORT_FILE,
                        outcome_path=root / config.OUTCOME_PATH_FILE,
                        auswerten=auswerten, now=now, env=env,
                        send_push=send_push if send_push is not None else _default_push)
    except Exception as exc:  # noqa: BLE001 — Digest darf nie brechen
        if log is not None:
            log.warning("%s: %r", LABEL, exc)
        st = {"status": "fehler", "fehler": type(exc).__name__}
    return status_line(st)
