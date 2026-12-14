### 14.12.2026 — Digest-Zeile „KI-Schatten v2“ (Haiku-Anteil des letzten Postclose-Abends)
- `#800` (Branch `claude/digest-ki-schatten-v2`): neue Zeile im Health-Check-Digest „KI-Schatten v2 (Abend TT.MM.): x/n aus Haiku“ + häufigster Grund (`scripts/ki_schatten_digest.py`, Easy-Entscheid 14.12.2026).
- Quelle `backtest_history.json`, nur Einträge des letzten Berichtstags (letzter Handelstag mit endgültigem Schluss) mit `ki_signal_ts`, ohne Bootstrap; gelesen nur `ki_v2_quelle`/`ki_v2_grund` (§7·0b), nie v1/v2-Werte, Kurse oder Renditen.
- ✅ ab 70 %, 🟡 darunter, 🔴 bei 0 Haiku oder ohne frischen KI-Lauf (beide auch als Alarmzeile); „kein Postclose-Eintrag“ nur als 🟡-Hinweis (Ausfall meldet S15/S12); vor dem 14.12. nur Hinweis. Kein eigener Push.
- Test `scripts/mock_test_ki_schatten_digest.py` (Status, Auswahl, Verbotsliste mit Gegenprobe, Laufzeit-Wache). Keine Änderung an generate_report/ki_agent/backtest_history/Workflows. Rückweg: Revert.
