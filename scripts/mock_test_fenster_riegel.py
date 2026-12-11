"""Mock-Tests für fenster_riegel.py + scripts/lint_fenster_riegel.py (11.12.2026).

Kein Netz, keine echten Daten. Abgedeckt:
  1  config.FENSTER_STICHTAG_1 ist None
  2  Wahrheitstabelle folgekurse_erlaubt (Quelle × Fenster × Familie × MD5)
  3  Stichtag gesetzt → Abbruch (Regeln danach noch nicht gebaut)
  4  Lint grün auf dem Repo
  5  Lint rot auf künstlicher Datei ohne Riegel; grün mit Riegel-Aufruf
  6  Lint rot bei veraltetem Ausnahme-Eintrag (Datei fehlt / kein Treffer)
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
from datetime import date, datetime

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import config  # noqa: E402
import fenster_riegel as fr  # noqa: E402
import lint_fenster_riegel as lint  # noqa: E402

_fails: list[str] = []


def check(name: str, ok: bool, detail="") -> None:
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" — {detail}"))
    if not ok:
        _fails.append(name)


ALT = date(2026, 10, 23)
BLIND = date(2026, 10, 24)
DEZ = date(2026, 12, 9)

# (Einstieg, Quelle, Familie, MD5 geprüft) → erwartet
TABELLE = [
    (ALT, "top10", None, False, True),
    (ALT, "top10", "paper_c_replikation", True, True),
    (BLIND, "top10", None, False, False),
    (BLIND, "top10", None, True, False),
    (BLIND, "top10", "paper_c_replikation", False, False),
    (BLIND, "top10", "paper_c_replikation", True, True),
    (DEZ, "top10", "paper_c_handelbar", True, True),
    (DEZ, "top10", "hyp_nov26_s2", True, True),
    (DEZ, "top10", "hi_rendite", True, True),
    (DEZ, "top10", "landkarte_k1k2", True, True),
    (DEZ, "top10", "suw", True, True),
    (DEZ, "top10", "exit_b1_nachfolger", True, True),
    (DEZ, "top10", "h5", True, True),
    (DEZ, "top10", "erfundene_familie", True, False),
    (DEZ, "top10", "paper_c", True, False),          # erster Lauf: altes Fenster
    (ALT, "pool_schatten", None, False, False),
    (DEZ, "pool_schatten", "paper_c_replikation", True, False),
    (DEZ, "sucher_schatten", "paper_c_replikation", True, False),
    (DEZ, "unbekannt", "paper_c_replikation", True, False),
    (None, "top10", "paper_c_replikation", True, False),
    ("09.12.2026", "top10", "paper_c_replikation", True, False),
    (datetime(2026, 12, 9, 20, 0), "top10", "paper_c_replikation", True, True),
    (DEZ, "top10", "paper_c_replikation", "ja", False),  # nur echtes True zählt
]


def test_01_config():
    check("01 FENSTER_STICHTAG_1 is None", getattr(config, "FENSTER_STICHTAG_1", "fehlt") is None)


def test_02_tabelle():
    for i, (d, q, fam, md5, erwartet) in enumerate(TABELLE):
        got = fr.folgekurse_erlaubt(d, quelle=q, freeze_family=fam, block_md5_geprueft=md5)
        check(f"02.{i:02d} {d!s:>19} {q:15} {fam!s:20} md5={md5!s:5} → {erwartet}",
              got is erwartet, got)


def test_03_stichtag():
    try:
        fr.folgekurse_erlaubt(ALT, quelle="top10", stichtag_1=date(2027, 2, 1))
        check("03 Stichtag gesetzt → Abbruch", False, "kein Abbruch")
    except fr.RiegelNichtDefiniert:
        check("03 Stichtag gesetzt → Abbruch", True)


def test_04_repo():
    funde = lint.pruefe()
    check("04 Lint grün auf dem Repo", funde == [], funde)


def test_05_06_kuenstlich():
    with tempfile.TemporaryDirectory() as t:
        root = pathlib.Path(t)
        (root / "scripts").mkdir()
        f = root / "scripts" / "neue_auswertung.py"
        f.write_text('rows = open("outcome_path.jsonl").read()\n', encoding="utf-8")
        funde = lint.pruefe(root, {})
        check("05 Lint rot ohne Riegel", len(funde) == 1 and "neue_auswertung.py" in funde[0], funde)
        f.write_text('import fenster_riegel\nok = fenster_riegel.folgekurse_erlaubt(d, quelle="top10")\n'
                     'rows = open("outcome_path.jsonl").read()\n', encoding="utf-8")
        check("05 Lint grün mit Riegel-Aufruf", lint.pruefe(root, {}) == [])
        f.write_text('# folgekurse_erlaubt( steht nur im Kommentar\nrows = f"return_{w}d"\n', encoding="utf-8")
        check("05 Riegel nur im Kommentar + return_{w}d → rot", len(lint.pruefe(root, {})) == 1)
        f.write_text('x = row["max_drawdown_pct"]\n', encoding="utf-8")
        check("05 max_drawdown erkannt → rot", len(lint.pruefe(root, {})) == 1)
        f.write_text('import fenster_riegel\nok = fenster_riegel.folgekurse_erlaubt(d, quelle="top10")\n'
                     'rows = open("outcome_path.jsonl").read()\n', encoding="utf-8")
        (root / "scripts" / "mock_test_x.py").write_text('open("outcome_path.jsonl")\n', encoding="utf-8")
        check("05 mock_test_* wird nicht gescannt", lint.pruefe(root, {}) == [])
        funde = lint.pruefe(root, {"scripts/gibt_es_nicht.py": "x"})
        check("06 Ausnahme ohne Datei → rot", any("ohne Datei" in x for x in funde), funde)
        (root / "harmlos.py").write_text("x = 1\n", encoding="utf-8")
        funde = lint.pruefe(root, {"harmlos.py": "x"})
        check("06 Ausnahme ohne Treffer → rot", any("ohne Treffer" in x for x in funde), funde)


def main() -> int:
    for fn in (test_01_config, test_02_tabelle, test_03_stichtag, test_04_repo, test_05_06_kuenstlich):
        fn()
    if _fails:
        print(f"{len(_fails)} Test(s) rot: {_fails}")
        return 1
    print("Alle Riegel-Tests bestanden.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
