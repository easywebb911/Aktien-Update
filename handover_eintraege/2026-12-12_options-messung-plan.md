### 12.12.2026 — Options-Messung: Hand-Starts statt Umbau, Bauplan abgelegt

- `#792` (Branch `claude/options-messung-plan-q8r3`): reine Doku. open_item `options-intraday-erster-lauf` um den Easy-Entscheid 12.12.2026 ergänzt: kein Umbau; Claude startet `options_intraday.yml` an den nächsten Handelstagen um ~15:30 UTC per Hand bis 11 Messtage (Stand 12.12.: 8), danach Wiedervorlage Spanne Geld/Brief (nur Messdaten). Bauplan für „behalten“ (Cron „30 5,8,12,15 * * *“ im Worker „waechter-trichter“, Zweig im Nachhol-Wächter, Eingang `quelle`) im open_item abgelegt.
