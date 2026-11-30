### 01.12.2026 — Wegwerf-Probe actions=True im Batch-Abruf (1 PR, Easy-Merge)

- `#?` (Branch `claude/probe-actions-true-v2n6`, kein Merge-Hash — Regel a). Easy-Entscheid E5 vom 30.11.2026.
  Neuer Workflow `diagnose_actions_true_probe.yml` (nur Hand-Start, `contents: read`) + `scripts/probe_actions_true.py`:
  vergleicht denselben `yf.download` wie `get_yfinance_batch` ohne/mit `actions=True` für die Kandidaten des jüngsten
  Pool-Schatten-Tags ∪ jüngste Top-10; Ausgabe nur Ja/Nein und Zählungen (Spalten, Index roh/bereinigt, OHLCV gleich,
  letzte Zeile gleich, Ticker mit Split/Dividende im Jahr), keine Kurswerte. Kein Eingriff in den Tageslauf.
  Rückweg: beide Dateien per PR entfernen.
