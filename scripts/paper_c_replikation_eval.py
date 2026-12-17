"""Paper C Replikation (Gipfel) — einmalige, automatische Freeze-Auswertung.

Setzt den Block „### VORABREGISTRIERUNG — Paper C Replikation (Gipfel),
eingefroren 07.11.2026“ aus ``SESSION_HANDOVER.md`` um. Der Block ist die
EINZIGE Quelle für Stichprobe, Auslöser, Ziel und Verfahren: das Skript liest
die Werte aus dem Block und bricht ab, wenn der Block fehlt, vom geprüften Stand
abweicht (MD5-Pin) oder ein Wert nicht genau einmal lesbar ist.

Lauf-Start (Easy-Entscheid 11.12.2026): AUTOMATISCH im Health-Check-Digest,
sobald der Auslöser erreicht ist (wie ``freeze_eval``), genau ein Lauf, das
Ergebnis wird in ``eval_results.jsonl`` festgeschrieben. Kein Hand-Start.

Ablauf von ``run_if_due`` — die Reihenfolge IST die Schutz-Mechanik:

  1. Sperre: steht schon eine ``paper_c_replikation``-Zeile in
     ``eval_results.jsonl`` → Status „gesperrt“ mit dem Verdikt, nichts weiter.
  2. Freeze-Check (Block finden, MD5-Pin, Werte lesen, Doppellauf-Notiz da).
  3. Stichprobe zählen (Export, forward, Einstieg ≥ 24.10.2026, Dedup,
     Doppellauf-Ausschluss, Prädiktor endlich). Vor jedem Blick auf das
     Zielfeld fragt das Skript je Zeile den Riegel §7·0b
     (``fenster_riegel.folgekurse_erlaubt``); ein Nein bricht ab. Danach nur
     die STRUKTUR-Prüfung „``max_gain_pct`` endlich“ (Easy-Entscheid
     11.12.2026: erlaubt, nur Zählung, kein Wert in Log oder Ausgabe).
  4. n < Auslöser → Status „nicht fällig“ mit der Zahl n. Nichts gerechnet.
  5. n ≥ Auslöser und ``auswerten=True`` → Lauf-Ort-Guard (nur GitHub Actions
     auf main), Auswertung, EINE Zeile an ``eval_results.jsonl``, ein Push mit
     dem Verdikt (keine Ergebniszahlen).

Wiederverwendet (nicht kopiert, ``paper_c_eval.py`` bleibt byte-gleich):
``paper_c_eval._target_groups``, ``paper_c_eval.regime_split``,
``paper_c_eval._epr``, ``freeze_eval.bootstrap_auc_ci``,
``freeze_eval.cluster_double_run``, ``freeze_eval._dedup_rows``,
``freeze_eval._data_hash``, ``freeze_eval._git_commit_hash``,
``freeze_eval._append_results``, ``stats_helpers.mann_whitney_u_auc``,
``health_check._read_matured_export_rows``.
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
from stats_helpers import mann_whitney_u_auc  # noqa: E402

SCHEMA_V = 1
FAMILY = "paper_c_replikation"
TEST_ID = "paper_c_replikation_gipfel"
LABEL = "Paper C Replikation"
HANDOVER_FILE = "SESSION_HANDOVER.md"
FREEZE_HEADING = "### VORABREGISTRIERUNG — Paper C Replikation (Gipfel), eingefroren 07.11.2026"
FREEZE_DATE = "07.11.2026"
# MD5 des Blocks (Überschrift bis vor die nächste Überschrift der Ebene ≤ 3,
# Zeilen mit "\n" verbunden) im Stand nach der technischen Notiz 11.12.2026
# (PR #789). Jede Änderung am Block → Abbruch, Skript bewusst nachziehen.
FREEZE_BLOCK_MD5 = "f25028a101eac229a2d06fd3875b7623"
PROTOCOL_REF = ("SESSION_HANDOVER.md, VORABREGISTRIERUNG — Paper C Replikation (Gipfel), "
                "eingefroren 07.11.2026; eigene Familie „Runde Replikation“, k = 1")

# Technische Notiz 11.12.2026 (PR #789): Einträge aus einem zweiten
# Postclose-Lauf desselben Berichtstags. Kriterium nur Schreibzeitpunkt.
DOPPELLAUF = frozenset({("FUBO", "07.12.2026"), ("CCCC", "09.12.2026"), ("DFH", "09.12.2026")})
# Protokolleintrag 14.11.2026 (Fix B, PR #701): Naht = Merge-Datum (ET).
# Merge 2026-11-14T10:54:34Z = 14.11.2026 ET; erster Postclose mit Fix = 16.11.
NAHT_FIX_B = date(2026, 11, 14)


class ReplikationAbort(RuntimeError):
    """Kontrollierter Abbruch — es wurde nichts ausgewertet/geschrieben."""


# ── 1) Freeze-Block lesen ───────────────────────────────────────────────
def extract_freeze_block(handover_text: str) -> str:
    lines = handover_text.split("\n")
    idx = [i for i, ln in enumerate(lines) if ln == FREEZE_HEADING]
    if len(idx) != 1:
        raise ReplikationAbort(f"Freeze-Block 'Paper C Replikation' nicht eindeutig gefunden "
                               f"({len(idx)} Treffer).")
    start = idx[0]
    end = start + 1
    while end < len(lines):
        m = re.match(r"^(#{1,6})\s", lines[end])
        if m and len(m.group(1)) <= 3:
            break
        end += 1
    return "\n".join(lines[start:end])


def _num(s: str) -> float:
    return float(s.replace("+", "").replace("−", "-").replace(",", "."))


_PARAM_PATTERNS: list[tuple[str, str]] = [
    ("stichprobe", r"Zeilen mit `provenance == \"(\w+)\"` UND Einstiegsdatum ≥ (\d\d\.\d\d\.\d{4})\."),
    ("n_trigger", r"sobald n ≥ (\d+) gereifte Zeilen nach Punkt 2–3"),
    ("threshold", r"Treffer = `max_gain_pct ≥ ([\d,]+)`; Nicht-Treffer = `max_gain_pct < ([\d,]+)`"),
    ("bootstrap", r"N = (\d+), Seed = (\d+), 95 % zweiseitig, Perzentil ([\d,]+) / ([\d,]+)"),
    ("regime_min", r"wenn beide Gruppen darin mindestens (\d+) Zeilen haben"),
    ("floor", r"Floor: mindestens (\d+) Treffer"),
    ("alpha", r"mit einer Hypothese, α = ([\d,]+) \(kein Holm-Schritt nötig\)"),
    ("net_threshold", r"dieselbe Rechnung mit `max_gain_pct_net ≥ ([\d,]+)`"),
    ("family", r"Ergebniszeilen tragen `family = \"(\w+)\"`"),
    ("doppellauf", r"(FUBO 07\.12\.2026, CCCC und DFH 09\.12\.2026) — werden ausgeschlossen"),
    ("naht", r"(Naht = Merge-Datum von PR #701 \(ET\))"),
]


def read_freeze(handover_path) -> dict:
    """Liest den Block (MD5-Pin) und die Werte daraus."""
    try:
        text = pathlib.Path(handover_path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ReplikationAbort(f"Handover nicht lesbar: {exc!r}") from exc
    block = extract_freeze_block(text)
    md5 = hashlib.md5(block.encode("utf-8")).hexdigest()
    if md5 != FREEZE_BLOCK_MD5:
        raise ReplikationAbort(f"Freeze-Block weicht vom geprüften Stand ab (MD5 {md5} ≠ "
                               f"{FREEZE_BLOCK_MD5}) — kein Lauf ohne Protokolleintrag + Skript-Nachzug.")
    norm = re.sub(r"\s+", " ", block.replace("**", ""))
    found: dict = {}
    for name, pat in _PARAM_PATTERNS:
        hits = re.findall(pat, norm)
        if len(hits) != 1:
            raise ReplikationAbort(f"Wert '{name}' im Freeze-Block nicht eindeutig lesbar "
                                   f"({len(hits)} Treffer).")
        found[name] = hits[0]
    prov, d_from = found["stichprobe"]
    thr_hit, thr_miss = found["threshold"]
    b_n, b_seed, b_lo, b_hi = found["bootstrap"]
    if _num(thr_hit) != _num(thr_miss):
        raise ReplikationAbort("Gipfel-Schwelle Treffer/Nicht-Treffer im Block uneinheitlich.")
    if found["family"] != FAMILY:
        raise ReplikationAbort(f"Familie im Block ({found['family']}) ≠ {FAMILY}.")
    return {
        "provenance": prov,
        "date_from": datetime.strptime(d_from, "%d.%m.%Y").date(),
        "n_trigger": int(found["n_trigger"]),
        # Schlüssel wie in paper_c_eval._target_groups (Wiederverwendung).
        "peak_threshold": _num(thr_hit),
        "net_threshold": _num(found["net_threshold"]),
        "bootstrap_n": int(b_n),
        "bootstrap_seed": int(b_seed),
        "ci_lo_pct": _num(b_lo),
        "ci_hi_pct": _num(b_hi),
        "regime_min": int(found["regime_min"]),
        "floor": int(found["floor"]),
        "alpha": _num(found["alpha"]),
        "block_md5": md5,
    }


# ── 2) Sperre ───────────────────────────────────────────────────────────
def lock_state(results_path) -> tuple[bool, int, list[dict]]:
    """(gesperrt, Zahl bisheriger Bestätigungstest-Zeilen, eigene Zeilen)."""
    rows = pc._read_result_rows(results_path)
    own = [r for r in rows if r.get("family") == FAMILY
           or str(r.get("test_id", "")).startswith(FAMILY)]
    return bool(own), sum(1 for r in rows if r.get("test_id")), own


# ── 3) Stichprobe ───────────────────────────────────────────────────────
def _finite(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def load_sample(export_path, params: dict) -> dict:
    """Zählt und filtert. Liest das Zielfeld nur auf Endlichkeit, und erst
    nachdem der Riegel §7·0b für die Zeile Ja gesagt hat."""
    res = hc._read_matured_export_rows(str(export_path))
    if res is None:
        raise ReplikationAbort(f"Export nicht lesbar: {export_path}")
    window = []
    for r in res[1]:
        if r.get("provenance") != params["provenance"]:
            continue
        d = pc._parse_date(r.get("date"))
        if d is None or d < params["date_from"]:
            continue
        window.append(r)
    window = freeze_eval._dedup_rows(window)
    doppel = [r for r in window if (r.get("ticker"), r.get("date")) in DOPPELLAUF]
    rest = [r for r in window if (r.get("ticker"), r.get("date")) not in DOPPELLAUF]
    epr_missing = [r for r in rest if not _finite(r.get("entry_past_return_5d"))]
    rest = [r for r in rest if _finite(r.get("entry_past_return_5d"))]
    for r in rest:
        if not fenster_riegel.folgekurse_erlaubt(
                pc._parse_date(r.get("date")), quelle=fenster_riegel.QUELLE_TOP10,
                freeze_family=FAMILY, block_md5_geprueft=True):
            raise ReplikationAbort(f"Riegel §7·0b verweigert Zeile ({r.get('ticker')}, "
                                   f"{r.get('date')}) — Abbruch.")
    target_missing = [r for r in rest if not _finite(r.get("max_gain_pct"))]
    used = [r for r in rest if _finite(r.get("max_gain_pct"))]
    return {"n_window": len(window), "n_doppellauf": len(doppel),
            "n_epr_missing": len(epr_missing), "n_target_missing": len(target_missing),
            "used": used}


# ── 4) Statistik ────────────────────────────────────────────────────────
def verdict_for(floor_ok: bool, p_ok: bool, ci_ok: bool, regime_status: str) -> tuple[str, str]:
    if not floor_ok:
        return "nicht auswertbar", "Floor unterschritten — p = 1, kein Urteil"
    if not (p_ok and ci_ok):
        failed = [n for n, ok in (("p_below_alpha", p_ok), ("ci_lo_above_0_5", ci_ok)) if not ok]
        return "Unklar", f"Kriterien nicht erfüllt: {', '.join(failed)} — keine Widerlegung"
    if regime_status == "plausibel":
        return "Beleg", "p < 0,05, CI-Untergrenze > 0,5 und Regime-Split plausibel erfüllt"
    if regime_status == "nicht_pruefbar":
        return "bedingt", "p + CI erfüllt, aber kein Regime prüfbar (je Gruppe < Mindestgröße)"
    return "Unklar", "p + CI erfüllt, aber ein prüfbares Regime widerspricht — keine Widerlegung"


def _auc_fn(params: dict):
    def _fn(rows):
        a, b, _ = pc._target_groups(rows, "peak", params)
        if not a or not b:
            return {"auc": None}
        return {"auc": mann_whitney_u_auc(pc._epr(a), pc._epr(b))["auc"]}
    return _fn


def _part(rows: Sequence[dict], params: dict) -> dict:
    """Nur berichtet (Protokolleintrag 14.11.2026, Naht Fix B)."""
    a, b, _ = pc._target_groups(rows, "peak", params)
    if not a or not b:
        return {"n_a": len(a), "n_b": len(b), "auc": None, "p_two_sided": None}
    m = mann_whitney_u_auc(pc._epr(a), pc._epr(b))
    return {"n_a": len(a), "n_b": len(b), "auc": m["auc"], "p_two_sided": m["p_two_sided"]}


def _nur_watchlist(r: dict) -> bool:
    """Technische Notiz 16.12.2026 (Easy-Entscheid): Eintrag nur aus der
    persönlichen Watchlist (alle Filter umgangen) = ``source_pools == ['manual']``.
    Mischeinträge (``manual`` + Yahoo-Pool) zählen NICHT dazu (Wortlaut der Notiz)."""
    return r.get("source_pools") == [config.SOURCE_POOL_MANUAL]


def _mit_watchlist(r: dict) -> bool:
    """Technische Notiz 17.12.2026 (Easy-Entscheid): JEDER Eintrag mit ``manual``
    in ``source_pools`` — auch Mischeinträge (``manual`` + Yahoo-Pool). Einträge
    ohne das Feld bleiben drin (gezählt in ``n_ohne_source_pools_feld``)."""
    sp = r.get("source_pools")
    return isinstance(sp, list) and config.SOURCE_POOL_MANUAL in sp


REGEL_OHNE_WATCHLIST = "ohne source_pools == ['manual'] (Technische Notiz 16.12.2026)"
REGEL_OHNE_JEDE_WATCHLIST = ("ohne jeden Eintrag mit 'manual' in source_pools, auch Mischeinträge "
                             "mit Yahoo-Pool (Technische Notiz 17.12.2026)")


def _sensitivity(used: Sequence[dict], params: dict, drop: Callable[[dict], bool],
                 regel: str) -> dict:
    """Nur berichtet: AUC, CI und p wie in der Hauptrechnung (Gruppen,
    Bootstrap, Seed) OHNE die Einträge, für die ``drop`` wahr ist; ohne
    Regime-Split, Cluster-Doppellauf und Netto-Ergänzung. Ändert kein Verdikt."""
    rest = [r for r in used if not drop(r)]
    a, b, _ = pc._target_groups(rest, "peak", params)
    boot = freeze_eval.bootstrap_auc_ci(
        pc._epr(a), pc._epr(b), n_iter=params["bootstrap_n"], seed=params["bootstrap_seed"],
        lo_pct=params["ci_lo_pct"], hi_pct=params["ci_hi_pct"])
    return {"nur_berichtet": True, "aendert_verdikt": False,
            "regel": regel,
            "n_entfernt": len(used) - len(rest),
            "n_ohne_source_pools_feld": sum(1 for r in used if "source_pools" not in r),
            "n_used": len(rest), "n_a": len(a), "n_b": len(b),
            "auc": boot["point_auc"], "ci_lo": boot["ci_lo"], "ci_hi": boot["ci_hi"],
            "p_two_sided": boot["p_two_sided"], "note": boot["note"]}


def _sensitivity_ohne_watchlist(used: Sequence[dict], params: dict) -> dict:
    """Technische Notiz 16.12.2026: ohne ``_nur_watchlist``-Einträge."""
    return _sensitivity(used, params, _nur_watchlist, REGEL_OHNE_WATCHLIST)


def _sensitivity_ohne_jede_watchlist(used: Sequence[dict], params: dict) -> dict:
    """Technische Notiz 17.12.2026: ohne ``_mit_watchlist``-Einträge."""
    return _sensitivity(used, params, _mit_watchlist, REGEL_OHNE_JEDE_WATCHLIST)


def evaluate(sample: dict, params: dict, *, now: datetime | None = None,
             tests_before: int = 0) -> dict:
    """Reine Auswertung (keine Datei-/Netz-Zugriffe). Returnt EINE Zeile."""
    now = now or datetime.now(timezone.utc)
    used = sample["used"]
    a, b, _ = pc._target_groups(used, "peak", params)
    boot = freeze_eval.bootstrap_auc_ci(
        pc._epr(a), pc._epr(b), n_iter=params["bootstrap_n"], seed=params["bootstrap_seed"],
        lo_pct=params["ci_lo_pct"], hi_pct=params["ci_hi_pct"])
    floor_ok = len(a) >= params["floor"]
    p_raw = boot["p_two_sided"]
    p_input = p_raw if (floor_ok and p_raw is not None) else 1.0
    p_ok = p_input < params["alpha"]
    ci_ok = boot["ci_lo"] is not None and boot["ci_lo"] > 0.5
    reg_status, reg_detail = pc.regime_split(a, b, boot["point_auc"], params["regime_min"])
    cluster = freeze_eval.cluster_double_run(list(used), _auc_fn(params),
                                             point_key="auc", baseline=0.5)
    verdict, reason = verdict_for(floor_ok, p_ok, ci_ok, reg_status)
    if cluster.get("same_direction") is False:
        reason += " (Einschränkung: Cluster-Doppellauf zeigt andere Richtung — ändert das Verdikt nicht)"
    na, nb, n_net_missing = pc._target_groups(used, "net", params)
    net_boot = freeze_eval.bootstrap_auc_ci(
        pc._epr(na), pc._epr(nb), n_iter=params["bootstrap_n"], seed=params["bootstrap_seed"],
        lo_pct=params["ci_lo_pct"], hi_pct=params["ci_hi_pct"])
    vor = [r for r in used if pc._parse_date(r.get("date")) < NAHT_FIX_B]
    ab = [r for r in used if pc._parse_date(r.get("date")) >= NAHT_FIX_B]
    return {
        "schema_v": SCHEMA_V,
        "family": FAMILY,
        "test_id": TEST_ID,
        "target": "max_gain_pct >= 30",
        "freeze_date": FREEZE_DATE,
        "protocol_ref": PROTOCOL_REF,
        "evaluated_at": now.isoformat(),
        "n_trigger": params["n_trigger"],
        "n_window": sample["n_window"],
        "n_doppellauf_excluded": sample["n_doppellauf"],
        "n_excluded": sample["n_epr_missing"],
        "n_target_excluded": sample["n_target_missing"],
        "n_used": len(used),
        "n_a": len(a), "n_b": len(b),
        "floor": params["floor"], "floor_ok": floor_ok,
        "statistic": {"auc": boot["point_auc"], "ci_lo": boot["ci_lo"],
                      "ci_hi": boot["ci_hi"], "note": boot["note"]},
        "p_raw": p_raw,
        "p_input": p_input,
        "alpha": params["alpha"],
        "holm": "kein Holm-Schritt (eigene Familie, k = 1)",
        "criteria": {"p_below_alpha": p_ok, "ci_lo_above_0_5": ci_ok,
                     "regime_split_status": reg_status},
        "regime_split": {"status": reg_status, "min_per_group": params["regime_min"],
                         "detail": reg_detail},
        "cluster_double_run": {
            "auc_with": cluster["with_cluster"].get("auc"),
            "auc_without": cluster["without_cluster"].get("auc"),
            "n_cluster_followups_removed": cluster["n_cluster_followups_removed"],
            "same_direction": cluster["same_direction"],
            "nur_berichtet": True},
        "net_supplement": {
            "nachrangig_nicht_bindend": True,
            "n_a": len(na), "n_b": len(nb), "n_ohne_netto": n_net_missing,
            "auc": net_boot["point_auc"], "ci_lo": net_boot["ci_lo"],
            "ci_hi": net_boot["ci_hi"], "p_two_sided": net_boot["p_two_sided"]},
        "naht_fix_b": {"naht": NAHT_FIX_B.isoformat(), "nur_berichtet": True,
                       "vor_naht": _part(vor, params), "ab_naht": _part(ab, params)},
        "sensitivitaet_ohne_watchlist": _sensitivity_ohne_watchlist(used, params),
        "sensitivitaet_ohne_jede_watchlist": _sensitivity_ohne_jede_watchlist(used, params),
        "verdict": verdict,
        "verdict_reason": reason,
        "bootstrap_seed": params["bootstrap_seed"],
        "bootstrap_n": params["bootstrap_n"],
        "ci_method": f"95% zweiseitig, Perzentil {params['ci_lo_pct']}/{params['ci_hi_pct']}, je Gruppe",
        "data_hash": freeze_eval._data_hash(used),
        "freeze_block_md5": params["block_md5"],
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
        raise ReplikationAbort("Lauf nur im GitHub-Workflow auf main erlaubt "
                               "(GITHUB_ACTIONS=true, GITHUB_REF=refs/heads/main).")


def run_if_due(*, handover_path, results_path, export_path, auswerten: bool,
               now: datetime | None = None, env=None,
               send_push: Callable[[str, str], object] | None = None) -> dict:
    """Status-Dict: ``status`` ∈ {"gesperrt", "nicht_faellig", "faellig",
    "ausgewertet"}; dazu ``n``/``n_trigger`` bzw. ``verdict``.
    ``faellig`` = Auslöser erreicht, aber ``auswerten=False`` (nur Zählung)."""
    # Sperre zuerst: nach dem Lauf zeigt der Digest das Verdikt auch dann, wenn
    # der Block später einen Protokoll-Nachtrag (neue MD5) bekommt. Gelesen wird
    # dabei nur eval_results.jsonl, nie der Export.
    locked, tests_before, own = lock_state(results_path)
    if locked:
        return {"status": "gesperrt", "verdict": own[0].get("verdict"),
                "n": own[0].get("n_used"), "n_trigger": own[0].get("n_trigger")}
    params = read_freeze(handover_path)
    sample = load_sample(export_path, params)
    n = len(sample["used"])
    if n < params["n_trigger"]:
        return {"status": "nicht_faellig", "n": n, "n_trigger": params["n_trigger"]}
    if not auswerten:
        return {"status": "faellig", "n": n, "n_trigger": params["n_trigger"]}
    _location_guard(env)
    row = evaluate(sample, params, now=now, tests_before=tests_before)
    freeze_eval._append_results(str(results_path), [row])
    if send_push is not None:
        send_push(f"Freeze-Auswertung: {LABEL}", push_body(row))
    return {"status": "ausgewertet", "verdict": row["verdict"], "n": n,
            "n_trigger": params["n_trigger"]}


def status_line(status: dict | None) -> str:
    """Digest-Zeile. Zeigt nur n und Verdikt, nie einen Ergebniswert."""
    if not status:
        return f"🧪 {LABEL}: nicht ermittelbar"
    st = status.get("status")
    if st in ("gesperrt", "ausgewertet"):
        return (f"🧪 {LABEL} ausgewertet: {status.get('verdict')}, "
                f"Details in {config.EVAL_RESULTS_FILE}")
    if st == "faellig":
        return (f"🧪 {LABEL}: n = {status['n']}/{status['n_trigger']} — Auslöser erreicht, "
                "Auswertung pausiert (EVAL_AUTORUN_ENABLED aus)")
    return f"🧪 {LABEL}: n = {status.get('n')}/{status.get('n_trigger')}"


def _default_push(title: str, body: str) -> None:
    import health_check_digest as hcd  # noqa: E402 — lazy, nur im echten Lauf
    hcd._ntfy_send(title, body, "high", "science")


def digest_hook(root: pathlib.Path, *, auswerten: bool, now: datetime | None = None,
                log=None) -> str:
    """Aufruf aus dem Digest. Raise-frei: Fehler → Warnzeile, kein Ergebnis."""
    try:
        st = run_if_due(handover_path=root / HANDOVER_FILE,
                        results_path=root / config.EVAL_RESULTS_FILE,
                        export_path=root / config.MATURED_EXPORT_FILE,
                        auswerten=auswerten, now=now, send_push=_default_push)
        return status_line(st)
    except ReplikationAbort as exc:
        if log is not None:
            log.warning("Paper C Replikation: Abbruch: %s", exc)
        return f"⚠ {LABEL}: Abbruch, nichts ausgewertet ({exc})"
    except Exception as exc:  # pragma: no cover — äußerster Guard
        if log is not None:
            log.warning("Paper C Replikation: unerwartet: %r", exc)
        return f"⚠ {LABEL}: Fehler, nichts ausgewertet ({type(exc).__name__})"


if __name__ == "__main__":
    print("Kein Hand-Start: die Replikation läuft nur automatisch im Health-Check-Digest "
          "(Easy-Entscheid 11.12.2026).")
    sys.exit(2)
