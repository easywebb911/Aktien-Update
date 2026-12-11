### 11.12.2026 — PLCE als „bekannt (geprüft)“ im Wahrheits-Abgleich
- `#791` (Branch `claude/plce-bekannt-k7q2`): 9 Einträge PLCE in `truth_check_known.json` (Export, `max_gain_pct`/`max_drawdown_pct`, Einstiege 06.05., 14.05., 15.05., 28.05., 01.06.2026). Neuberechnung liefert für alle Zeilen identisch 14,94 / −23,92 — Yahoo-Reihe vermutlich defekt, nicht bestätigt (Muster KPTI, 04.12.2026). Werte in den Läufen 10.12. und 11.12.2026 gleich.
- Easy-Entscheid 11.12.2026, Self-Merge nach Regel. Keine Datendatei geändert; ein Eintrag greift nur bei gleichem gespeichertem UND neu berechnetem Wert (Toleranz 0,02), sonst wieder Alarm.
- Test `scripts/mock_test_truth_check_known.py`: 24 → 33 Einträge, neuer Block 3c PLCE (alle → bekannt, anderer Neuwert/Tag → Abweichung, alle vor 24.10.2026).
- Rückweg: Revert.
