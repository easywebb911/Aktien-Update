### 16.12.2026 — PR B: Auswertung „Paper C handelbar“ + Anschluss Hypothesen Stufe 2

- `#806` (Branch `claude/pr-b-paper-c-handelbar`, Easy-Merge): neues `scripts/paper_c_handelbar_eval.py` setzt den Block „Paper C handelbar“ samt Protokolleinträgen 12.–14.11. und ERRATA 11.12./16.12. um (MD5-Pin `3cc1da18…`, family `paper_c_handelbar`, k = 1, α = 0,05, Sperre über `eval_results.jsonl`). Läuft einmal automatisch im Digest direkt nach der Replikations-Zeile, sobald n ≥ 500; vorher nur die Zählzeile.
- Hypothesen Stufe 2: Doppellauf-Ausschluss, Riegel je Zeile, Errata-Prüfung, Sensitivität ohne `manual` und Naht Fix B (nur berichtet), Digest-Autorun nach Paper C handelbar, Hand-Start `hypothesen_nov26_s2`. Stufe-1-Ausgabe byte-gleich.
- `paper_c_eval.py` und `paper_c_replikation_eval.py` unverändert; der Replikations-Autorun bei n = 300 schreibt im Test dieselbe Zeile wie vorher. Veraltete Riegel-Ausnahme für `hypothesen_nov26_eval.py` entfernt.
- Test `scripts/mock_test_paper_c_handelbar_eval.py` (künstliche Daten, Lauf durch den Digest). Rückweg: Revert; Notbremse `EVAL_AUTORUN_ENABLED = False`.
