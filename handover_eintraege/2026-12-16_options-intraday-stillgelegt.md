### 16.12.2026 — options_intraday stillgelegt (nicht gelöscht)

- `#807` (Branch `claude/options-intraday-stilllegen`, Easy-Merge, Workflow-Datei): Wiedervorlage nach 11 Messtagen — Spanne Geld/Brief ATM-Paar (Call + Put) Median 49,5 % (mittlere Hälfte 23,9–73,9 %), Call 44,8 %, Put 42,6 %; nur aus den Messdaten, keine Folgekurse. Easy-Entscheid: stilllegen.
- `options_intraday.yml`: `workflow_run`-Auslöser entfernt, nur Hand-Start. Digest: feste Zeile „stillgelegt 16.12.2026“, Mess-Warnung gefiltert; die Warnung zur Liste verkürzter Handelstage bleibt. Skript, `options_chain_intraday.jsonl`, State unverändert.
- open_item `options-intraday-erster-lauf` erledigt (Ergebnis + Entscheid). Test `scripts/mock_test_options_intraday.py` (55 Checks). Rückweg: Revert.
