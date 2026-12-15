### 15.12.2026 — [Wächter] Wahrheits-Abgleich: echte Abweichungen stehen zuerst in der Liste
- `#803` (Branch `claude/waechter-s16-liste`): S16 meldete „3 Zeilen weichen ab ()“ ohne Namen. Die Log-Liste ist auf 50 Einträge begrenzt; 33 bekannte und 17 neu-adjustierte füllten sie, die echten Abweichungen wurden abgeschnitten.
- Fix nur Protokoll (`scripts/truth_check.py`, `run`): echte Abweichungen zuerst, dann kürzen. Zähler, Vergleich, Toleranzen und Schwellen unverändert.
- Test `scripts/mock_test_truth_check_known.py` Fall 5 (vor dem Fix rot). Rückweg: Revert.
