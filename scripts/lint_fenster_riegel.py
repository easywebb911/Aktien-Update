#!/usr/bin/env python3
"""Lint zum Riegel der Fenster-Rollregel §7·0b (seit 11.12.2026).

Jede Python-Datei im Repo-Root und in ``scripts/``, die eine Folgekurs-Quelle
anfasst, muss ENTWEDER ``folgekurse_erlaubt(`` aufrufen (``fenster_riegel.py``)
ODER auf der festen Ausnahmeliste ``AUSNAHMEN`` stehen — mit Grund.

Folgekurs-Quelle = einer der Begriffe in ``MUSTER``: Kursverlauf-/Minuten-
Dateien, Pool-/Sucher-Schatten, der gereifte Export und die Ergebnis-Felder
(``max_gain*``, ``max_drawdown*``, ``return_Nd``, ``forward_Nd``, auch
zusammengesetzt ``return_{…}``/``forward_{…}``). Der Riegel-Aufruf zählt nur
als echter Aufruf im Code (AST), nicht in Kommentar oder String.

Grenzen (ehrlich): Der Lint prüft nur, OB eine Datei eine Quelle anfasst und
ob sie den Riegel aufruft — nicht, WAS sie mit erlaubten Zeilen tut. Dateien
auf der Ausnahmeliste sind nicht geprüft; jeder neue Eintrag ist im Diff
sichtbar und braucht einen Grund. Nicht gescannt: ``mock_test_*.py`` (nur
künstliche Daten), ``lint_*.py``, Inline-Python in Workflows.

Exit 0 = OK, 1 = Fund (neue Datei ohne Riegel ODER veralteter Ausnahme-Eintrag:
Datei fehlt oder fasst keine Quelle mehr an).
"""
from __future__ import annotations

import ast
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

MUSTER = re.compile(
    r"outcome_path|minute_bars|pool_schatten|sucher_schatten|OUTCOME_PATH_FILE|MINUTE_BARS"
    r"|max_gain_pct|max_gain_from_entry|max_drawdown|return_\d+d|forward_\d+d"
    r"|return_\{|forward_\{"
    r"|matured_backtest_export|MATURED_EXPORT_FILE")
RIEGEL_NAME = "folgekurse_erlaubt"


def _ruft_riegel(text: str) -> bool:
    """Echter Aufruf im Code (AST), nicht nur ein Treffer in Kommentar/String."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
            if name == RIEGEL_NAME:
                return True
    return False

# Bestand beim Bau des Riegels (11.12.2026). Jede Zeile: Datei → Grund.
AUSNAHMEN: dict[str, str] = {
    # Sammler / Schreiber (schreiben Ergebnisfelder, werten nicht aus)
    "backtest_history.py": "Schreiber: Rolling max_gain/max_drawdown, Backtest-Append",
    "backtest_bootstrap.py": "Schreiber: Bootstrap-Zeilen (altes Fenster)",
    "ki_agent.py": "Schreiber: return_*-/forward_*-Füllung",
    "exit_shadow.py": "Schreiber: Exit-Schatten-Log (forward_*)",
    "matured_export.py": "Schreiber: gereifter Export (append-only)",
    "pool_schatten.py": "Schreiber: Pool-Schatten-Sammlung",
    "sucher_schatten.py": "Schreiber: Sucher-Schatten-Sammlung",
    "scripts/outcome_path_update.py": "Schreiber: Kursverlauf ab Einstieg",
    "scripts/minute_bars_update.py": "Schreiber: Minutenkurse Tag 1",
    "scripts/backfill_entry_past_return_5d.py": "Schreiber: Backfill Prädiktor (altes Fenster)",
    "scripts/backfill_max_gain_pct.py": "Schreiber: Backfill max_gain (altes Fenster)",
    "scripts/maxgain_export_correction.py": "Einmal-Korrektur 12./14.11.2026 (Easy-Entscheid, protokolliert)",
    "scripts/purge_material_8k_events.py": "Wartung: entfernt Feld, liest keine Ergebnisse aus",
    # Konfiguration / Hilfen (nur Namen, Pfade, Kalender)
    "config.py": "Konstanten und Dateinamen",
    "fenster_riegel.py": "Riegel selbst: nennt die Quellen nur als Sperrliste",
    "trading_date.py": "Kalender; erwähnt Felder nur in Kommentaren",
    "generate_report.py": ("Report/Frontend: Backtest-Panel und Knaller-Label zeigen return_*; "
                           "Einstiege im Blindfenster verdeckt über fenster_riegel."
                           "anzeige_verdeckt_ab() (13.12.2026)"),
    "material_8k.py": "Kommentar zur Look-ahead-Konvention",
    "ssr_restriction.py": "Kommentar/Feldname, keine Auswertung",
    "wiki_attention.py": "Kommentar/Feldname, keine Auswertung",
    "hist_5d_gap_log.py": "Diagnose-Log, keine Rendite-Auswertung",
    "validate_backfill.py": "Backfill-Prüfung (altes Fenster)",
    # Wächter / Zählungen (Struktur, Zählung, Abgleich mit Toleranz)
    "health_check.py": "Wächter: Zählungen, S10/S17, Freeze-Zähler",
    "scripts/health_check_digest.py": "Digest: Zählzeilen, ruft Auswertungs-Skripte auf",
    "scripts/truth_check.py": "Wahrheits-Abgleich: gespeichert vs. nachgerechnet, ohne Auswertung",
    # Eingefrorene Auswertungen, gebaut vor dem Riegel (MD5-Pin + Sperre)
    "scripts/freeze_eval.py": "Freeze-Auswertung Setup-Edge/KI/§4 (ausgewertet), geschützte Datei",
    "scripts/paper_c_eval.py": "Paper C 07.11. (altes Fenster, ausgewertet), unverändert",
    "scripts/hypothesen_nov26_eval.py": "Hypothesen-Runde (MD5-Pin, Sperre); Riegel-Anschluss mit PR B",
    "scripts/suw_eval.py": "SUW (MD5-Pin, Sperre); Riegel-Anschluss bei nächster Änderung",
    "scripts/s4_sensitivity_eval.py": "§4-Sensitivität (altes Fenster, ausgewertet)",
    "scripts/freeze_zusatzangaben.py": "Zusatzangaben zu ausgewerteten Freezes",
    # Explorativ, altes Fenster bzw. geschlossen
    "scripts/expectancy_diagnose.py": "Diagnose altes Fenster",
    "scripts/erkundungsfeld.py": "Erkundungsfeld (geschlossen 18.11.2026), Kurse nur bis 23.10.2026",
    "scripts/run_ci_mock_tests.py": "Test-Runner: nur Testnamen",
    "scripts/settled_close_measure.py": "Messlauf endgültiger Schlusskurs (read-only, nur Abweichungszählung)",
}


def pruefe(root: pathlib.Path = ROOT, ausnahmen: dict[str, str] | None = None) -> list[str]:
    """Liste der Funde (leer = OK)."""
    ausnahmen = AUSNAHMEN if ausnahmen is None else ausnahmen
    funde: list[str] = []
    files = sorted(root.glob("*.py")) + sorted((root / "scripts").glob("*.py"))
    files = [f for f in files
             if not f.name.startswith("mock_test_") and not f.name.startswith("lint_")]
    gesehen: dict[str, bool] = {}
    for f in files:
        rel = f.relative_to(root).as_posix()
        try:
            text = f.read_text(encoding="utf-8")
        except OSError as exc:
            funde.append(f"{rel}: nicht lesbar ({exc!r})")
            continue
        gesehen[rel] = bool(MUSTER.search(text))
        if not gesehen[rel]:
            continue
        if _ruft_riegel(text) or rel in ausnahmen:
            continue
        funde.append(f"{rel}: fasst eine Folgekurs-Quelle an, ruft folgekurse_erlaubt() "
                     "nicht auf und steht nicht auf der Ausnahmeliste")
    for rel in sorted(ausnahmen):
        if rel not in gesehen:
            funde.append(f"{rel}: Ausnahme-Eintrag ohne Datei — Liste bereinigen")
        elif not gesehen[rel]:
            funde.append(f"{rel}: Ausnahme-Eintrag ohne Treffer — Liste bereinigen")
    return funde


def main() -> int:
    funde = pruefe()
    if funde:
        print("FEHLER (Riegel §7·0b):")
        for f in funde:
            print("  " + f)
        return 1
    print(f"OK: Riegel §7·0b — {len(AUSNAHMEN)} Ausnahmen, keine neue Datei ohne Riegel.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
