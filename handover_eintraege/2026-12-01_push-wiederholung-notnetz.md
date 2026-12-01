### 01.12.2026 — Tageslauf-Push mit Wiederholung und Notnetz (Kurzplan B, PR 1; 1 PR, Easy-Merge)

- `#769` (Branch `claude/push-retry-notnetz-h6w1`, kein Merge-Hash — Regel a). Easy-Entscheid 01.12.2026 (Reihenfolge B-PR 1 →
  Nachhol-Wächter → B-PR 2/3). `scripts/commit_and_push.py` ersetzt im Schritt „Commit and publish report“ den Block
  pull --rebase / Konfliktlösung / push: bis 5 Versuche (Pausen 10/20/40/60 s), Konflikt in Nicht-JSON-Datei oder
  JSON-Konflikt ab Versuch 2 → laut scheitern; JSON-Konflikt im 1. Versuch wie bisher „Stand des anderen Laufs“, jetzt
  mit Log-Zeile + `push_conflict_log.jsonl` (union). Bei Fehlschlag Notnetz-Artefakt (Patch + Dateien, 14 Tage) und
  ntfy mit Tap-Weg; Digest-Zeile POSTCLOSE nennt den Tap-Weg. Test `scripts/mock_test_commit_and_push.py`
  (Wegwerf-Repos). Rückweg: Revert.
